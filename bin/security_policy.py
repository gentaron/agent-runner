#!/usr/bin/env python3
"""Fast, dependency-free audit of the hub's control-plane safety properties."""
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
PINNED = re.compile(r"^(?:[A-Za-z0-9._-]+/){1,3}[A-Za-z0-9._-]+@[0-9a-f]{40}$")
FORBIDDEN_EVENTS = re.compile(r"(?m)^\s*(?:pull_request_target|workflow_run|repository_dispatch)\s*:")
FORBIDDEN_GRANTS = re.compile(r"(?m)^\s*permissions:\s*(?:write-all|{})\s*$")
REQUIRED = (
    "bin/security_gate.py",
    ".github/workflows/run-opencode.yml",
    ".github/workflows/security-ci.yml",
    "slm/route.sh",
    "bin/lane.py",
    "bin/model_chain.py",
    "autopilot/pilot.py",
    ".github/workflows/autopilot.yml",
    ".github/workflows/autopilot-round.yml",
)


def audit():
    issues = []
    for name in REQUIRED:
        if not (ROOT / name).is_file():
            issues.append("missing required control: " + name)
    for file in sorted(WORKFLOWS.glob("*.yml")):
        text = file.read_text(encoding="utf-8")
        if FORBIDDEN_EVENTS.search(text):
            issues.append(str(file.name) + ": high-privilege event trigger")
        if FORBIDDEN_GRANTS.search(text):
            issues.append(str(file.name) + ": blanket write permission")
        if re.search(r"(?m)^\s*secrets:\s*inherit\s*$", text):
            issues.append(str(file.name) + ": ambient secret inheritance")
        for line in text.splitlines():
            match = re.match(r"^\s*-?\s*uses:\s*(\S+)", line)
            if not match:
                continue
            value = match.group(1)
            if value.startswith("./"):
                continue
            if not PINNED.fullmatch(value):
                issues.append(str(file.name) + ": external action not pinned to a full commit SHA")
    data = (WORKFLOWS / "run-opencode.yml").read_text()
    work_segment, sep, publish_segment = data.partition("\n  publish:\n")
    if not sep:
        issues.append("run-opencode: missing isolated publish job")
    elif "secrets.TARGET_TOKEN" in work_segment:
        issues.append("write token available to the untrusted model job")
    if "Revalidate downloaded patch before loading write token" not in publish_segment:
        issues.append("publish: untrusted artifact not checked before privilege boundary")
    if "https://x-access-token:" in data:
        issues.append("publish: token embedded in git remote URL")
    if "Enforce security boundary" not in work_segment:
        issues.append("work: patch security check missing")
    lane, checkout = work_segment.find("bin/lane.py"), work_segment.find("Checkout target (read only)")
    if not 0 <= lane < checkout:
        issues.append("work: target is not proven public before its code is read")
    if "secrets.OPENROUTER_API_KEY" in publish_segment or "secrets.OPENCODE_API_KEY" in publish_segment:
        issues.append("publish: model provider key available beside the write token")
    for name in ("opencode.json", "scout/opencode-plan.json"):
        issues += audit_price_cap(name, json.loads((ROOT / name).read_text(encoding="utf-8")))
    issues += audit_autopilot((WORKFLOWS / "autopilot.yml").read_text(encoding="utf-8"),
                              (WORKFLOWS / "autopilot-round.yml").read_text(encoding="utf-8"))
    return issues


def audit_price_cap(name, config):
    """OpenRouter の呼び出しは、上限価格 0 と「学習に使わせない」を必ず付ける。"""
    models = config.get("provider", {}).get("openrouter", {}).get("models", {})
    for model, spec in models.items():
        route = spec.get("options", {}).get("provider", {})
        cap = route.get("max_price", {})
        if any(cap.get(k) != 0 for k in ("prompt", "completion", "request", "image")) or route.get("data_collection") != "deny":
            return [name + ": openrouter/" + model + " lacks the zero price cap or data_collection=deny"]
    return []


def audit_autopilot(main, round_):
    """自走アップデートの境界: 書き込みは publish だけ、AI が書いたコードは鍵のない verify だけで動く。"""
    issues = []
    before, sep, publish = main.partition("\n  publish:\n")
    if not sep or re.search(r"(?m)^\s*[\w-]+:\s*write\s*$", before + round_):
        issues.append("autopilot: write permission outside the publish job")
    if re.search(r"start-models|pilot\.py (?:propose|verify)|secrets\.", publish):
        issues.append("autopilot: publish must not run models or hold provider keys")
    _, sep, verify = round_.partition("\n  verify:\n")
    if not sep or re.search(r"secrets\.|github\.token|GH_TOKEN", verify):
        issues.append("autopilot: credentials available where generated code runs")
    if main.count("inputs.external && needs.plan.outputs.public == 'true'") != 3:
        issues.append("autopilot: private code could reach an external API")
    return issues


if __name__ == "__main__":
    issues = audit()
    if issues:
        for i in issues:
            print("::error::" + i, file=sys.stderr)
        raise SystemExit(1)
    print("control-plane policy: all required checks passed")

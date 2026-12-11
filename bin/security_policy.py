#!/usr/bin/env python3
"""Fast, dependency-free audit of the hub's control-plane safety properties."""
from pathlib import Path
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
    issues.extend(audit_freellm(work_segment))
    return issues


FREELLM_PINNED = re.compile(r"ghcr\.io/tashfeenahmed/freellmapi(?::[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}")


def audit_freellm(work_segment):
    """FreeLLMAPI: provider keys reach only the router start step; the image is digest-pinned."""
    issues = []
    for file in sorted(WORKFLOWS.glob("*.yml")):
        text = file.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "ghcr.io/tashfeenahmed/freellmapi" in line and not FREELLM_PINNED.search(line):
                issues.append(str(file.name) + ": FreeLLMAPI image not pinned to a digest")
    for step in work_segment.split("\n      - name: ")[1:]:
        if "secrets.FREELLM_KEYS_JSON" in step and not step.startswith("Start FreeLLMAPI router"):
            issues.append("work: FREELLM_KEYS_JSON exposed outside the router start step")
        if step.startswith("Run OpenCode") and "FREELLM_KEYS_JSON" in step:
            issues.append("work: provider keys must not reach the OpenCode step")
    if "freellm/start.sh" in work_segment and "Stop FreeLLMAPI router" not in work_segment:
        issues.append("work: FreeLLMAPI router is started but never stopped")
    return issues


if __name__ == "__main__":
    issues = audit()
    if issues:
        for i in issues:
            print("::error::" + i, file=sys.stderr)
        raise SystemExit(1)
    print("control-plane policy: all required checks passed")

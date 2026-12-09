#!/usr/bin/env python3
"""自動マージしてよいPRかを、モデルではなく決まったルールで判定する（SEC-002 / SEC-009 の無料版）。

GitHub Free の非公開リポジトリではブランチ保護が使えない。そのかわり、自動マージする側
（毎朝4時のタスクなど）が必ずこのゲートを通し、ゲートが「可」と言ったものだけを、
確認した head SHA を指定してマージする。head が動いていれば GitHub 自身がマージを拒否する。

  merge_gate.py gentaron/VAIZ 12            # 判定だけ（JSON を出す。可なら終了コード 0、不可なら 2）
  merge_gate.py gentaron/VAIZ 12 --merge    # 可のときだけ、その SHA で squash マージして結果を確かめる
  merge_gate.py --sweep allowed-repos.txt --merge   # agent/run-* の開いたPRを全部見て、可のものだけマージ

二人目の目（ChatGPT など別のモデル）の OK も条件にする。OK は PR へのコメント
「/approve <head SHA の先頭7文字以上>」で出す。コードが1行でも変わると SHA が変わるので、
見ていない変更に OK が流用されることはない。「/hold」が同じ SHA に付いていたら止める。
司令塔（gentaron/agent-runner）は、どんな条件でも自動ではマージしない（人が押す）。

必要なもの: 環境変数 GH_TOKEN（判定だけなら読み取り権限で足りる）。依存なし。
判定の考え方:
  - 下書き・閉じたPR・衝突ありは不可
  - head SHA のチェック（Checks と Statuses）が1件以上あり、すべて成功していること。0件は不可
  - 変更ファイルを機械的に分類し、高リスク（ワークフロー・認証・依存・デプロイ・課金・DB移行・
    ハブの安全装置など）が1つでもあれば不可（人が見る）
  - 追加行に新しい外部通信・任意コード実行・環境変数の読み出しがあれば不可
  - 大きすぎる変更は不可
"""
import argparse
import fnmatch
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
MAX_FILES = 15
MAX_CHANGED_LINES = 400

# パスで決まる高リスク（大文字小文字は無視）。1つでも当たれば人の確認が必要
HIGH_RISK_GLOBS = [
    ".github/*", "*/.github/*", "codeowners", "*/codeowners",
    "dockerfile", "*/dockerfile", "*.dockerfile", "docker-compose*.yml", "compose*.yml",
    "vercel.json", "netlify.toml", "wrangler.toml", "wrangler.json*", "fly.toml", "render.yaml",
    "app.yaml", "procfile", "*.tf", "*.tfvars", "k8s/*", "helm/*", "deploy/*", "*/deploy/*",
    "package.json", "*/package.json", "package-lock.json", "*/package-lock.json",
    "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock", "requirements*.txt", "*/requirements*.txt",
    "pyproject.toml", "poetry.lock", "uv.lock", "pipfile*", "go.mod", "go.sum", "cargo.toml",
    "cargo.lock", "gemfile*", "composer.json", "composer.lock",
    "*migrations/*", "*migration*.sql", "*.sql", "prisma/schema.prisma", "supabase/*",
    ".env*", "*/.env*", "*.pem", "*.key",
    "opencode*.json", "allowed-repos.txt", "models.txt", "bin/security_*", "bin/merge_gate.py",
    "bin/run-opencode.sh", "bin/secure_model_gateway.py", "scout/*gate*", "scout/risk.sh",
    "slm/route.sh", "*service-worker*", "sw.js",
    "public/sw.js", "_headers", "_redirects", "next.config.*", "vite.config.*",
]
# パスの一部に出たら高リスクとみなす語（認証・権限・秘密・課金・送金）
HIGH_RISK_WORDS = re.compile(
    r"(^|[/_.-])(auth|login|logout|session|oauth|token|secret|credential|permission|acl|rbac|"
    r"crypto|password|passwd|billing|payment|checkout|stripe|paypal|wallet|payout|invoice|"
    r"admin|security|csp|cors)([/_.-]|s?$)", re.I)
# 追加行に出たら人に回す書き方（新しい通信・任意コード実行・環境変数・秘密）
RISKY_ADDED = [
    ("network call", re.compile(r"\b(fetch|axios|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\s*\(|"
                                r"\brequests\.(get|post|put|delete|patch)\b|\burllib\.request\b|"
                                r"\bhttpx\.|\baiohttp\b|\bcurl\s|\bwget\s|navigator\.sendBeacon")),
    ("new external URL", re.compile(r"https?://(?!localhost|127\.0\.0\.1|example\.(com|org))[^\s'\"<>)]+")),
    ("dynamic code", re.compile(r"\beval\s*\(|new\s+Function\s*\(|\bexec\s*\(|child_process|"
                                r"\bsubprocess\.|os\.system\s*\(|\bspawn\s*\(")),
    ("env/secret read", re.compile(r"process\.env|os\.environ|getenv\s*\(|import\.meta\.env|"
                                   r"localStorage\.getItem\(['\"][^'\"]*(token|key|secret)", re.I)),
    ("html injection", re.compile(r"dangerouslySetInnerHTML|\.innerHTML\s*=|document\.write\s*\(")),
]
LOW_RISK_GLOBS = ["*.md", "docs/*", "agent-log/*", "*.txt", "*.rst", "*.png", "*.jpg", "*.jpeg",
                  "*.webp", "*.svg", "*.gif", "*.ico"]
OK_CONCLUSIONS = {"success", "neutral", "skipped"}
HUB_REPO = "gentaron/agent-runner"
OWNER_ID = 68892208  # gentaron。ChatGPT の GitHub 連携もこのアカウントとして書き込む
AGENT_BRANCH_PREFIX = "agent/run-"
APPROVE = re.compile(r"^\s*/approve\s+([0-9a-f]{7,40})\b", re.I | re.M)
HOLD = re.compile(r"^\s*/hold\b", re.I | re.M)


def review_ok(comments, head_sha):
    """comments: issue comments [{'user':{'id'},'body','created_at'}]（古い順）"""
    approved, held = False, False
    for c in comments:
        if (c.get("user") or {}).get("id") != OWNER_ID:
            continue  # 他人のコメントは数えない
        body = c.get("body") or ""
        m = APPROVE.search(body)
        if m and head_sha.startswith(m.group(1).lower()):
            approved, held = True, False
        elif HOLD.search(body):
            held = True
    if held:
        return False, ["二人目のレビューが /hold を付けた"]
    if not approved:
        return False, [f"二人目のレビューの OK がまだない（必要: /approve {head_sha[:7]}）"]
    return True, []


def _match(path, globs):
    p = path.lower()
    return any(fnmatch.fnmatchcase(p, g) for g in globs)


def classify(files):
    """files: [{'filename','status','additions','deletions','patch'?}] -> (risk, reasons)"""
    reasons = []
    if not files:
        return "high", ["PRに変更ファイルがない（判定できない）"]
    if len(files) > MAX_FILES:
        reasons.append(f"変更ファイルが多すぎる（{len(files)} > {MAX_FILES}）")
    lines = sum(f.get("additions", 0) + f.get("deletions", 0) for f in files)
    if lines > MAX_CHANGED_LINES:
        reasons.append(f"変更行が多すぎる（{lines} > {MAX_CHANGED_LINES}）")
    for f in files:
        name = f["filename"]
        prev = f.get("previous_filename")
        for path in filter(None, (name, prev)):
            if _match(path, HIGH_RISK_GLOBS):
                reasons.append(f"高リスクのファイル: {path}")
            elif HIGH_RISK_WORDS.search(path):
                reasons.append(f"認証・権限・課金に関わる名前: {path}")
        if f.get("status") in ("removed", "renamed") and not _match(name, ["agent-log/*"]):
            reasons.append(f"削除・改名は人が確認: {name}")
        patch = f.get("patch")
        if patch is None and not _match(name, LOW_RISK_GLOBS):
            reasons.append(f"差分が取得できない（大きすぎるかバイナリ）: {name}")
            continue
        added = "\n".join(l[1:] for l in (patch or "").splitlines()
                          if l.startswith("+") and not l.startswith("+++"))
        if _match(name, ["*.md", "agent-log/*", "docs/*"]):
            continue  # 文書中のURLや例は実行されない
        for label, pat in RISKY_ADDED:
            if pat.search(added):
                reasons.append(f"{label} を含む追加: {name}")
    reasons = list(dict.fromkeys(reasons))
    return ("high" if reasons else "low"), reasons


def checks_ok(check_runs, statuses):
    """check_runs: [{'name','status','conclusion'}], statuses: combined status 'statuses' list"""
    reasons = []
    total = 0
    for c in check_runs:
        total += 1
        if c.get("status") != "completed":
            reasons.append(f"チェック未完了: {c.get('name')}")
        elif c.get("conclusion") not in OK_CONCLUSIONS:
            reasons.append(f"チェック失敗: {c.get('name')} ({c.get('conclusion')})")
    latest = {}
    for s in statuses:  # 同じ context は最新だけ見る（API は新しい順）
        latest.setdefault(s.get("context"), s)
    for ctx, s in latest.items():
        total += 1
        if s.get("state") != "success":
            reasons.append(f"ステータス不合格: {ctx} ({s.get('state')})")
    if total == 0:
        reasons.append("CIのチェックが1件もない（CIなしのPRは自動マージしない）")
    return not reasons, reasons


def decide(pr, files, check_runs, statuses, comments=None, require_review=True):
    reasons = []
    if pr["base"]["repo"]["full_name"].lower() == HUB_REPO:
        reasons.append("司令塔（agent-runner）は人がマージする")
    if pr.get("state") != "open":
        reasons.append("PRが open ではない")
    if pr.get("draft"):
        reasons.append("下書き（draft）")
    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        reasons.append("衝突がある")
    if pr["base"]["ref"] != pr["base"]["repo"]["default_branch"]:
        reasons.append("既定ブランチ向けではない")
    if pr["head"]["repo"] is None or pr["head"]["repo"]["full_name"] != pr["base"]["repo"]["full_name"]:
        reasons.append("フォークからのPRは自動マージしない")
    ok, why = checks_ok(check_runs, statuses)
    reasons += why
    risk, why = classify(files)
    reasons += why
    if require_review:
        reasons += review_ok(comments or [], pr["head"]["sha"])[1]
    return {
        "repo": pr["base"]["repo"]["full_name"],
        "pr": pr["number"],
        "head_sha": pr["head"]["sha"],
        "risk": risk,
        "auto_merge_allowed": not reasons,
        "reasons": reasons,
    }


# ---- GitHub REST（標準ライブラリだけ） ----
def _req(method, path, body=None):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GH_TOKEN が必要です")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agent-runner-merge-gate"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def _get_all(path, key=None):
    out, page = [], 1
    while True:
        sep = "&" if "?" in path else "?"
        code, data = _req("GET", f"{path}{sep}per_page=100&page={page}")
        if code != 200:
            raise SystemExit(f"GET {path} -> {code}")
        items = data[key] if key else data
        out += items
        if len(items) < 100:
            return out
        page += 1


def fetch(repo, number):
    code, pr = _req("GET", f"/repos/{repo}/pulls/{number}")
    if code != 200:
        raise SystemExit(f"PR を取得できない: {code}")
    for _ in range(5):  # mergeable は計算に時間がかかることがある
        if pr.get("mergeable") is not None:
            break
        time.sleep(2)
        _, pr = _req("GET", f"/repos/{repo}/pulls/{number}")
    sha = pr["head"]["sha"]
    files = _get_all(f"/repos/{repo}/pulls/{number}/files")
    runs = _get_all(f"/repos/{repo}/commits/{sha}/check-runs", "check_runs")
    code, combined = _req("GET", f"/repos/{repo}/commits/{sha}/status")
    statuses = combined.get("statuses", []) if code == 200 else []
    comments = _get_all(f"/repos/{repo}/issues/{number}/comments")
    return pr, files, runs, statuses, comments


def merge(repo, number, sha):
    code, res = _req("PUT", f"/repos/{repo}/pulls/{number}/merge",
                     {"sha": sha, "merge_method": "squash"})
    if code != 200 or not res.get("merged"):
        return False, f"GitHub がマージを拒否: {code} {res.get('message') if res else ''}"
    merged_sha = res["sha"]
    _, pr = _req("GET", f"/repos/{repo}/pulls/{number}")
    base = pr["base"]["ref"]
    _, ref = _req("GET", f"/repos/{repo}/git/ref/heads/{base}")
    head = (ref or {}).get("object", {}).get("sha")
    if not pr.get("merged"):
        return False, "マージ後の確認で merged=false"
    return True, f"merged {merged_sha}（{base} の先頭: {head}）"


def judge(repo, number, do_merge):
    result = decide(*fetch(repo, number))
    if do_merge and result["auto_merge_allowed"]:
        ok, msg = merge(repo, number, result["head_sha"])
        result["merged"], result["merge_result"] = ok, msg
        if not ok:
            result["auto_merge_allowed"] = False
    return result


def sweep(allowed_file, do_merge):
    repos = [l.strip() for l in open(allowed_file) if l.strip() and not l.startswith("#")]
    results = []
    for repo in repos:
        if repo.lower() == HUB_REPO or not re.fullmatch(r"gentaron/[A-Za-z0-9._-]+", repo):
            continue
        code, pulls = _req("GET", f"/repos/{repo}/pulls?state=open&per_page=50")
        if code != 200:
            results.append({"repo": repo, "error": f"PR一覧を取得できない: {code}"})
            continue
        for p in pulls:
            if not p["head"]["ref"].startswith(AGENT_BRANCH_PREFIX):
                continue  # agent-runner が作ったPRだけ扱う（Dependabot や人のPRは触らない）
            try:
                results.append(judge(repo, p["number"], do_merge))
            except SystemExit as e:
                results.append({"repo": repo, "pr": p["number"], "error": str(e)})
    return results


def summary(results):
    lines = ["## 自動マージの判定", ""]
    merged = [r for r in results if r.get("merged")]
    waiting = [r for r in results if not r.get("merged")]
    lines.append(f"マージした: {len(merged)} 件 ／ 見送り: {len(waiting)} 件")
    for r in merged:
        lines.append(f"- ✅ {r['repo']}#{r['pr']} {r.get('merge_result', '')}")
    for r in waiting:
        why = r.get("error") or "; ".join(r.get("reasons", [])[:4])
        lines.append(f"- ⏸ {r['repo']}#{r.get('pr', '-')}: {why}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", nargs="?")
    ap.add_argument("number", nargs="?", type=int)
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--sweep", metavar="ALLOWED_FILE")
    a = ap.parse_args()
    if a.sweep:
        results = sweep(a.sweep, a.merge)
        text = summary(results)
        print(text)
        out = os.environ.get("GITHUB_STEP_SUMMARY")
        if out:
            with open(out, "a") as f:
                f.write(text + "\n")
        sys.exit(1 if any(r.get("error") for r in results) else 0)
    if not a.repo or a.number is None or not re.fullmatch(r"gentaron/[A-Za-z0-9._-]+", a.repo):
        raise SystemExit("usage: merge_gate.py gentaron/<repo> <PR> [--merge] | --sweep FILE [--merge]")
    result = judge(a.repo, a.number, a.merge)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["auto_merge_allowed"] else 2)


if __name__ == "__main__":
    main()

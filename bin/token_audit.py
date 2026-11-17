#!/usr/bin/env python3
"""TARGET_TOKEN が「実際に何をできるか」を、書き込みをせずに調べる（SEC-003）。

  GH_TOKEN=<調べるトークン> python3 bin/token_audit.py allowed-repos.txt [--days 7]

トークンの値は出さない。出すのは「種類」「有効期限」「届くリポジトリ」「余計な権限の兆候」と、
既定ブランチに PR を通らずに入ったコミット（直接 push・強制 push の跡）だけ。
読み取りの API しか呼ばないので、何も壊さない。

余計な権限の調べ方（読み取りで分かるものだけ）:
  - Actions の Secrets 公開鍵が読める      → secrets 権限が付いている（PR 作成には不要）
  - Webhook 一覧が読める                    → webhooks／管理権限が付いている（不要）
  - Actions の権限設定が読める              → administration 権限が付いている（不要）
  - 許可リストにないリポジトリまで見える    → 対象範囲が広すぎる
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
EXCESS_PROBES = [
    ("secrets", "/repos/{r}/actions/secrets/public-key"),
    ("webhooks/admin", "/repos/{r}/hooks"),
    ("administration", "/repos/{r}/actions/permissions"),
]


def token_kind(tok):
    for prefix, kind in (("github_pat_", "fine-grained PAT"), ("ghp_", "classic PAT（範囲が広い）"),
                         ("ghs_", "GitHub App installation token"), ("gho_", "OAuth token"),
                         ("ghu_", "GitHub App user token")):
        if tok.startswith(prefix):
            return kind
    return "不明"


def req(path, tok):
    r = urllib.request.Request(API + path, headers={
        "Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "agent-runner-token-audit"})
    try:
        with urllib.request.urlopen(r, timeout=30) as res:
            return res.status, dict(res.headers), json.loads(res.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"null")
        except ValueError:
            body = None
        return e.code, dict(e.headers), body


def direct_pushes(repo, tok, since):
    """既定ブランチのコミットのうち、どの PR にも結びつかないもの（直接 push の跡）"""
    code, _, info = req(f"/repos/{repo}", tok)
    if code != 200:
        return None
    branch = info["default_branch"]
    code, _, commits = req(f"/repos/{repo}/commits?sha={branch}&since={since}&per_page=30", tok)
    if code != 200:
        return None
    out = []
    for c in commits:
        sha = c["sha"]
        code, _, pulls = req(f"/repos/{repo}/commits/{sha}/pulls", tok)
        if code == 200 and not any(p.get("merged_at") for p in pulls):
            msg = (c["commit"]["message"].splitlines() or [""])[0][:60]
            out.append(f"{sha[:7]} {msg}")
    return out


def summarize(kind, expiry, scopes, allowed, reachable, excess, visible_extra, pushes):
    lines = ["## TARGET_TOKEN の実権限（読み取りだけで調査）", "",
             f"- 種類: {kind}", f"- 有効期限: {expiry or '期限なし、または不明（期限なしなら要注意）'}"]
    if scopes is not None:
        lines.append(f"- classic のスコープ: {scopes or '(なし)'}")
    lines.append(f"- 許可リスト {len(allowed)} 件のうち届くもの: {len(reachable)} 件")
    missing = sorted(set(allowed) - set(reachable))
    if missing:
        lines.append(f"- 届かないもの（PR が作れない）: {', '.join(missing)}")
    if visible_extra:
        lines.append(f"- ⚠️ 許可リストにないのに見えるもの {len(visible_extra)} 件: "
                     + ", ".join(sorted(visible_extra)[:20]))
    bad = {r: v for r, v in excess.items() if v}
    if bad:
        lines.append("- ⚠️ PR 作成に不要な権限の兆候:")
        for r, v in sorted(bad.items()):
            lines.append(f"  - {r}: {', '.join(v)}")
    else:
        lines.append("- 不要な権限の兆候: 見つからず（secrets・webhooks・administration は読めない）")
    if pushes:
        lines += ["", "## 既定ブランチに PR を通らずに入ったコミット"]
        for r, items in sorted(pushes.items()):
            for it in items:
                lines.append(f"- {r}: {it}")
    risk = bool(visible_extra or bad or not expiry or kind.startswith("classic"))
    lines += ["", "判定: " + ("⚠️ 見直しが必要" if risk else "✅ 大きな問題は見つからず")]
    return "\n".join(lines), risk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("allowed")
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args()
    tok = os.environ.get("GH_TOKEN", "")
    if not tok:
        raise SystemExit("GH_TOKEN が必要です")
    allowed = [l.strip() for l in open(a.allowed) if l.strip() and not l.startswith("#")]
    code, headers, _ = req("/rate_limit", tok)
    h = {k.lower(): v for k, v in headers.items()}
    expiry = h.get("github-authentication-token-expiration")
    scopes = h.get("x-oauth-scopes")
    reachable, excess, pushes = [], {}, {}
    since = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=a.days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in allowed:
        code, _, _ = req(f"/repos/{r}", tok)
        if code != 200:
            continue
        reachable.append(r)
        excess[r] = [label for label, p in EXCESS_PROBES if req(p.format(r=r), tok)[0] == 200]
        found = direct_pushes(r, tok, since)
        if found:
            pushes[r] = found
    visible = set()
    page = 1
    while page <= 10:
        code, _, repos = req(f"/user/repos?per_page=100&page={page}&affiliation=owner", tok)
        if code != 200 or not repos:
            break
        visible |= {x["full_name"] for x in repos}
        page += 1
    text, risk = summarize(token_kind(tok), expiry, scopes, allowed, reachable, excess,
                           visible - set(allowed), pushes)
    print(text)
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a") as f:
            f.write(text + "\n")
    sys.exit(1 if risk else 0)


if __name__ == "__main__":
    main()

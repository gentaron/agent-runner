#!/usr/bin/env python3
"""agent-runner の外から main を見張る（読み取り専用）。司令塔の中を書き換えられても止まらない。

  WATCH_TOKEN=<agent-runner を読むだけのトークン> python3 watch.py gentaron/agent-runner [--hours 3]

見つけるもの:
  - main に入ったコミットのうち、マージ済み PR に結びつかないもの（直接 push）
  - main への強制 push（push 前の先頭が、push 後の履歴に含まれない）
  - 見張り対象を読めなくなったこと（トークン失効・権限変更も異常として知らせる）
見つけたら標準出力に書き、終了コード 1 を返す（ワークフロー側が Issue を立てる）。
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"


def req(path):
    r = urllib.request.Request(API + path, headers={
        "Authorization": "Bearer " + os.environ["WATCH_TOKEN"],
        "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "agent-watch"})
    try:
        with urllib.request.urlopen(r, timeout=30) as res:
            return res.status, json.loads(res.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def findings(commits, pr_lookup, pushes, compare):
    """純粋な判定。commits: [{'sha','message'}]、pr_lookup(sha)->merged PR があるか、
    pushes: [{'before','head'}]、compare(before, head)->'ahead'|'diverged'|'behind'|'identical'|None"""
    out = []
    for c in commits:
        if not pr_lookup(c["sha"]):
            out.append(f"PR を通らないコミット {c['sha'][:7]}: {c['message'][:70]}")
    for p in pushes:
        if p["before"] == "0" * 40:
            continue
        status = compare(p["before"], p["head"])
        if status in ("diverged", "behind"):
            out.append(f"強制 push の疑い {p['before'][:7]} → {p['head'][:7]}（{status}）")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--hours", type=int, default=3)
    a = ap.parse_args()
    code, info = req(f"/repos/{a.repo}")
    if code != 200:
        print(f"見張り対象を読めない（HTTP {code}）。トークンの失効か権限の変更の可能性")
        sys.exit(1)
    branch = info["default_branch"]
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=a.hours)
    code, raw = req(f"/repos/{a.repo}/commits?sha={branch}&since={since:%Y-%m-%dT%H:%M:%SZ}&per_page=100")
    commits = [{"sha": c["sha"], "message": (c["commit"]["message"].splitlines() or [""])[0]}
               for c in (raw or [])]

    def pr_lookup(sha):
        code, pulls = req(f"/repos/{a.repo}/commits/{sha}/pulls")
        return code == 200 and any(p.get("merged_at") for p in pulls)

    code, events = req(f"/repos/{a.repo}/events?per_page=100")
    pushes = []
    for e in events or []:
        if e.get("type") != "PushEvent":
            continue
        pl = e.get("payload", {})
        when = datetime.datetime.fromisoformat(e["created_at"].replace("Z", "+00:00"))
        if pl.get("ref") == f"refs/heads/{branch}" and when >= since and pl.get("before") and pl.get("head"):
            pushes.append({"before": pl["before"], "head": pl["head"]})

    def compare(before, head):
        code, data = req(f"/repos/{a.repo}/compare/{before}...{head}")
        return data.get("status") if code == 200 and data else None

    out = findings(commits, pr_lookup, pushes, compare)
    if out:
        print("\n".join("- " + x for x in out))
        sys.exit(1)
    print(f"異常なし（直近 {a.hours} 時間、コミット {len(commits)} 件、push {len(pushes)} 件）")


if __name__ == "__main__":
    main()

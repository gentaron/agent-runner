#!/usr/bin/env python3
"""公開リポジトリの既定ブランチに「ルールセット」（無料）をかける（SEC-002）。

GitHub Free でも、公開リポジトリならルールセット／ブランチ保護が無料で使える。
非公開リポジトリは GitHub が 403（Pro が必要）を返すので、飛ばして一覧に出す。

  # 自分の PC やスマホの gh で（管理者権限のある自分のログインを使う）
  GH_TOKEN=$(gh auth token) python3 bin/apply_rulesets.py allowed-repos.txt          # 下見だけ
  GH_TOKEN=$(gh auth token) python3 bin/apply_rulesets.py allowed-repos.txt --apply  # 実際にかける
  ... --skip gentaron/blog-diary   # main に直接書く自動処理があるリポジトリは外す

かけるルール（既定ブランチだけ）:
  - 削除の禁止、強制 push の禁止
  - main への変更は PR 経由のみ（承認数 0。一人開発で止まらないように。マージ自体はできる）
  - --require-checks を付けたときだけ、そのリポジトリの直近のチェック名を「必須」にする
    （チェック名はリポジトリごとに違うので、既定ではかけない。かけると CI 失敗時に GitHub がマージを拒否する）
回避できる人（bypass）は設定しない。管理者も含めて同じルールに従う。
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
NAME = "agent-runner: protect default branch"


def req(method, path, body=None):
    tok = os.environ.get("GH_TOKEN")
    if not tok:
        raise SystemExit("GH_TOKEN が必要です（例: GH_TOKEN=$(gh auth token)）")
    r = urllib.request.Request(API + path, method=method,
                               data=json.dumps(body).encode() if body is not None else None,
                               headers={"Authorization": "Bearer " + tok,
                                        "Accept": "application/vnd.github+json",
                                        "X-GitHub-Api-Version": "2022-11-28",
                                        "User-Agent": "agent-runner-rulesets"})
    try:
        with urllib.request.urlopen(r, timeout=30) as res:
            return res.status, json.loads(res.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, None


def ruleset(checks):
    rules = [
        {"type": "deletion"},
        {"type": "non_fast_forward"},
        {"type": "pull_request", "parameters": {
            "required_approving_review_count": 0, "dismiss_stale_reviews_on_push": True,
            "require_code_owner_review": False, "require_last_push_approval": False,
            "required_review_thread_resolution": False}},
    ]
    if checks:
        rules.append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": True,  # 古いコミットの結果を流用しない
            "required_status_checks": [{"context": c} for c in checks]}})
    return {"name": NAME, "target": "branch", "enforcement": "active", "bypass_actors": [],
            "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
            "rules": rules}


def recent_checks(repo, branch):
    code, data = req("GET", f"/repos/{repo}/commits/{branch}/check-runs?per_page=100")
    if code != 200:
        return []
    names = {c["name"] for c in data.get("check_runs", [])
             if c.get("conclusion") == "success" and c.get("app", {}).get("slug") == "github-actions"}
    return sorted(names)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("allowed")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--require-checks", action="store_true")
    ap.add_argument("--skip", action="append", default=[])
    a = ap.parse_args()
    repos = [l.strip() for l in open(a.allowed) if l.strip() and not l.startswith("#")]
    done, private, failed = [], [], []
    for repo in repos:
        if repo in a.skip:
            print(f"skip  {repo}（指定で除外）")
            continue
        code, info = req("GET", f"/repos/{repo}")
        if code != 200:
            failed.append(f"{repo}（取得 {code}）")
            continue
        if info.get("private"):
            private.append(repo)
            continue
        checks = recent_checks(repo, info["default_branch"]) if a.require_checks else []
        body = ruleset(checks)
        code, existing = req("GET", f"/repos/{repo}/rulesets")
        current = next((r for r in (existing or []) if r.get("name") == NAME), None) if code == 200 else None
        plan = "更新" if current else "新規"
        print(f"{plan}  {repo}  必須チェック: {', '.join(checks) or '(なし)'}")
        if not a.apply:
            continue
        if current:
            code, res = req("PUT", f"/repos/{repo}/rulesets/{current['id']}", body)
        else:
            code, res = req("POST", f"/repos/{repo}/rulesets", body)
        if code in (200, 201):
            done.append(repo)
        else:
            failed.append(f"{repo}（{code} {(res or {}).get('message', '')}）")
    print()
    print(f"適用: {len(done)} 件" if a.apply else "下見のみ（--apply で実際にかける）")
    if private:
        print(f"非公開のため無料では保護できない: {len(private)} 件 → {', '.join(private)}")
    if failed:
        print("失敗: " + "; ".join(failed))
        sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""対象リポジトリの「行き先」を決める。公開なら無料モデルへ、非公開なら外へ出さない。

  lane.py <owner/repo>   → JSON 1行 {"lane": "public"|"private"|"unknown", "repo": 今の正式名}

このハブは公開リポジトリなので、実行ログも成果物も誰でも読める。だから非公開のコードはここでは扱わない。
GitHub に「公開」と確かめられたときだけ public を返し、それ以外はすべて止まる側に倒す（fail-closed）。
改名されたリポジトリは GitHub の転送で今の名前に直る。依存なし。
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
NAME = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")


def fetch(path, opener=urllib.request.urlopen):
    headers = {"User-Agent": "agent-runner-lane/1.0", "Accept": "application/vnd.github+json"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with opener(urllib.request.Request(API + path, headers=headers), timeout=20) as r:
        return json.loads(r.read(2_000_000))


def lane(repo, get=fetch):
    if not NAME.fullmatch(repo):
        return {"lane": "unknown", "repo": repo}
    try:
        meta = get("/repos/" + repo)
    except urllib.error.HTTPError as e:
        # 権限のない非公開リポジトリは 404 に見える（消えたリポジトリも同じ）
        return {"lane": "private" if e.code == 404 else "unknown", "repo": repo}
    except Exception:
        return {"lane": "unknown", "repo": repo}
    if not isinstance(meta, dict):
        return {"lane": "unknown", "repo": repo}
    full = str(meta.get("full_name") or "")
    # 転送された先が別の持ち主なら、自分のリポジトリではない
    if not NAME.fullmatch(full) or full.split("/")[0].lower() != repo.split("/")[0].lower():
        return {"lane": "unknown", "repo": repo}
    if meta.get("private") is not False:
        return {"lane": "private", "repo": full}
    return {"lane": "public", "repo": full, "archived": meta.get("archived") is True}


def pending(repo, get=fetch):
    """確認待ちの、エージェントが作った PR の数。数えられなければ None。"""
    try:
        pulls = get("/repos/%s/pulls?state=open&per_page=100" % repo)
        return sum(1 for p in pulls if str(p["head"]["ref"]).startswith("agent/run-"))
    except Exception:
        return None


if __name__ == "__main__":
    r = lane(sys.argv[1])
    print(json.dumps({"lane": r["lane"], "repo": r["repo"]}))

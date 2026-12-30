#!/usr/bin/env python3
"""公開リポジトリのうち、許可リストに無いものを1行ずつ出す。新しく作った・改名したときの入れ忘れに気づくため。

  unlisted.py allowed-repos.txt

足すのは人が決める。ここは知らせるだけで、リストは書き換えない。
フォーク（他人のコードの写し）とアーカイブ済みは出さない。取れなければ「確認できない」と出す。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lane import NAME, fetch  # noqa: E402

OWNER = "gentaron"


def unlisted(allowed, get=fetch):
    known = {a.lower() for a in allowed}
    out = []
    for page in range(1, 11):
        repos = get("/users/%s/repos?type=owner&per_page=100&page=%d" % (OWNER, page))
        for r in repos:
            full = str(r.get("full_name") or "")
            if r.get("private") is not False or r.get("fork") is not False or r.get("archived") is not False:
                continue
            if NAME.fullmatch(full) and full.lower() not in known:
                out.append(full)
        if len(repos) < 100:
            break
    return sorted(out, key=str.lower)


if __name__ == "__main__":
    names = [l.strip() for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")]
    try:
        print("\n".join("- " + n for n in unlisted(names)))
    except Exception as e:
        print("- 確認できませんでした（%s）" % type(e).__name__)

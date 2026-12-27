"""月に1回の「まとめ」係。ばらばらに増えた小さな変更を、1つに組み直すための依頼文を作る。AI は使わない。

  integrate.py allowed-repos.txt   → Issue 本文（Markdown）を標準出力へ。まとめるものが無ければ何も出さない

直近35日にエージェントが作った PR が2件以上あるリポジトリを、公開のものだけ並べる。
"""
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
from lane import fetch, lane  # noqa: E402

DAYS = 35


def recent(pulls, since):
    """エージェントの PR のうち、まだ開いているものと、期間内に取り込んだもの。"""
    out = []
    for p in pulls:
        if not str(p["head"]["ref"]).startswith("agent/run-"):
            continue
        merged = p.get("merged_at")
        if p["state"] == "open" or (merged and merged >= since):
            title = re.sub(r"[\x00-\x1f`<>\[\]@]", " ", str(p["title"]))[:100].strip()
            out.append({"title": title, "url": p["html_url"], "state": "確認待ち" if p["state"] == "open" else "取り込み済み"})
    return out


def render(groups):
    if not groups:
        return ""
    lines = ["小さな変更がたまったリポジトリです。下の依頼文を、いちばん賢いモデル（Claude か ChatGPT）にそのまま渡してください。", ""]
    for repo, prs in groups:
        lines += ["## " + repo, ""]
        lines += ["- [%s] %s %s" % (p["state"], p["title"], p["url"]) for p in prs]
        lines += ["", "```", "%s の次の PR を全部読み、使うもの・捨てるもの・1つにまとめるものに分けて、理由を添えてください。" % repo,
                  "使うものは、既存の入口から実際に呼ばれる形に1つの PR で組み直してください。どこからも呼ばれない部品は残さないでください。",
                  "既存のテストを全部通し、まとめた後の動きを確かめるテストを足してください。"]
        lines += [p["url"] for p in prs] + ["```", ""]
    return "\n".join(lines)


def main():
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    groups, seen = [], set()
    for full in (l.strip() for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")):
        info = lane(full)
        if info["lane"] != "public" or info["repo"] in seen:
            continue
        seen.add(info["repo"])
        try:
            prs = recent(fetch("/repos/%s/pulls?state=all&sort=updated&direction=desc&per_page=100" % info["repo"]), since)
        except Exception:
            print("skip: " + full, file=sys.stderr)
            continue
        if len(prs) >= 2:
            groups.append((info["repo"], prs))
    print(render(groups), end="")


if __name__ == "__main__":
    main()

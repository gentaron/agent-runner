"""許可リストの各リポジトリについて「何のリポジトリか」を1行にまとめる（選ぶ係に渡す地図）。

scout/repos.txt に手書きの説明があればそれを使い、無いものは GitHub の説明文・言語・README の冒頭から作る。
取れないリポジトリは名前だけ載せる（fail-soft）。アーカイブ済みのものは載せない。
  catalog.py allowed-repos.txt scout/repos.txt > catalog.txt
  catalog.py allowed-repos.txt scout/repos.txt --scout > catalog.txt
--scout は夜間スカウト用。公開と確かめられたものだけを載せ、確認待ちの PR が
SCOUT_PENDING_MAX 件（既定 2）以上たまっているリポジトリは休ませる（読まれない試作を増やさない）。
"""
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
from lane import lane, pending  # noqa: E402


def api(path, raw=False):
    headers = {"User-Agent": "agent-runner-scout/1.0",
               "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"}
    if os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, headers=headers), timeout=20) as r:
        return r.read(200_000)


def clean(s, n):
    s = re.sub(r"```.*?```", " ", s or "", flags=re.S)
    s = re.sub(r"<[^>]+>|!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)", r"\1 ", s)
    s = re.sub(r"[\x00-\x1f\x7f#*`>|]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:n]


def skip_reason(full, limit, lane_of=lane, pending_of=pending):
    """夜間スカウトがこのリポジトリを選んではいけない理由。よければ None。"""
    info = lane_of(full)
    if info["lane"] != "public":
        return "非公開か、確かめられない"
    if info.get("archived"):
        return "アーカイブ済み"
    n = pending_of(info["repo"])
    if n is None:
        return "確認待ちの PR を数えられない"
    if n >= limit:
        return "確認待ちの PR が %d 件" % n
    return None


def main():
    scout = "--scout" in sys.argv[3:]
    limit = int(os.environ.get("SCOUT_PENDING_MAX", "2"))
    allowed = [l.strip() for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")]
    manual = dict(l.strip().split(": ", 1) for l in open(sys.argv[2], encoding="utf-8") if ": " in l)
    for full in allowed:
        name = full.split("/", 1)[1]
        if scout:
            why = skip_reason(full, limit)
            if why:
                print("rest: %s — %s" % (name, why), file=sys.stderr)
                continue
        if name in manual:
            print("%s: %s" % (name, manual[name]))
            continue
        try:
            meta = json.loads(api("/repos/" + full))
            if meta.get("archived"):
                continue
            desc = clean(meta.get("description"), 160)
            try:
                readme = clean(api("/repos/%s/readme" % full, raw=True).decode("utf-8", "replace"), 220)
            except Exception:
                readme = ""
            print("%s: %s" % (name, " / ".join(x for x in [desc, "lang=%s" % meta.get("language"), readme] if x)))
        except Exception:
            print("%s: (説明を取得できなかった)" % name)


if __name__ == "__main__":
    main()

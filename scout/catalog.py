"""許可リストの各リポジトリについて「何のリポジトリか」を1行にまとめる（選ぶ係に渡す地図）。

scout/repos.txt に手書きの説明があればそれを使い、無いものは GitHub の説明文・言語・README の冒頭から作る。
取れないリポジトリは名前だけ載せる（fail-soft）。アーカイブ済みのものは載せない。
  catalog.py allowed-repos.txt scout/repos.txt > catalog.txt
"""
import json
import os
import re
import sys
import urllib.request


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


def main():
    allowed = [l.strip() for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")]
    manual = dict(l.strip().split(": ", 1) for l in open(sys.argv[2], encoding="utf-8") if ": " in l)
    for full in allowed:
        name = full.split("/", 1)[1]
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

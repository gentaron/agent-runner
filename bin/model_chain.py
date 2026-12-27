#!/usr/bin/env python3
"""試すモデルの順番を作る。無料のものだけを、いま在庫があるものだけ残して、上から並べる。

  model_chain.py <最初のモデル> <models.txt>   → 1行1モデル

- 無料と分かる名前だけを通す（有料モデルを指定しても使わない）
- OpenCode Zen の無料モデルは入れ替わるので、公開の一覧に無いものを外す。一覧を取れなければ外さない
- OPENROUTER_API_KEY が無ければ openrouter/ は外す
"""
import json
import os
import sys
import urllib.request

ZEN = os.environ.get("ZEN_MODELS_URL", "https://opencode.ai/zen/v1/models")


def is_free(m):
    if m.startswith("opencode/"):
        return m == "opencode/big-pickle" or m.endswith("-free")
    # 上限価格 0 を opencode.json で固定しているのは、この1つだけ
    return m == "openrouter/openrouter/free"


def live_zen(opener=urllib.request.urlopen):
    try:
        req = urllib.request.Request(ZEN, headers={"User-Agent": "agent-runner/1.0"})
        with opener(req, timeout=15) as r:
            ids = {"opencode/" + str(m["id"]) for m in json.loads(r.read(5_000_000))["data"]}
        return ids or None
    except Exception:
        return None


def chain(first, listed, live, has_openrouter):
    out = []
    for m in [first] + listed:
        if m in out or not is_free(m):
            continue
        if m.startswith("openrouter/") and not has_openrouter:
            continue
        if live is not None and m.startswith("opencode/") and m not in live:
            continue
        out.append(m)
    return out


def main():
    listed = []
    if len(sys.argv) > 2 and os.path.exists(sys.argv[2]):
        with open(sys.argv[2], encoding="utf-8") as f:
            listed = [x.strip() for x in f if x.strip() and not x.lstrip().startswith("#")]
    result = chain(sys.argv[1], listed, live_zen(), bool(os.environ.get("OPENROUTER_API_KEY")))
    for m in [sys.argv[1]] + listed:
        if m not in result:
            print("skip: " + m, file=sys.stderr)
    print("\n".join(result))


if __name__ == "__main__":
    main()

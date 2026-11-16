"""依頼文と各リポジトリの説明の重なり（文字の2-gram）で候補を絞る。小型モデルに50個を一度に見せると外すので、上位だけ渡す。
  shortlist.py <catalog> <k>   （依頼文は環境変数 REQ）
出力: 1行1リポジトリ名、重なりの大きい順。どれも重ならなければ何も出さない（呼び出し側で全件に戻す）。
"""
import os
import re
import sys

STOP = set("ですますしてくださいのをにはがでとへやもからまでこのその".replace("", " ").split()) | {"して", "ください", "てく", "くだ", "さい", "直し", "変え", "えて", "追加", "修正", "を直", "を変", "のテ", "テス", "スト"}


def grams(s):
    s = re.sub(r"lang=\S+", " ", s.lower())
    s = re.sub(r"[^\w぀-ヿ一-鿿]+", " ", s)
    out = set()
    for w in s.split():
        if re.fullmatch(r"[a-z0-9_]+", w):
            if len(w) >= 3:
                out.add(w)
            continue
        out |= {w[i:i + 2] for i in range(len(w) - 1)}
    return out - STOP


def main():
    req = grams(os.environ.get("REQ", ""))
    k = int(sys.argv[2])
    scored = []
    for line in open(sys.argv[1], encoding="utf-8"):
        if ": " not in line:
            continue
        name, desc = line.rstrip("\n").split(": ", 1)
        d = grams(name + " " + desc)
        s = len(req & d)
        if s:
            scored.append((s, name))
    scored.sort(key=lambda x: -x[0])
    for _, n in scored[:k]:
        print(n)


if __name__ == "__main__":
    main()

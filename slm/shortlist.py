"""依頼文と各リポジトリの説明の重なり（文字の2-gram）で候補を絞る。小型モデルに50個を一度に見せると外すので、上位だけ渡す。
  shortlist.py <catalog> <k> [--sure]   （--sure は、確実な1件だけを出す。依頼文は環境変数 REQ）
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


def sure(scored):
    """一つだけ飛び抜けて重なっているなら、その名前。小型モデルが「該当なし」と外すのを防ぐ。
    よくある言い回しだけで決まらないよう、8個以上の重なりと、2位の2.5倍以上を求める。"""
    if not scored or scored[0][0] < 8:
        return None
    second = scored[1][0] if len(scored) > 1 else 0
    return scored[0][1] if scored[0][0] >= 2.5 * second else None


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
    if sys.argv[3:] == ["--sure"]:
        print(sure(scored) or "")
        return
    for _, n in scored[:k]:
        print(n)


if __name__ == "__main__":
    main()

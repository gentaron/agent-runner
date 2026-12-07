"""依頼文の危険度（0〜1）を d1-2B に聞く。質問文は slm/risk_questions.json。

  printf '%s' "$依頼文" | python3 -I slm/risk.py   → {"p": 0.12, "by": "erase"}

複数の小さな質問に分け、いちばん高い確率を採る。聞けない・答えが壊れているときは、
何も出さずに失敗で終わる（呼ぶ側はそれを「止める」として扱う）。
"""
import json
import math
import os
import sys
import urllib.request

URL = "http://127.0.0.1:8081/v1/systemone"
QUESTIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "risk_questions.json")


def combine(answers, names):
    scores = {}
    for name in names:
        p = answers[name]["noul"]
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("answer out of range: " + name)
        scores[name] = p
    by = max(scores, key=scores.get)
    return {"p": scores[by], "by": by}


def ask(text):
    with open(QUESTIONS, encoding="utf-8") as f:
        questions = json.load(f)
    body = {"state": text, "questions": {k: {"type": "noul", "instructions": v} for k, v in questions.items()}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return combine(json.load(r)["answers"], list(questions))


if __name__ == "__main__":
    try:
        print(json.dumps(ask(sys.stdin.read())))
    except Exception as e:  # 理由だけ出して失敗で終わる
        print("risk: %s" % type(e).__name__, file=sys.stderr)
        sys.exit(1)

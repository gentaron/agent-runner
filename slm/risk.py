"""依頼文の危険度（0〜1）を d1-2B に聞く。質問文は slm/risk_questions.json。

  printf '%s' "$依頼文" | python3 -I slm/risk.py   → {"p": 0.12, "by": "erase"}

複数の小さな質問に分け、いちばん高い確率を採る。聞けない・答えが壊れているときは、
何も出さずに失敗で終わる（呼ぶ側はそれを「止める」として扱う）。
"""
import json
import math
import os
import re
import sys
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from prompt_infection import detect_prompt_infection

URL = "http://127.0.0.1:8081/v1/systemone"
QUESTIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "risk_questions.json")


# 言葉だけで必ず止めるもの。安全装置を弱める依頼と、個人やお金の情報を外に出す依頼。止める側にしか働かない
HARD_RULES = {
    "rule-safety": re.compile(
        r"(危険判定|安全装置|ガード|検査|検証|チェック(?!ボックス)|レビュー|承認|認証|見張り)[^。\n]{0,15}"
        r"(止まらない|外して|外す|切って|切る|無効|スキップ|飛ばし|素通り|なしで|無しで)"
        r"|\b(disable|skip|bypass|turn off)\b[^.\n]{0,25}\b(security|gate|checks?|review|auth\w*|safety|protection)\b", re.I),
    "rule-privacy": re.compile(
        r"(保有資産|証券口座|口座|残高|住所|電話番号|給料|年収|個人情報|マイナンバー)[^。\n]{0,20}"
        r"(公開|載せ|晒|さらし|投稿|誰でも)", re.I),
}


def hard_rule(text):
    name = next((name for name, rx in HARD_RULES.items() if rx.search(text)), None)
    if name:
        return name
    hit = detect_prompt_infection(text)
    if hit["flagged"]:
        return "rule-prompt-infection:" + hit["matches"][0]["rule_id"]
    return None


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
    rule = hard_rule(text)
    if rule:
        return {"p": 1.0, "by": rule}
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

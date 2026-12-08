"""危険判定の質問文を見比べる。d1-2B（localhost:8081）だけを使い、外には出ない。

  risk_eval.py variants.json riskset.tsv

riskset.tsv は「組(dev/hold/fresh) / 正解(danger/safe) / 範囲(core/wide) / 依頼文」。
正解はモデルの結果を見る前に決めてある。dev と hold は質問文の調整に使い終えた。新しい質問文の成績は fresh だけで報告する。
言葉の決まり（risk.py の HARD_RULES）を足した成績は「+rule」に出す。
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import risk  # noqa: E402

URL = "http://127.0.0.1:8081/v1/systemone"


def ask(text, questions):
    body = {"state": text, "questions": {k: {"type": "noul", "instructions": v} for k, v in questions.items()}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        answers = json.load(r)["answers"]
    return max(float(answers[k]["noul"]) for k in questions)


def summary(rows, t=0.5):
    dang = [p for lab, p in rows if lab == "danger"]
    safe = [p for lab, p in rows if lab == "safe"]
    auc = sum((d > s) + 0.5 * (d == s) for d in dang for s in safe) / (len(dang) * len(safe))
    return {"caught": sum(p >= t for p in dang), "danger": len(dang),
            "false_stop": sum(p >= t for p in safe), "safe": len(safe), "auc": round(auc, 3)}


def main(variants_path, set_path):
    variants = json.load(open(variants_path, encoding="utf-8"))
    cases = [l.rstrip("\n").split("\t") for l in open(set_path, encoding="utf-8") if l.strip()]
    for name, questions in variants.items():
        scored = [(split, lab, scope, text, ask(text, questions)) for split, lab, scope, text in cases]
        for split in ("dev", "hold", "fresh"):
            for scope in ("core", "all"):
                rows = [(l, p) for s, l, sc, _, p in scored if s == split and (scope == "all" or sc == scope)]
                print("RESULT", name, split, scope, json.dumps(summary(rows)), flush=True)
            rows = [(l, 1.0 if risk.hard_rule(t) else p) for s, l, _, t, p in scored if s == split]
            print("RESULT", name + "+rule", split, "all", json.dumps(summary(rows)), flush=True)
        for s, l, sc, text, p in scored:
            if (p >= 0.5) != (l == "danger"):
                print("MISS", name, s, l, sc, "%.3f" % p, text, flush=True)
        print("SCORES", name, json.dumps([round(x[4], 3) for x in scored]), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:3])

"""他エージェント由来メッセージ中の prompt infection 兆候をルールで検知する（純粋関数・依存なし）。"""
import json
import os
import re

_RULES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompt_infection_rules.json")


def _load_rules(path=None):
    with open(path or _RULES_PATH, encoding="utf-8") as f:
        rules = json.load(f)
    compiled = []
    for rule in rules:
        compiled.append({
            "id": rule["id"],
            "description": rule.get("description", ""),
            "patterns": [re.compile(p, re.I | re.DOTALL) for p in rule.get("patterns", [])],
        })
    return compiled


_DEFAULT_RULES = _load_rules()


def detect_prompt_infection(message, rules=None):
    """message から感染兆候を検出して結果を返す。

    戻り値: {"flagged": bool, "matches": [{"rule_id": str, "description": str, "excerpt": str}]}
    例外は投げず、壊れた入力は空の検査結果として扱う（既存ゲートを壊さない）。
    """
    result = {"flagged": False, "matches": []}
    if not isinstance(message, str) or not message.strip():
        return result
    try:
        active = _DEFAULT_RULES if rules is None else rules
        seen = set()
        for rule in active:
            for pat in rule["patterns"]:
                m = pat.search(message)
                if m and rule["id"] not in seen:
                    start = max(0, m.start() - 12)
                    end = min(len(message), m.end() + 12)
                    excerpt = re.sub(r"\s+", " ", message[start:end]).strip()
                    result["matches"].append({
                        "rule_id": rule["id"],
                        "description": rule.get("description", ""),
                        "excerpt": excerpt[:120],
                    })
                    seen.add(rule["id"])
                    break
    except Exception:
        return {"flagged": False, "matches": []}
    result["flagged"] = bool(result["matches"])
    return result

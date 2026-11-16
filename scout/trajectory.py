"""coding agent の実行ログから高レベル行動を抽出するルールベース関数。"""

import re

# (ラベル, パターン) の順で最初に当たったものを採用する。
_RULES = [
    (
        "test_execution",
        re.compile(
            r"\bpytest\b|\bunittest\b|\bgo test\b|\bcargo test\b|\bnpm test\b|"
            r"\byarn test\b|\bpnpm test\b|\bmake test\b|\btox\b|\bnosetests\b|"
            r"\brspec\b|\bjest\b|\bvitest\b"
        ),
    ),
    (
        "repo_search",
        re.compile(
            r"\b(?:rg|grep|git grep|ag|ack)\b|\bfind\s+\S|"
            r"\b(?:glob|search)\b|searching for|locat(?:e|ing) (?:files?|symbol)"
        ),
    ),
    (
        "file_edit",
        re.compile(
            r"\b(?:sed -i|apply_patch|patch)\b|"
            r"\b(?:edit|write|create|modify|update|overwrite)\b[^\n]*\bfile\b|"
            r"\b(?:Edit|Write|StrReplace|apply_diff)\b"
        ),
    ),
]

_SPLIT = re.compile(r"\n+")


def extract_actions(log_text):
    """ログ文字列から高レベル行動ラベルの列を返す。"""
    if not log_text:
        return []
    actions = []
    for chunk in _SPLIT.split(log_text):
        line = chunk.strip()
        if not line:
            continue
        for label, pattern in _RULES:
            if pattern.search(line):
                actions.append(label)
                break
    return actions

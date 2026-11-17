"""振り分け結果の出力形式ごとに、整形は正しいが意味が違う silent error を検出する。

route.sh は jq で JSON を読むだけなので、repo や decision がずれても下流は気づけない。
ここでは JSON・フラット・ネストの3形式を同じ意味の辞書に戻し、期待値と照合する。
外部モデルやネットワークは使わない。
"""
import json

FIELDS = ("repo", "task", "decision")


class FormatError(ValueError):
    """出力がその形式として読めない。"""


class SemanticError(ValueError):
    """形式は読めるが、期待した意味と違う。"""


def _require_fields(obj, where):
    if not isinstance(obj, dict):
        raise FormatError("%s: オブジェクトではない" % where)
    missing = [key for key in FIELDS if key not in obj]
    if missing:
        raise FormatError("%s: 項目がない: %s" % (where, ",".join(missing)))
    out = {}
    for key in FIELDS:
        value = obj[key]
        if not isinstance(value, str) or not value.strip():
            raise FormatError("%s: %s が空" % (where, key))
        out[key] = value.strip()
    return out


def _parse_json(raw):
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise FormatError("json: %s" % exc) from exc
    return _require_fields(obj, "json")


def _parse_flat(raw):
    obj = {}
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise FormatError("flat: '=' のない項目: %s" % part)
        key, value = part.split("=", 1)
        key = key.strip()
        if key in obj:
            raise FormatError("flat: 重複した項目: %s" % key)
        obj[key] = value.strip()
    return _require_fields(obj, "flat")


def _parse_nested(raw):
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise FormatError("nested: %s" % exc) from exc
    if not isinstance(obj, dict) or set(obj) != {"route"}:
        raise FormatError("nested: route だけを持つオブジェクトではない")
    return _require_fields(obj["route"], "nested.route")


PARSERS = {"json": _parse_json, "flat": _parse_flat, "nested": _parse_nested}


def decode(raw, fmt):
    """1つの出力を、形式に依存しない {repo, task, decision} に戻す。"""
    try:
        parse = PARSERS[fmt]
    except KeyError as exc:
        raise FormatError("unknown format: %s" % fmt) from exc
    return parse(raw)


def validate_route(raw, expected, fmt):
    """整形だけでなく意味まで確かめ、違えば SemanticError を投げる。"""
    got = decode(raw, fmt)
    want = _require_fields(expected, "expected")
    wrong = [key for key in FIELDS if got[key] != want[key]]
    if wrong:
        detail = ", ".join("%s=%r" % (key, got[key]) for key in wrong)
        raise SemanticError("parsed but wrong: %s" % detail)
    return got

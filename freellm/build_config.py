#!/usr/bin/env python3
"""FreeLLMAPI の起動設定（宣言的設定 JSON）を作る。依存なし・通信なし。

入力（環境変数）
  FREELLM_KEYS_JSON      プロバイダーのキー（Secrets から）。次のどちらかの形:
                           [{"platform": "groq", "key": "gsk_..."}, ...]
                           {"keys": [{"platform": "groq", "key": "gsk_..."}, ...]}
  FREELLM_ALLOW_KEYLESS  キーなしで使えるプロバイダーのうち、あえて使うもの（カンマ区切り）。
                         既定は空 = 全部止める。合成データだけを流す動作確認用。
  FREELLM_ADMIN_PASSWORD 管理画面アカウントのパスワード（起動スクリプトが毎回ランダムに作る）

出力
  第1引数のパスに設定 JSON を書く（権限 600）。標準出力には件数だけを出し、キーの値は出さない。

守っていること
  - 有料機能（license）と、任意の URL への転送（custom / baseUrl）は受け付けない。無料枠だけ
  - キーなしのプロバイダーは既定で全部止める。kilo は入出力を学習に使うと明記、
    aihorde と hfspaces は個人が運営する計算機に中身が渡る。非公開リポジトリのコードは流さない
  - 管理アカウントを設定で先に作り、起動直後の「誰でも初期設定できる」窓を閉じる
"""
import json
import os
import re
import sys

# キーなしで動くプロバイダー全部（v0.16.71 の getAllProviders() で keyless のもの。2026-12-11 に確認）。
# 何も書かなければ FreeLLMAPI は初回にこれらを自動で有効にするので、全部「無効の行」を先に置く
KEYLESS = ("aihorde", "aisense", "classifierdev", "halx", "hfspaces", "keenable",
           "kilo", "ovh", "parallel", "sttai", "tanod")
# あえて有効にしてよいのは、会社が運営するチャット用の2つだけ（合成データの動作確認用）。
# kilo は入出力を学習に使うと明記されている。aihorde・hfspaces は個人の計算機に中身が渡るので許さない
OPT_IN_OK = ("kilo", "ovh")
PLATFORM = re.compile(r"^[a-z0-9][a-z0-9-]{1,31}$")
MAX_KEY_CHARS = 4096
MAX_ENTRIES = 64
ADMIN_EMAIL = "agent-runner@example.invalid"


class ConfigError(Exception):
    pass


def parse_keys(raw):
    """Secrets の中身を検める。エラー文にキーの値は入れない。"""
    if raw is None or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise ConfigError("FREELLM_KEYS_JSON is not valid JSON")
    if isinstance(data, dict):
        extra = set(data) - {"keys"}
        if extra:
            raise ConfigError("only a 'keys' list is accepted (found: " + ", ".join(sorted(extra)) + ")")
        data = data.get("keys", [])
    if not isinstance(data, list):
        raise ConfigError("keys must be a list")
    if len(data) > MAX_ENTRIES:
        raise ConfigError("too many key entries")
    out = []
    for i, entry in enumerate(data):
        where = "keys[" + str(i) + "]"
        if not isinstance(entry, dict):
            raise ConfigError(where + " must be an object")
        extra = set(entry) - {"platform", "key", "label", "enabled"}
        if extra:
            raise ConfigError(where + ": unsupported field(s) " + ", ".join(sorted(extra)))
        platform = entry.get("platform")
        if not isinstance(platform, str) or not PLATFORM.fullmatch(platform.strip()):
            raise ConfigError(where + ": platform must be a lowercase provider id")
        platform = platform.strip()
        if platform == "custom":
            raise ConfigError(where + ": custom endpoints are not allowed here")
        key = entry.get("key")
        if not isinstance(key, str) or not key.strip():
            raise ConfigError(where + " (" + platform + "): key is missing")
        if len(key) > MAX_KEY_CHARS or any(c in key for c in "\r\n\x00"):
            raise ConfigError(where + " (" + platform + "): key has an invalid shape")
        clean = {"platform": platform, "key": key.strip()}
        label = entry.get("label")
        if label is not None:
            if not isinstance(label, str) or len(label) > 64:
                raise ConfigError(where + ": label must be a short string")
            clean["label"] = label
        enabled = entry.get("enabled")
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise ConfigError(where + ": enabled must be true or false")
            clean["enabled"] = enabled
        out.append(clean)
    return out


def parse_allow(raw):
    allow = {p.strip() for p in (raw or "").split(",") if p.strip()}
    refused = allow - set(OPT_IN_OK)
    if refused:
        raise ConfigError("FREELLM_ALLOW_KEYLESS accepts only " + ", ".join(OPT_IN_OK) + " (got: " + ", ".join(sorted(refused)) + ")")
    return allow


def build(keys_raw, allow_raw, admin_password):
    if not admin_password or len(admin_password) < 16:
        raise ConfigError("admin password must be at least 16 characters")
    keys = parse_keys(keys_raw)
    allow = parse_allow(allow_raw)
    keyed = {k["platform"] for k in keys}
    entries = list(keys)
    # キーを入れていないキーなしプロバイダーは「無効の行」を先に作る。
    # FreeLLMAPI は行のないキーなしプロバイダーを初回に自動で有効化するので、それを防ぐ
    for platform in KEYLESS:
        if platform in keyed:
            continue
        entries.append({"platform": platform, "label": "agent-runner", "enabled": platform in allow})
    return {
        "admin": {"email": ADMIN_EMAIL, "password": admin_password},
        "keys": entries,
    }, {"keyed": sorted(keyed), "keyless_on": sorted(allow - keyed)}


def main(argv):
    if len(argv) != 2:
        print("usage: build_config.py OUTPUT_PATH", file=sys.stderr)
        return 2
    try:
        config, summary = build(
            os.environ.get("FREELLM_KEYS_JSON", ""),
            os.environ.get("FREELLM_ALLOW_KEYLESS", ""),
            os.environ.get("FREELLM_ADMIN_PASSWORD", ""),
        )
    except ConfigError as e:
        print("::error::freellm config: " + str(e), file=sys.stderr)
        return 1
    fd = os.open(argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(config, f)
    print("keyed providers: " + (", ".join(summary["keyed"]) or "none"))
    print("keyless providers on: " + (", ".join(summary["keyless_on"]) or "none"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

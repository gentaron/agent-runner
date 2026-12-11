#!/usr/bin/env python3
"""FreeLLMAPI が本当に答えるかを、合成の短い文だけで確かめる。依存なし。

start.sh のあとに動かす。FREELLM_BASE_URL と FREELLM_API_KEY を使う。
確かめること
  1. OpenAI 形式（/v1/chat/completions）で答えが返るか ← OpenCode が使う経路。失敗なら終了コード 1
  2. Anthropic 形式（/v1/messages）で答えが返るか     ← Claude Code が使う経路。結果は記録だけ
  3. ツール呼び出しが返るか                          ← コーディング用途の目安。結果は記録だけ
どのプロバイダーが答えたか（X-Routed-Via）と、途中で落ちた先（X-Fallback-Trail）も記録する。
秘密情報や依頼文は流さない。送るのは下の固定文だけ。
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("FREELLM_BASE_URL", "http://127.0.0.1:3001/v1").rstrip("/")
ORIGIN = BASE[: -len("/v1")] if BASE.endswith("/v1") else BASE
KEY = os.environ.get("FREELLM_API_KEY", "")
PROMPT = "Reply with exactly one word: READY"


def call(url, body, headers, timeout=180):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST")
    req.add_header("content-type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
            return r.status, data, dict(r.headers), time.time() - t0
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            data = {}
        return e.code, data, dict(e.headers), time.time() - t0
    except Exception as e:  # 接続できない・時間切れ
        return 0, {"error": {"message": type(e).__name__}}, {}, time.time() - t0


def trail(headers):
    h = {k.lower(): v for k, v in headers.items()}
    return h.get("x-routed-via", "-"), h.get("x-fallback-trail", "")


def short(text, n=60):
    text = " ".join(str(text).split())
    return text[:n] + ("…" if len(text) > n else "")


def main():
    if not KEY:
        print("::error::FREELLM_API_KEY がありません（start.sh が成功していない）")
        return 1
    lines = ["## FreeLLMAPI 動作確認（合成の固定文だけ）", ""]
    ok = True

    status, data, headers, secs = call(
        BASE + "/chat/completions",
        {"model": "auto", "messages": [{"role": "user", "content": PROMPT}], "max_tokens": 16, "temperature": 0},
        {"Authorization": "Bearer " + KEY},
    )
    via, fell = trail(headers)
    text = ""
    try:
        text = data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        pass
    passed = status == 200 and bool(text.strip())
    ok &= passed
    lines.append(f"- OpenAI 形式: {'成功' if passed else '失敗'}（HTTP {status}、{secs:.1f} 秒、担当 {via}）答え「{short(text)}」")
    if fell:
        lines.append(f"  - 途中で落ちた先: {short(fell, 200)}")

    status, data, headers, secs = call(
        ORIGIN + "/v1/messages",
        {"model": "auto", "max_tokens": 16, "messages": [{"role": "user", "content": PROMPT}]},
        {"x-api-key": KEY, "anthropic-version": "2023-06-01"},
    )
    via, _ = trail(headers)
    text = ""
    try:
        text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    except (KeyError, TypeError):
        pass
    lines.append(f"- Anthropic 形式: {'成功' if status == 200 and text.strip() else '失敗'}（HTTP {status}、{secs:.1f} 秒、担当 {via}）")

    tool = {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get the weather for a city",
            "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
        },
    }
    status, data, headers, secs = call(
        BASE + "/chat/completions",
        {"model": "auto", "messages": [{"role": "user", "content": "What is the weather in Kuala Lumpur? Use the tool."}],
         "tools": [tool], "tool_choice": "auto", "max_tokens": 64, "temperature": 0},
        {"Authorization": "Bearer " + KEY},
    )
    via, _ = trail(headers)
    calls = []
    try:
        calls = data["choices"][0]["message"].get("tool_calls") or []
    except (KeyError, IndexError, TypeError, AttributeError):
        pass
    lines.append(f"- ツール呼び出し: {'返った' if calls else '返らなかった'}（HTTP {status}、{secs:.1f} 秒、担当 {via}）")

    report = "\n".join(lines) + "\n"
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(report)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

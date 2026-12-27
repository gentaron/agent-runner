#!/usr/bin/env bash
# OpenCode を「失敗しても粘る・失敗したら正直に言う」形で動かす。
#
# 入力（環境変数）
#   PROMPT        依頼文
#   MODEL         最初に使うモデル
#   MODELS_FILE   予備のモデル一覧（1行1つ。MODEL が失敗したら上から順に試す）
#   RESULT_DIR    結果を書き出す場所
#   TARGET_DIR    作業するリポジトリ
#   MAX_ATTEMPTS  試す回数の上限（既定 3）
#   ATTEMPT_SECS  1回あたりの制限時間（既定 480 秒）
#
# 出力（RESULT_DIR）
#   status        ok / failed
#   model         最後に成功したモデル
#   answer.md     OpenCode の最終的な答え（ツールの途中経過は含めない）
#   attempts.txt  試した順の記録（モデル、結果、理由、秒数）
#   raw-*.jsonl   各回の生ログ（調査用）
set -uo pipefail

: "${PROMPT:?}" "${MODEL:?}" "${RESULT_DIR:?}" "${TARGET_DIR:?}"
MAX_ATTEMPTS="${MAX_ATTEMPTS:-3}"
ATTEMPT_SECS="${ATTEMPT_SECS:-480}"
mkdir -p "$RESULT_DIR"
: > "$RESULT_DIR/attempts.txt"
echo failed > "$RESULT_DIR/status"

# 試す順番：指定モデル → 予備。無料で、いま在庫があるものだけ（bin/model_chain.py）
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mapfile -t chain < <(python3 -I "$here/model_chain.py" "$MODEL" "${MODELS_FILE:-}")
[ "${#chain[@]}" -gt 0 ] || echo "- | $MODEL | 失敗 | 0s | 使える無料モデルがない" >> "$RESULT_DIR/attempts.txt"

# 同じ窓口（opencode/ など）の残りに、別の窓口の予備があるか
other_provider_left() {
  local p=$1 i
  for ((i = pos + 1; i < ${#chain[@]}; i++)); do [ "${chain[$i]%%/*}" != "$p" ] && return 0; done
  return 1
}

# 一時的なエラー（もう一度やれば通る可能性があるもの）
transient='rate.?limit|429|too many requests|overloaded|503|502|504|timeout|timed out|ECONNRESET|ETIMEDOUT|socket hang up|fetch failed|temporarily|try again'

extract_answer() {
  # --format json の出力から、アシスタントの文章だけを取り出す
  jq -rs '
    [ .[] | objects
      | (.part // .properties.part // .) as $p
      | select(($p.type // "") == "text")
      | ($p.text // empty) ] | map(select(length > 0)) | last // empty
  ' "$1" 2>/dev/null
}

find_error() {
  jq -rs '
    [ .[] | objects
      | select((.type // "") == "error" or (.error != null) or ((.properties.error // null) != null))
      | (.error.data.message // .error.message // .properties.error.data.message // .properties.error.message // .message // (.error|tostring)) ]
    | map(select(. != null and . != "")) | first // empty
  ' "$1" 2>/dev/null
}

n=0
limited=" "
for pos in "${!chain[@]}"; do
  m=${chain[$pos]}
  provider=${m%%/*}
  [ "$n" -lt "$MAX_ATTEMPTS" ] || break
  # 回数の上限は窓口ごとにかかる。当たった窓口の残りは飛ばして、別の窓口へ移る
  case "$limited" in *" $provider "*) continue ;; esac
  n=$((n + 1))
  raw="$RESULT_DIR/raw-$n.jsonl"
  # 前の回の書きかけを捨ててから始める
  git -C "$TARGET_DIR" reset -q --hard HEAD
  git -C "$TARGET_DIR" clean -qfdx -e node_modules

  t0=$(date +%s)
  # 鍵は、その窓口を使う回にだけ渡す。題名づけの小さいモデルも同じ窓口にそろえる
  if [ "$provider" = openrouter ]; then
    scope=(-u OPENCODE_API_KEY OPENCODE_CONFIG_CONTENT='{"small_model":"openrouter/openrouter/free"}')
  else
    scope=(-u OPENROUTER_API_KEY)
  fi
  (cd "$TARGET_DIR" && env "${scope[@]}" timeout --kill-after=20 "$ATTEMPT_SECS" \
     opencode run --pure --format json -m "$m" "$PROMPT") > "$raw" 2> "$RESULT_DIR/stderr-$n.txt"
  code=$?
  secs=$(( $(date +%s) - t0 ))

  answer=$(extract_answer "$raw")
  err=$(find_error "$raw")
  [ -z "$err" ] && err=$(grep -iE 'error|failed|insufficient' "$RESULT_DIR/stderr-$n.txt" | tail -1)
  changed=$(git -C "$TARGET_DIR" status --porcelain | wc -l)

  reason=""
  if [ "$code" -eq 124 ] || [ "$code" -eq 137 ]; then reason="時間切れ（${ATTEMPT_SECS}秒）"
  elif [ "$code" -ne 0 ]; then reason="終了コード $code: ${err:-不明}"
  elif [ -n "$err" ]; then reason="エラー: $err"
  elif [ -z "$answer" ] && [ "$changed" -eq 0 ]; then reason="答えも変更も空"
  fi

  if [ -z "$reason" ]; then
    echo "$n | $m | 成功 | ${secs}s" >> "$RESULT_DIR/attempts.txt"
    printf '%s\n' "$answer" > "$RESULT_DIR/answer.md"
    echo "$m" > "$RESULT_DIR/model"
    echo ok > "$RESULT_DIR/status"
    exit 0
  fi

  echo "$n | $m | 失敗 | ${secs}s | ${reason:0:300}" >> "$RESULT_DIR/attempts.txt"
  echo "::warning::OpenCode attempt $n with $m failed: ${reason:0:200}"
  if printf '%s' "$reason" | grep -qiE 'rate.?limit|429|too many requests' && other_provider_left "$provider"; then
    limited+="$provider "
    continue
  fi
  # 一時的なエラーなら少し待つ（次のモデルでも同じ混雑に当たりやすいので）
  if printf '%s' "$reason" | grep -qiE "$transient"; then sleep $((n * 10)); fi
done

# 全部だめだったときは、書きかけの変更を残さない
git -C "$TARGET_DIR" reset -q --hard HEAD
git -C "$TARGET_DIR" clean -qfdx -e node_modules
exit 0

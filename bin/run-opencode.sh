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

# 試す順番：指定モデル → 予備（重複は除く）
mapfile -t chain < <( { echo "$MODEL"; [ -n "${MODELS_FILE:-}" ] && grep -vE '^\s*(#|$)' "$MODELS_FILE"; } | awk '!seen[$0]++' | head -n "$MAX_ATTEMPTS")

# 失敗の種類（OPS-001）。種類ごとに「待つ／次へ／やめる」を決める。
#   auth       : 鍵の誤り・権限なし。どのモデルでも同じ鍵なので、やり直さずに止める
#   rate_limit : 429。指数バックオフ＋ゆらぎで待ってから次のモデルへ（同じ提供元の共通枠に当たりやすい）
#   transient  : 5xx・通信切れ。少し待って次へ
#   timeout    : 時間切れ。待たずに次へ
auth_re='\b(401|403)\b|unauthori[sz]ed|invalid.?api.?key|api key.*(invalid|missing)|forbidden'
rate_re='rate.?limit|\b429\b|too many requests|quota exceeded|free.?tier.?limit'
transient_re='overloaded|\b50[234]\b|ECONNRESET|ETIMEDOUT|socket hang up|fetch failed|temporarily|try again|timed out'
BACKOFF_BASE="${BACKOFF_BASE:-15}"
BACKOFF_CAP="${BACKOFF_CAP:-120}"
classify() {
  local r="$1"
  if printf '%s' "$r" | grep -qiE "$rate_re"; then echo rate_limit
  elif printf '%s' "$r" | grep -qiE "$auth_re"; then echo auth
  elif printf '%s' "$r" | grep -q '時間切れ'; then echo timeout
  elif printf '%s' "$r" | grep -qiE "$transient_re"; then echo transient
  else echo other
  fi
}
backoff_secs() {  # n回目の待ち時間: base*2^(n-1) + 0〜base-1 のゆらぎ、上限 cap
  local n="$1" d
  d=$(( BACKOFF_BASE * (1 << (n - 1)) + RANDOM % BACKOFF_BASE ))
  [ "$d" -gt "$BACKOFF_CAP" ] && d="$BACKOFF_CAP"
  echo "$d"
}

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
for m in "${chain[@]}"; do
  n=$((n + 1))
  raw="$RESULT_DIR/raw-$n.jsonl"
  # 前の回の書きかけを捨ててから始める
  git -C "$TARGET_DIR" reset -q --hard HEAD
  git -C "$TARGET_DIR" clean -qfdx -e node_modules

  t0=$(date +%s)
  (cd "$TARGET_DIR" && timeout --kill-after=20 "$ATTEMPT_SECS" \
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

  kind=$(classify "$reason")
  echo "$kind" > "$RESULT_DIR/failure_kind"
  echo "$n | $m | 失敗($kind) | ${secs}s | ${reason:0:300}" >> "$RESULT_DIR/attempts.txt"
  echo "::warning::OpenCode attempt $n with $m failed ($kind): ${reason:0:200}"
  [ "$n" -ge "${#chain[@]}" ] && break
  case "$kind" in
    auth) echo "::error::認証エラーのため、ほかのモデルでのやり直しをやめます（同じ鍵では通らない）"; break ;;
    rate_limit) w=$(backoff_secs "$n"); echo "429: ${w}秒待ってから次へ"; sleep "$w" ;;
    transient) sleep $(( 5 + RANDOM % 10 )) ;;
  esac
done

# 全部だめだったときは、書きかけの変更を残さない
git -C "$TARGET_DIR" reset -q --hard HEAD
git -C "$TARGET_DIR" clean -qfdx -e node_modules
exit 0

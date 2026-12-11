#!/usr/bin/env bash
# FreeLLMAPI（無料枠をまとめて自動で切り替えるルーター）を、このジョブの中だけで起動する。
#
#   bash freellm/start.sh [--optional]
#
# --optional を付けると、何が起きてもジョブは止めない（OpenCode は今までの無料モデルで続ける）。
#
# 入力（環境変数）
#   FREELLM_IMAGE          コンテナイメージ。@sha256: のダイジェストで固定したものだけ受け付ける
#   FREELLM_KEYS_JSON      プロバイダーのキー（Secrets）。空ならルーターは起動しない
#   FREELLM_ALLOW_KEYLESS  キーなしプロバイダーを使う場合だけ（合成データの動作確認用）。既定は空
#   FREELLM_ALLOW_TAG      1 ならタグ指定のイメージも許す（ダイジェストを調べる初回の動作確認だけ）
#   FREELLM_READY_SECS     起動を待つ秒数（既定 150）
#
# 出力（$GITHUB_ENV。無ければ標準出力）
#   FREELLM_READY=1/0、FREELLM_API_KEY（このジョブ限りの統一キー。マスク済み）、FREELLM_BASE_URL
#
# 守っていること
#   - 127.0.0.1 だけで待ち受ける。DB はメモリ上（tmpfs）で、ジョブが終われば消える
#   - プロバイダーのキーはこのステップの環境変数にしか来ない。OpenCode に渡すのは使い捨ての統一キーだけ
#   - 暗号化キーと管理パスワードは毎回ランダム。管理パスワードはどこにも書き残さない
#   - コンテナは一般ユーザー・読み取り専用ルート・全権限剥奪・メモリ上限つき
#   - 同じ仮想マシン上の別プロセス（docker を使えるもの）からは守り切れない。
#     だから入れるキーは「カード未登録の無料アカウントのもの」に限る（漏れても失うのは無料枠だけ）
set -uo pipefail

optional=0
[ "${1:-}" = "--optional" ] && optional=1
here=$(cd "$(dirname "$0")" && pwd)
port=3001
name=freellm
base="http://127.0.0.1:${port}"
ready_secs="${FREELLM_READY_SECS:-150}"
image="${FREELLM_IMAGE:-}"
work=""

emit() {
  if [ -n "${GITHUB_ENV:-}" ]; then echo "$1" >> "$GITHUB_ENV"; else echo "$1"; fi
}

cleanup_files() {
  [ -n "$work" ] && rm -rf "$work"
}

fail() {
  echo "::warning::FreeLLMAPI を使わずに続けます: $1"
  if [ "${FREELLM_DEBUG_LOGS:-0}" = "1" ]; then
    docker logs --tail 60 "$name" 2>&1 | sed 's/^/  | /' || true
  fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  cleanup_files
  emit "FREELLM_READY=0"
  if [ "$optional" = "1" ]; then exit 0; fi
  exit 1
}

if [ -z "${FREELLM_KEYS_JSON:-}" ] && [ -z "${FREELLM_ALLOW_KEYLESS:-}" ]; then
  echo "FreeLLMAPI: 未設定（Secrets の FREELLM_KEYS_JSON が空）。起動しません"
  emit "FREELLM_READY=0"
  exit 0
fi

if [[ ! "$image" =~ ^ghcr\.io/tashfeenahmed/freellmapi(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}$ ]]; then
  if [ "${FREELLM_ALLOW_TAG:-0}" = "1" ] && [[ "$image" =~ ^ghcr\.io/tashfeenahmed/freellmapi:[A-Za-z0-9._-]+$ ]]; then
    echo "::notice::タグ指定のイメージで起動します（ダイジェスト確認用の動作確認のみ）"
  else
    fail "イメージがダイジェストで固定されていません"
  fi
fi

for cmd in docker curl jq openssl python3; do
  command -v "$cmd" >/dev/null || fail "$cmd がありません"
done

work=$(mktemp -d "${RUNNER_TEMP:-/tmp}/freellm.XXXXXX") || fail "作業フォルダを作れません"
chmod 700 "$work"
umask 077

admin_pw=$(openssl rand -hex 24)
FREELLM_ADMIN_PASSWORD="$admin_pw" python3 -I "$here/build_config.py" "$work/config.json" \
  || fail "FREELLM_KEYS_JSON の形が正しくありません（値は表示しません）"
# コンテナは同じ uid で動かすので、600 のままで読める
printf 'ENCRYPTION_KEY=%s\n' "$(openssl rand -hex 32)" > "$work/env"
cat >> "$work/env" <<'EOF'
FREEAPI_CONFIG_PATH=/run/freellm/config.json
FREELLMAPI_UPDATE_CHECK=off
REQUEST_ANALYTICS_LOG_CLIENT=false
FREELLMAPI_CONTEXT_HANDOFF=on_model_switch
VALIDATE_TOOL_ARGUMENTS=1
FALLBACK_DETAIL_HEADER=1
EOF

docker pull -q "$image" >/dev/null || fail "イメージを取得できません"
uid=$(id -u)
gid=$(id -g)
docker run -d --name "$name" \
  --user "${uid}:${gid}" \
  --read-only \
  --tmpfs /tmp:rw,mode=1777 \
  --tmpfs "/app/server/data:rw,mode=0700,uid=${uid},gid=${gid}" \
  --cap-drop ALL \
  --security-opt no-new-privileges \
  --pids-limit 512 \
  --memory 1g \
  -p "127.0.0.1:${port}:3001" \
  -v "$work/config.json:/run/freellm/config.json:ro" \
  --env-file "$work/env" \
  "$image" >/dev/null || fail "コンテナを起動できません"
rm -f "$work/env"

# 管理アカウントでログインして、このジョブ限りの統一キーを受け取る（パスワードは argv に出さない）
jq -n --arg e "agent-runner@example.invalid" --arg p "$admin_pw" '{email: $e, password: $p}' > "$work/login.json"
unset admin_pw
token=""
deadline=$(( $(date +%s) + ready_secs ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  if ! docker ps -q --filter "name=^${name}$" --filter status=running | grep -q .; then
    fail "コンテナが止まりました"
  fi
  token=$(curl -sS -m 5 -H 'content-type: application/json' --data @"$work/login.json" \
    "$base/api/auth/login" 2>/dev/null | jq -r '.token // empty' 2>/dev/null)
  [ -n "$token" ] && break
  sleep 2
done
rm -f "$work/login.json"
[ -n "$token" ] || fail "起動を待ちきれませんでした（ログインできない）"

printf 'Authorization: Bearer %s\n' "$token" > "$work/auth.hdr"
key=$(curl -sS -m 10 -H @"$work/auth.hdr" "$base/api/settings/api-key" | jq -r '.apiKey // empty')
curl -sS -m 5 -X POST -H @"$work/auth.hdr" "$base/api/auth/logout" >/dev/null 2>&1 || true
unset token
[[ "$key" =~ ^freellmapi-[0-9a-f]{16,}$ ]] || fail "統一キーを受け取れませんでした"
echo "::add-mask::$key"
printf 'Authorization: Bearer %s\n' "$key" > "$work/key.hdr"

# 署名つきのモデル一覧が届き、使えるモデルがそろうまで待つ（auto が一覧に出たら準備完了）
ready=0
while [ "$(date +%s)" -lt "$deadline" ]; do
  models=$(curl -sS -m 10 -H @"$work/key.hdr" "$base/v1/models?execution_status=ready" 2>/dev/null)
  if echo "$models" | jq -e '.data | map(.id) | index("auto")' >/dev/null 2>&1; then
    ready=$(echo "$models" | jq '[.data[] | select(.id != "auto" and .id != "fusion" and (.id | startswith("auto:") | not))] | length')
    break
  fi
  sleep 3
done
[ "$ready" -gt 0 ] 2>/dev/null || fail "使えるモデルがありません（キーが無効か、無料枠が尽きている可能性）"

rm -f "$work/config.json" "$work/auth.hdr" "$work/key.hdr"
cleanup_files
echo "FreeLLMAPI: 準備完了（使えるモデル ${ready} 個、127.0.0.1:${port}）"
emit "FREELLM_API_KEY=$key"
emit "FREELLM_BASE_URL=${base}/v1"
emit "FREELLM_READY=1"

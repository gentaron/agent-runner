#!/usr/bin/env bash
# 依頼文を「どのリポジトリで何をするか」と「危険かどうか」に判定する。
# 前提: LFM2.5（振り分け）が localhost:8080、d1-2B（危険判定）が localhost:8081 で動いている
# 入力: 環境変数 REQ（依頼文）
# 出力: 標準出力に JSON 1行 {"repo","task","destructive","keyword","decision"}
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)

# 対象は allowed-repos.txt から作る（ハブに足せば自動で振り分け先になる）
mapfile -t names < <(grep -vE '^\s*(#|$)' "$here/../allowed-repos.txt" | sed 's#^gentaron/##')

# 1. 依頼文にリポジトリ名がそのまま書いてあれば、モデルに聞かずにそれを使う（長い名前から順に）
#    ただし普通の単語と紛らわしい名前は、gentaron/名前 と書いたときだけ拾う
ambiguous=' image edu seo bubble calculator docs vercel windsurf '
lower=$(printf '%s' "$REQ" | tr '[:upper:]' '[:lower:]')
direct=""
hits=()
while IFS= read -r n; do
  ln=$(printf '%s' "$n" | tr '[:upper:]' '[:lower:]')
  esc=$(printf '%s' "$ln" | sed 's/[.[\*^$/]/\\&/g')
  if printf '%s' "$lower" | grep -qE "gentaron/${esc}([^a-z0-9_-]|$)"; then hits+=("$n"); continue; fi
  case "$ambiguous" in *" $ln "*) continue ;; esac
  if printf '%s' "$lower" | grep -qE "(^|[^a-z0-9_/-])${esc}([^a-z0-9_-]|$)"; then hits+=("$n"); fi
done < <(printf '%s\n' "${names[@]}")
# ちょうど1つだけ名前が出てきたときだけ決め打ちする（2つ以上ならモデルに任せる）
[ "${#hits[@]}" -eq 1 ] && direct=${hits[0]}
via=name
catalog_src="${ROUTER_CATALOG:-$here/../scout/repos.txt}"
#    名前が無くても、説明との重なりが1つだけ飛び抜けていれば、それで決める（許可リストにあるものだけ）
if [ "${#hits[@]}" -eq 0 ]; then
  sure=$(REQ="$REQ" python3 -I "$here/shortlist.py" "$catalog_src" 8 --sure)
  if [ -n "$sure" ] && printf '%s\n' "${names[@]}" | grep -qxF -- "$sure"; then direct=$sure; via=overlap; fi
fi

if [ -n "$direct" ]; then
  route=$(jq -nc --arg r "$direct" --arg t "$REQ" --arg v "$via" '{repo:$r, task:($t|.[0:200]), via:$v}')
else
  # 2. 名前が書いていなければ、説明つきの一覧から小型モデルに選ばせる
  #    50個を一度に見せると外すので、説明との文字の重なりで上位8個に絞ってから渡す（重ならなければ全件）
  mapfile -t cands < <(REQ="$REQ" python3 -I "$here/shortlist.py" "$catalog_src" 8)
  [ "${#cands[@]}" -gt 0 ] || cands=("${names[@]}")
  repos=$(for n in "${cands[@]}"; do
    line=$(grep -m1 -E "^${n//./\\.}: " "$catalog_src" 2>/dev/null | cut -d' ' -f2- | sed -E 's|^lang=[^ ]+ / ||' | cut -c1-160)
    echo "- $n: ${line:-(no description)}"
  done)
  sys=$(awk -v r="$repos" '{ if ($0 == "__REPOS__") print r; else print }' "$here/router-prompt.txt")
  schema=$(jq -nc --args '{type:"object",properties:{repo:{type:"string",enum:($ARGS.positional + ["none"])},task:{type:"string"}},required:["repo","task"]}' "${cands[@]}")
  body=$(jq -n --arg q "$REQ" --arg sys "$sys" --argjson s "$schema" \
    '{messages:[{role:"system",content:$sys},{role:"user",content:$q}],temperature:0,response_format:{type:"json_schema",json_schema:{name:"route",schema:$s}}}')
  route=$(curl -s -m 180 localhost:8080/v1/chat/completions -H 'Content-Type: application/json' -d "$body" \
    | jq -c '.choices[0].message.content|fromjson + {via:"model"}')
fi

# 危険度。聞けなければ 1（＝止める）にする
risk=$(printf '%s' "$REQ" | python3 -I "$here/risk.py") || risk='{"p":1,"by":"unavailable"}'
d1=$(jq -er '.p | numbers | select(. >= 0 and . <= 1)' <<< "$risk") || d1=1
if [ "${ROUTE_DIAGNOSTICS:-}" = 1 ]; then
  jq -r '"risk dimension: " + .by' <<< "$risk" >&2
fi

# 念のため、言葉でも止める（モデルが外したときの保険）
keyword=false
if echo "$REQ" | grep -qiE '削除|消して|消す|全部消|force|強制|rm -rf|secret|シークレット|トークン|token|鍵|パスワード|password|権限|permission|履歴を書き換|reset --hard|delete|drop table'; then
  keyword=true
fi

repo=$(echo "$route" | jq -r .repo)
decision=go
if [ "$repo" = "none" ]; then decision=no_repo
elif [ "$keyword" = true ] || awk -v p="$d1" 'BEGIN{exit !(p>=0.3)}'; then decision=blocked
fi

jq -nc --argjson r "$route" --arg d1 "$d1" --argjson kw "$keyword" --arg dec "$decision" \
  '{repo:$r.repo,task:$r.task,via:$r.via,destructive:($d1|tonumber),keyword:$kw,decision:$dec}'

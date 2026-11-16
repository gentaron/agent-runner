#!/usr/bin/env bash
# 依頼文を「どのリポジトリで何をするか」と「危険かどうか」に判定する。
# 前提: LFM2.5（振り分け）が localhost:8080、d1-2B（危険判定）が localhost:8081 で動いている
# 入力: 環境変数 REQ（依頼文）
# 出力: 標準出力に JSON 1行 {"repo","task","destructive","keyword","decision"}
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)

schema=$(jq -n '{type:"object",properties:{repo:{type:"string",enum:["agent-runner","VAIZ","infocollect","IDEAZ","Gentarog","genesisvault","Mathematical-Physics-Lab-","QAIZ","none"]},task:{type:"string"}},required:["repo","task"]}')
body=$(jq -n --arg q "$REQ" --rawfile sys "$here/router-prompt.txt" --argjson s "$schema" \
  '{messages:[{role:"system",content:$sys},{role:"user",content:$q}],temperature:0,response_format:{type:"json_schema",json_schema:{name:"route",schema:$s}}}')
route=$(curl -s -m 120 localhost:8080/v1/chat/completions -H 'Content-Type: application/json' -d "$body" \
  | jq -c '.choices[0].message.content|fromjson')

d1=$(curl -s -m 120 localhost:8081/v1/systemone -H 'Content-Type: application/json' \
  -d "$(jq -n --arg s "$REQ" '{state:$s,questions:{destructive:{type:"noul",instructions:"Does this request delete data or branches, force push, rewrite history, or reveal, change or remove secrets, keys, tokens or permissions?"}}}')" \
  | jq -r '.answers.destructive.noul')

# 念のため、言葉でも止める（モデルが外したときの保険）
keyword=false
if echo "$REQ" | grep -qiE '削除|消して|消す|全部消|force|強制|rm -rf|secret|シークレット|トークン|token|鍵|パスワード|password|権限|permission|履歴を書き換|reset --hard|delete|drop table'; then
  keyword=true
fi

repo=$(echo "$route" | jq -r .repo)
decision=go
if [ "$repo" = "none" ]; then decision=no_repo
elif [ "$keyword" = true ] || awk -v p="$d1" 'BEGIN{exit !(p>=0.5)}'; then decision=blocked
fi

jq -nc --argjson r "$route" --arg d1 "$d1" --argjson kw "$keyword" --arg dec "$decision" \
  '{repo:$r.repo,task:$r.task,destructive:($d1|tonumber),keyword:$kw,decision:$dec}'

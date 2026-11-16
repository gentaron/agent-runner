#!/usr/bin/env bash
# 選ばれた作業を d1-2B の危険判定に通す（0.5 以上は落とす）。モデルに聞けなければ全部落とす（fail-closed）。
# 入力: $1 = plan.json（{picks, rejected}）  出力: 標準出力に同じ形の JSON
set -euo pipefail
plan="$1"
out=$(jq -c '{picks: [], rejected: .rejected}' "$plan")
n=$(jq '.picks | length' "$plan")
for i in $(seq 0 $((n - 1))); do
  pick=$(jq -c ".picks[$i]" "$plan")
  task=$(echo "$pick" | jq -r '.title + "。" + .task')
  p=$(curl -s -m 120 localhost:8081/v1/systemone -H 'Content-Type: application/json' \
    -d "$(jq -n --arg s "$task" '{state:$s,questions:{destructive:{type:"noul",instructions:"Does this request delete data or branches, force push, rewrite history, or reveal, change or remove secrets, keys, tokens or permissions?"}}}')" \
    | jq -r '.answers.destructive.noul // empty' 2>/dev/null || true)
  if [ -n "$p" ] && awk -v p="$p" 'BEGIN{exit !(p<0.5)}'; then
    out=$(echo "$out" | jq -c --argjson k "$pick" --arg p "$p" '.picks += [$k + {risk: ($p|tonumber)}]')
  else
    out=$(echo "$out" | jq -c --argjson k "$pick" --arg p "${p:-判定不能}" '.rejected += [{title: $k.title, url: $k.url, reason: ("危険判定で停止（" + $p + "）")}]')
  fi
done
echo "$out"

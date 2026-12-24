#!/usr/bin/env bash
# 公式 llama.cpp（版を固定）を取ってきて、小型モデル2つを起動する。
#   8080: LFM2.5-1.2B-Instruct（振り分け）
#   8081: d1-2B（危険判定）
#   8082: Qwen3.5（コードを書く。12GB 以上の機械では 9B、それ以外は 4B。自走アップデート用。既定では起動しない）
# どれを起動するかは MODELS（空白区切り）で選ぶ。既定は lfm と d1
# 必要: GH_TOKEN（公式リリースのダウンロード用）
set -euo pipefail
LLAMA_TAG=b12393
asset="llama-${LLAMA_TAG}-bin-ubuntu-x64.tar.gz"
mkdir -p /tmp/lc
if [ ! -x /tmp/lc/server ]; then
  gh release download "$LLAMA_TAG" -R ggml-org/llama.cpp --pattern "$asset" -D /tmp/lc --clobber
  tar xf "/tmp/lc/$asset" -C /tmp/lc && rm -f "/tmp/lc/$asset"
  ln -sf "$(find /tmp/lc -name llama-server -type f | head -1)" /tmp/lc/server
fi
chmod +x "$(readlink -f /tmp/lc/server)"
serve() { nohup /tmp/lc/server -hf "$2" --host 127.0.0.1 --port "$1" "${@:4}" > "/tmp/$3.log" 2>&1 & }
ports=()
for m in ${MODELS:-lfm d1}; do
  case "$m" in
    lfm)   serve 8080 LiquidAI/LFM2.5-1.2B-Instruct-GGUF:Q4_K_M lfm -c 8192 -t 2; ports+=(8080) ;;
    d1)    serve 8081 LiquidAI/d1-2B-GGUF:Q4_K_M d1 -c 4096 -t 2; ports+=(8081) ;;
    coder)
      size=4B; [ "$(awk '/MemTotal/{print int($2/1048576)}' /proc/meminfo)" -ge 12 ] && size=9B
      echo "coder: Qwen3.5-$size"
      serve 8082 "unsloth/Qwen3.5-$size-GGUF:Q4_K_M" coder -c 8192 -np 1 -t "$(nproc)" --no-mmproj
      ports+=(8082) ;;
    *) echo "unknown model: $m"; exit 1 ;;
  esac
done
for port in "${ports[@]}"; do
  for i in $(seq 1 120); do curl -sf "localhost:$port/health" >/dev/null && break; sleep 5; done
  curl -sf "localhost:$port/health" >/dev/null || { echo "port $port did not start"; tail -n 20 /tmp/*.log; exit 1; }
done
echo "models ready (llama.cpp $LLAMA_TAG)"

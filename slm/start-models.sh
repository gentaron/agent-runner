#!/usr/bin/env bash
# 公式 llama.cpp（版を固定）を取ってきて、小型モデル2つを起動する。
#   8080: LFM2.5-1.2B-Instruct（振り分け）
#   8081: d1-2B（危険判定）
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
nohup /tmp/lc/server -hf LiquidAI/LFM2.5-1.2B-Instruct-GGUF:Q4_K_M --host 127.0.0.1 --port 8080 -c 4096 -t 2 > /tmp/lfm.log 2>&1 &
nohup /tmp/lc/server -hf LiquidAI/d1-2B-GGUF:Q4_K_M --host 127.0.0.1 --port 8081 -c 4096 -t 2 > /tmp/d1.log 2>&1 &
for port in 8080 8081; do
  for i in $(seq 1 120); do curl -sf "localhost:$port/health" >/dev/null && break; sleep 5; done
  curl -sf "localhost:$port/health" >/dev/null || { echo "port $port did not start"; tail -20 /tmp/lfm.log /tmp/d1.log; exit 1; }
done
echo "models ready (llama.cpp $LLAMA_TAG)"

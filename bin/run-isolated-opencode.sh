#!/usr/bin/env bash
# Trusted host wrapper. The model and its shell never receive the real credential.
set -euo pipefail
: "$OPENCODE_API_KEY" "$TARGET_DIR" "$RESULT_DIR" "$MODEL" "$MODELS_FILE"
: "$GITHUB_WORKSPACE" "$RUNNER_TEMP"
MAX_ATTEMPTS=3
ATTEMPT_SECS=480
if [ "${ISOLATED_SMOKE_MODE:-}" = "1" ]; then
  MAX_ATTEMPTS=1
  ATTEMPT_SECS=90
fi

image="node:22-bookworm"
echo "Preparing sandbox container image (cached if available)"
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image" >/dev/null
echo "Sandbox image prepared"
mkdir -p "$RESULT_DIR" "$RUNNER_TEMP/zen-isolation/gateway" "$RUNNER_TEMP/zen-isolation/home"
chmod 700 "$RUNNER_TEMP/zen-isolation/home"
chmod 755 "$RUNNER_TEMP/zen-isolation" "$RUNNER_TEMP/zen-isolation/gateway"
server_socket="$RUNNER_TEMP/zen-isolation/gateway/zen.sock"
rm -f "$server_socket"

# The API key is provided solely to the trusted server on the runner.
# It is not written to disk or passed through Docker arguments or mounts.
python3 "$GITHUB_WORKSPACE/hub/bin/secure_model_gateway.py" --socket "$server_socket" \
  > "$RUNNER_TEMP/zen-isolation/gateway.log" 2>&1 &
gateway_pid=$!
cleanup() {
  kill "$gateway_pid" 2>/dev/null || true
  wait "$gateway_pid" 2>/dev/null || true
  if [ -f "$RUNNER_TEMP/zen-isolation/gateway.log" ]; then
    echo "Trusted gateway request count: $(grep -c '^model gateway request' "$RUNNER_TEMP/zen-isolation/gateway.log" || true)"
    grep '^gateway upstream status ' "$RUNNER_TEMP/zen-isolation/gateway.log" | sort | uniq -c || true
  fi
  rm -f "$server_socket"
}
trap cleanup EXIT
for i in $(seq 1 80); do
  [ -S "$server_socket" ] && break
  kill -0 "$gateway_pid" 2>/dev/null || { echo "Trusted model gateway exited" >&2; exit 1; }
  sleep 0.1
done
[ -S "$server_socket" ] || { echo "Trusted model gateway failed to start" >&2; exit 1; }

# No host HOME, no Github token, no Docker socket, no real OpenCode key.
# Keep npm/pip connectivity so package installation and tests still work.
# The model endpoint itself is an unprivileged localhost HTTP bridge.
docker run --rm --init \
  --name "agent-sandbox-$GITHUB_RUN_ID" \
  --user "$(id -u):$(id -g)" \
  --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=512 \
  --read-only --tmpfs /tmp:rw,nosuid,size=1g \
  --mount "type=bind,src=$TARGET_DIR,dst=/work/target" \
  --mount "type=bind,src=$GITHUB_WORKSPACE/hub,dst=/work/hub,readonly" \
  --mount "type=bind,src=$RESULT_DIR,dst=/work/result" \
  --mount "type=bind,src=$RUNNER_TEMP/zen-isolation/gateway,dst=/work/gateway,readonly" \
  --mount "type=bind,src=$RUNNER_TEMP/zen-isolation/home,dst=/work/home" \
  --mount "type=bind,src=$HOME/.opencode-bin,dst=/opt/opencode-bin,readonly" \
  --workdir /work/target \
  --env HOME=/work/home \
  --env PATH=/opt/opencode-bin/node_modules/.bin:/usr/local/bin:/usr/bin:/bin \
  --env OPENCODE_API_KEY=unprivileged-placeholder-not-real \
  --env OPENCODE_CONFIG=/work/hub/opencode-isolated.json \
  --env OPENCODE_DISABLE_PROJECT_CONFIG=1 \
  --env OPENCODE_DISABLE_EXTERNAL_SKILLS=1 \
  --env OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1 \
  --env OPENCODE_DISABLE_DEFAULT_PLUGINS=1 \
  --env OPENCODE_DISABLE_AUTOUPDATE=1 \
  --env OPENCODE_DISABLE_LSP_DOWNLOAD=1 \
  --env MODEL="$MODEL" \
  --env PROMPT="$PROMPT" \
  --env MODELS_FILE=/work/hub/models.txt \
  --env RESULT_DIR=/work/result \
  --env TARGET_DIR=/work/target \
  --env MAX_ATTEMPTS="$MAX_ATTEMPTS" \
  --env ATTEMPT_SECS="$ATTEMPT_SECS" \
  "$image" bash -c '
    set -euo pipefail
    if [ -e /var/run/docker.sock ] || [ -e /run/docker.sock ]; then
      echo "Unexpected Docker socket in model sandbox" >&2; exit 1
    fi
    [ "$OPENCODE_API_KEY" = unprivileged-placeholder-not-real ] || exit 1
    python3 /work/hub/bin/unix_http_bridge.py --socket=/work/gateway/zen.sock --port=8765 &
    bridge=$!
    trap "kill $bridge 2>/dev/null || true" EXIT
    for i in $(seq 1 30); do
      if (echo > /dev/tcp/127.0.0.1/8765) 2>/dev/null; then break; fi
      sleep 0.1
    done
    opencode --version
    bash /work/hub/bin/run-opencode.sh
  '

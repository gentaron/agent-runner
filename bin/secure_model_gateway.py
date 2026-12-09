#!/usr/bin/env python3
"""Credential-bearing OpenCode Zen gateway on the trusted GitHub runner.

The untrusted coding agent runs in Docker without the credential, host HOME,
host PID namespace, or Docker socket. It gets a narrow Unix socket RPC surface
for model calls to one fixed TLS upstream; never a raw HTTP CONNECT proxy.
"""
import argparse
import http.client
import http.server
import os
from pathlib import Path
import socketserver
import sys
import urllib.parse

UPSTREAM = "opencode.ai"
ALLOWED = frozenset({
    "/zen/v1/chat/completions", "/zen/v1/responses", "/zen/v1/messages",
    "/zen/v1/messages/count_tokens", "/zen/v1/models",
})
MAX_BODY = 64 * 1024 * 1024
FORWARD_HEADERS = frozenset({
    "accept", "accept-encoding", "content-type", "user-agent",
    "anthropic-version", "anthropic-beta", "openai-beta",
    "x-stainless-lang", "x-stainless-package-version", "x-stainless-runtime",
    "x-stainless-runtime-version", "x-stainless-arch", "x-stainless-os",
    "x-stainless-retry-count", "x-client-request-id",
    # OpenCode 1.19.5 sends these to the opencode (Zen) provider. They carry
    # project/session identifiers, not credentials. Production (no gateway)
    # sends them; dropping them was the only header-level difference between
    # production and the isolated lab, and Zen may use them for free-tier
    # session affinity / rate limiting (suspected cause of the lab's 429s).
    "x-opencode-project", "x-opencode-session", "x-opencode-request",
    "x-opencode-client", "x-opencode-session-id", "x-opencode-parent-session-id",
    "x-session-affinity", "x-session-id", "x-parent-session-id",
})
REPLY_HEADERS = frozenset({
    "content-type", "content-encoding", "cache-control", "x-request-id",
    "openai-processing-ms", "anthropic-request-id", "retry-after",
})


class GatewayHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        # No request bodies, headers, prompts or secret values are logged.
        print("model gateway request", flush=True)

    def fail(self, code, message):
        data = message.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        parsed = urllib.parse.urlsplit(self.path)
        if (parsed.scheme or parsed.netloc or parsed.fragment
                or parsed.path not in ALLOWED or len(parsed.query) > 1024
                or (self.command == "GET" and parsed.path != "/zen/v1/models")):
            self.fail(403, "endpoint not allowed")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.fail(400, "bad content length")
            return
        if size < 0 or size > MAX_BODY or "Transfer-Encoding" in self.headers:
            self.fail(413, "request too large or unsupported streaming upload")
            return
        data = self.rfile.read(size) if size else None
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() in FORWARD_HEADERS}
        # Never trust sandbox-supplied Authorization, x-api-key, Cookie, Host.
        headers["Authorization"] = "Bearer " + self.server.api_key
        try:
            upstream = http.client.HTTPSConnection(UPSTREAM, timeout=600)
            upstream.request(self.command, self.path, body=data, headers=headers)
            response = upstream.getresponse()
            print("gateway upstream status %d at %s" % (response.status, parsed.path), flush=True)
            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() in REPLY_HEADERS:
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = response.read1(65536)  # stream SSE without buffering
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
            self.close_connection = True
            upstream.close()
        except (OSError, http.client.HTTPException) as exc:
            print("gateway transport: " + type(exc).__name__, file=sys.stderr)
            try:
                self.fail(502, "upstream unavailable")
            except (BrokenPipeError, ConnectionError):
                pass


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--socket", required=True)
    args = p.parse_args()
    key = os.environ.pop("OPENCODE_API_KEY", "")
    if not key:
        raise SystemExit("host gateway credential missing")
    location = Path(args.socket)
    location.parent.mkdir(parents=True, exist_ok=True)
    if location.exists():
        raise SystemExit("gateway socket already exists")
    old_umask = os.umask(0o077)
    try:
        with UnixServer(str(location), GatewayHandler) as server:
            server.api_key = key
            os.chmod(location, 0o666)
            print("gateway ready", flush=True)
            server.serve_forever(poll_interval=0.2)
    finally:
        os.umask(old_umask)
        location.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

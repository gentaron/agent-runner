#!/usr/bin/env python3
"""Credentialless loopback HTTP-to-Unix-socket bridge inside the agent sandbox."""
import argparse
import http.client
import http.server
import socket
import urllib.parse


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=620)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path)


class BridgeHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        # Reject unapproved destinations even before the host credential gateway.
        parsed = urllib.parse.urlsplit(self.path)
        if (parsed.scheme or parsed.netloc or parsed.fragment
                or parsed.path not in {
                    "/zen/v1/chat/completions", "/zen/v1/responses",
                    "/zen/v1/messages", "/zen/v1/messages/count_tokens", "/zen/v1/models",
                } or (self.command == "GET" and parsed.path != "/zen/v1/models")):
            self.send_error(403, "endpoint not allowed")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400)
            return
        if not 0 <= size <= 64 * 1024 * 1024:
            self.send_error(413)
            return
        con = UnixConnection(self.server.socket_path)
        try:
            con.request(
                self.command, self.path,
                body=self.rfile.read(size) if size else None,
                headers={k: v for k, v in self.headers.items()
                         if k.lower() not in ("connection", "host", "transfer-encoding")},
            )
            res = con.getresponse()
            self.send_response(res.status)
            for name, value in res.getheaders():
                if name.lower() not in ("transfer-encoding", "connection", "content-length"):
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = res.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
            self.close_connection = True
        except (OSError, http.client.HTTPException):
            try:
                self.send_error(502, "model gateway unavailable")
            except OSError:
                pass
        finally:
            con.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--socket", default="/work/gateway/zen.sock")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), BridgeHandler) as server:
        server.socket_path = args.socket
        server.serve_forever(poll_interval=0.2)


if __name__ == "__main__":
    main()

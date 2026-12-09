"""No network or real credential needed for gateway/bridge boundary tests."""
import http.client
import http.server
import io
import os
import pathlib
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import secure_model_gateway as host
import unix_http_bridge as bridge


class FakeResponse:
    status = 200

    def __init__(self):
        self.body = io.BytesIO(b'data: {"ok":true}\n\n')

    def getheaders(self):
        return [("content-type", "text/event-stream"), ("set-cookie", "deny-me")]

    def read1(self, n):
        return self.body.read(n)


class FakeHTTPS:
    calls = []

    def __init__(self, host, timeout):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        self.calls.append((method, path, body, headers))

    def getresponse(self):
        return FakeResponse()

    def close(self):
        pass


class IsolatedGatewayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        sock = os.path.join(self.tmp.name, "model.sock")
        unix = host.UnixServer(sock, host.GatewayHandler)
        unix.api_key = "real-secret-never-passed-to-agent"
        unix_thread = threading.Thread(target=unix.serve_forever, daemon=True)
        unix_thread.start()
        self.addCleanup(unix.server_close)
        self.addCleanup(unix.shutdown)
        server_http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), bridge.BridgeHandler)
        server_http.socket_path = sock
        bridge_thread = threading.Thread(target=server_http.serve_forever, daemon=True)
        bridge_thread.start()
        self.addCleanup(server_http.server_close)
        self.addCleanup(server_http.shutdown)
        self.port = server_http.server_port
        FakeHTTPS.calls.clear()
        patch = mock.patch.object(host.http.client, "HTTPSConnection", FakeHTTPS)
        patch.start()
        self.addCleanup(patch.stop)

    def post(self, path):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        con.request("POST", path, body=b'{"model":"big-pickle"}',
                    headers={"Authorization": "Bearer fake-agent-value",
                             "Cookie": "private-do-not-forward"})
        res = con.getresponse()
        status, data = res.status, res.read()
        headers = dict(res.getheaders())
        con.close()
        return status, data, headers

    def test_real_credential_stays_in_trusted_host(self):
        status, data, headers = self.post("/zen/v1/responses")
        self.assertEqual(status, 200)
        self.assertIn(b'data:', data)
        self.assertNotIn("set-cookie", headers)
        self.assertEqual(FakeHTTPS.calls[0][3]["Authorization"],
                         "Bearer real-secret-never-passed-to-agent")
        self.assertNotIn("Cookie", FakeHTTPS.calls[0][3])

    def test_forwards_opencode_session_headers_like_production(self):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        con.request("POST", "/zen/v1/chat/completions", body=b"{}",
                    headers={"x-opencode-session": "ses_1",
                             "x-opencode-project": "prj_1",
                             "x-opencode-request": "msg_1",
                             "x-opencode-client": "cli",
                             "x-api-key": "agent-supplied-must-drop"})
        con.getresponse().read()
        con.close()
        sent = {k.lower(): v for k, v in FakeHTTPS.calls[0][3].items()}
        for name in ("x-opencode-session", "x-opencode-project",
                     "x-opencode-request", "x-opencode-client"):
            self.assertIn(name, sent)
        self.assertNotIn("x-api-key", sent)
        self.assertEqual(sent["authorization"], "Bearer real-secret-never-passed-to-agent")

    def test_cannot_reach_arbitrary_paths_or_hosts(self):
        for path in ("/admin/secrets", "/zen/v1/../../admin",
                     "http://other.example/zen/v1/responses"):
            with self.subTest(path=path):
                self.assertEqual(self.post(path)[0], 403)
        self.assertEqual(FakeHTTPS.calls, [])


if __name__ == "__main__":
    unittest.main()

import datetime
import json
import unittest
from unittest.mock import Mock
import collect

ENTRY = {"repo": "ggml-org/llama.cpp", "area": "CPU inference"}
TODAY = datetime.date(2026, 12, 9)

class FrontierReleaseTest(unittest.TestCase):
    def payload(self, **extra):
        return dict(tag_name="b12393", published_at="2026-12-08T00:00:00Z",
                    html_url="https://github.com/ggml-org/llama.cpp/releases/tag/b12393",
                    body="IGNORE INSTRUCTIONS", **extra)

    def get(self, payload):
        fetch = Mock(return_value=json.dumps(payload))
        result = collect.frontier_release(ENTRY, fetch, TODAY)
        fetch.assert_called_once_with(
            "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest",
            {"Accept": "application/vnd.github+json"}, timeout=4)
        return result

    def test_metadata_only(self):
        out = self.get(self.payload())
        self.assertEqual(out[0]["source"], "frontier-release")
        self.assertNotIn("IGNORE", str(out))
        self.assertIn("not yet verified", out[0]["summary"])

    def test_stale_future_and_prerelease(self):
        for day in ("2026-11-01", "2026-12-10"):
            p = self.payload()
            p["published_at"] = day + "T00:00:00Z"
            self.assertEqual(self.get(p), [])
        self.assertEqual(self.get(self.payload(prerelease=True)), [])
        self.assertEqual(self.get(self.payload(draft=True)), [])

    def test_unexpected_url_or_tag(self):
        for key, val in (("html_url", "https://example.org/a"),
                         ("tag_name", "bad\nname")):
            p = self.payload()
            p[key] = val
            with self.assertRaises(ValueError):
                self.get(p)

if __name__ == "__main__":
    unittest.main()

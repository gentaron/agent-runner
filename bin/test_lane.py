import unittest
import urllib.error

import lane


def http(code):
    def get(_):
        raise urllib.error.HTTPError("u", code, "m", None, None)
    return get


class LaneTest(unittest.TestCase):
    def test_only_a_proven_public_repo_is_public(self):
        cases = (
            (lambda _: {"full_name": "gentaron/VAIZ", "private": False}, "public"),
            (lambda _: {"full_name": "gentaron/VAIZ", "private": True}, "private"),
            (lambda _: {"full_name": "gentaron/VAIZ"}, "private"),
            (lambda _: {"full_name": "someone/VAIZ", "private": False}, "unknown"),
            (lambda _: [], "unknown"),
            (http(404), "private"),
            (http(403), "unknown"),
            (http(500), "unknown"),
        )
        for get, expected in cases:
            with self.subTest(expected):
                self.assertEqual(lane.lane("gentaron/VAIZ", get)["lane"], expected)

    def test_renamed_repo_resolves_to_its_new_name(self):
        r = lane.lane("gentaron/presentationgen", lambda _: {"full_name": "gentaron/presentation-editor", "private": False})
        self.assertEqual(r["repo"], "gentaron/presentation-editor")

    def test_pending_counts_agent_prs_only(self):
        pulls = [{"head": {"ref": r}} for r in ("agent/run-1", "agent/run-2", "dependabot/x", "fix/y")]
        self.assertEqual(lane.pending("a/b", lambda _: pulls), 2)
        self.assertIsNone(lane.pending("a/b", http(500)))


if __name__ == "__main__":
    unittest.main()

import re
import unittest
from pathlib import Path

import unlisted

ROOT = Path(__file__).resolve().parent.parent


def repo(name, **over):
    return {"full_name": "gentaron/" + name, "private": False, "fork": False, "archived": False, **over}


class UnlistedTest(unittest.TestCase):
    def test_only_own_public_live_repositories_are_reported(self):
        page = [repo("new"), repo("Listed"), repo("secret", private=True), repo("copy", fork=True),
                repo("old", archived=True), {"full_name": "gentaron/unknown"}, repo("bad name\n- x")]
        self.assertEqual(unlisted.unlisted(["gentaron/listed"], lambda _: page), ["gentaron/new"])

    def test_reads_every_page(self):
        pages = {"1": [repo("r%d" % i) for i in range(100)], "2": [repo("last")]}
        got = unlisted.unlisted([], lambda path: pages[path.rsplit("=", 1)[1]])
        self.assertEqual(len(got), 101)


class WiringTest(unittest.TestCase):
    def test_allowlist_has_no_duplicates_or_odd_names(self):
        names = (ROOT / "allowed-repos.txt").read_text().split()
        self.assertEqual(len(names), len({n.lower() for n in names}))
        self.assertTrue(all(re.fullmatch(r"gentaron/[A-Za-z0-9._-]+", n) for n in names))

    def test_test_caches_are_ignored_before_changes_are_collected(self):
        # 2026-12-29 と 30 の夜、テストの __pycache__ が「中身の読めないファイル」として PR を止めた
        text = (ROOT / ".github/workflows/run-opencode.yml").read_text()
        ignore, add = text.find(".git/info/exclude"), text.find("git add -A")
        self.assertTrue(0 < ignore < add)
        self.assertIn("__pycache__/", text[ignore - 200:add])


if __name__ == "__main__":
    unittest.main()

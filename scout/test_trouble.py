import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

import catalog
import integrate
import plan
import trouble

ME = 68892208


def issue(n, uid=ME, **kw):
    return {"number": n, "title": "t%d" % n, "body": "b", "user": {"id": uid}, "html_url": "u%d" % n, **kw}


class TroubleTest(unittest.TestCase):
    def test_only_the_owners_issues_are_taken_oldest_first(self):
        issues = [issue(9), issue(3), issue(1, uid=1), issue(2, pull_request={})]
        r = trouble.select(issues, ME, lambda t: {"decision": "go", "repo": t.split()[0]}, 3)
        self.assertEqual([p["issue"] for p in r["picks"]], [3, 9])

    def test_blocked_and_failed_are_held_with_a_reason(self):
        for d in ("blocked", "no_repo", "error"):
            r = trouble.select([issue(1)], ME, lambda t, d=d: {"decision": d}, 3)
            self.assertEqual((r["picks"], r["held"][0]["issue"]), ([], 1))
            self.assertTrue(r["held"][0]["reason"])

    def test_second_issue_for_a_repo_waits_and_limit_holds(self):
        r = trouble.select([issue(1), issue(2)], ME, lambda t: {"decision": "go", "repo": "VAIZ"}, 3)
        self.assertEqual((len(r["picks"]), r["held"]), (1, []))
        r = trouble.select([issue(n) for n in range(1, 6)], ME, lambda t: {"decision": "go", "repo": t.split()[0]}, 2)
        self.assertEqual(len(r["picks"]), 2)


class RestTest(unittest.TestCase):
    def reason(self, lane="public", pending=0, **kw):
        return catalog.skip_reason("a/b", 2, lambda _: {"lane": lane, "repo": "a/b", **kw}, lambda _: pending)

    def test_scout_skips_private_archived_and_backlogged(self):
        self.assertIsNone(self.reason(pending=1))
        self.assertIn("確認待ち", self.reason(pending=2))
        self.assertTrue(self.reason(pending=None))
        self.assertTrue(self.reason(lane="private"))
        self.assertTrue(self.reason(lane="unknown"))
        self.assertTrue(self.reason(archived=True))

    def test_validate_rejects_a_resting_repo(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "i").write_text(json.dumps({"items": [{"id": "c1", "source": "hn", "title": "t", "summary": "s", "url": "u"}]}))
            (d / "a").write_text(json.dumps({"picks": [{"item_id": "c1", "repo": "VAIZ", "title": "x", "task": "あ" * 30}]}))
            (d / "l").write_text("gentaron/VAIZ\n")
            for text, picks in (("VAIZ: x\n", 1), ("edu: x\n", 0)):
                (d / "c").write_text(text)
                out = mock.Mock(buf="")
                out.write = lambda s, out=out: setattr(out, "buf", out.buf + s)
                with mock.patch.dict(os.environ, SCOUT_CATALOG=str(d / "c")), mock.patch("sys.stdout", out):
                    plan.validate(str(d / "i"), str(d / "a"), str(d / "l"))
                self.assertEqual(len(json.loads(out.buf)["picks"]), picks)


class IntegrateTest(unittest.TestCase):
    def test_keeps_open_and_recently_merged_agent_prs(self):
        def pr(ref, state, merged=None):
            return {"head": {"ref": ref}, "state": state, "merged_at": merged, "title": "a ``` @x", "html_url": "u"}
        prs = [pr("agent/run-1", "open"), pr("agent/run-2", "closed", "2026-12-20T00:00:00Z"),
               pr("agent/run-3", "closed", "2026-01-01T00:00:00Z"), pr("agent/run-4", "closed"), pr("fix/x", "open")]
        got = integrate.recent(prs, "2026-12-01T00:00:00Z")
        self.assertEqual([p["state"] for p in got], ["確認待ち", "取り込み済み"])
        self.assertNotIn("```", got[0]["title"])
        self.assertNotIn("@", got[0]["title"])
        self.assertEqual(integrate.render([]), "")
        self.assertIn("gentaron/VAIZ", integrate.render([("gentaron/VAIZ", got)]))


if __name__ == "__main__":
    unittest.main()

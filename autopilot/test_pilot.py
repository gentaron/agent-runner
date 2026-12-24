import base64
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot  # noqa: E402

CFG = {"image": "python:3.12", "test": "python -m unittest", "new_test": "{dir}/test_auto_{slug}.py", "paths": ["src/*"]}
TASK = {"id": "goal-x", "kind": "goal", "title": "t", "text": "fix", "focus": {"src/a.py": []}}
GOOD = {"summary": "直した", "edits": [{"path": "src/a.py", "find": "return 1", "replace": "return 2"}],
        "test": "import unittest\n"}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo, self.out = Path(tmp.name, "repo"), Path(tmp.name, "out")
        (self.repo / "src").mkdir(parents=True)
        self.out.mkdir()
        (self.repo / "src/a.py").write_text("def f():\n    return 1\n")
        (self.repo / "src/test_a.py").write_text("x = 1\n")
        (self.repo / ".autopilot.json").write_text(json.dumps(CFG))
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"]):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)


class Boundary(Case):
    def attempt(self, **change):
        return pilot.apply_answer(self.repo, {**GOOD, **change}, TASK, CFG)

    def test_good_change_becomes_a_checked_patch(self):
        self.assertEqual(self.attempt(), "src/test_auto_goal_x.py")
        pilot.export(self.repo, self.out)
        paths, _, changed = pilot.check_patch(self.out, CFG, TASK)
        self.assertEqual((sorted(paths), changed), (["src/a.py", "src/test_auto_goal_x.py"], 3))

    def test_protected_places_are_refused(self):
        for path in ("src/test_a.py", ".github/workflows/x.yml", "src/../b.py", "/etc/passwd", "other.py",
                     ".autopilot.json", "src/conftest.py", "src/requirements.txt", "src/.env"):
            with self.subTest(path), self.assertRaisesRegex(pilot.Reject, "触ってはいけない"):
                self.attempt(edits=[{"path": path, "find": "", "replace": "x"}])

    def test_find_must_match_once(self):
        for find in ("nothing", "", "r"):
            with self.subTest(find), self.assertRaisesRegex(pilot.Reject, "find"):
                self.attempt(edits=[{"path": "src/a.py", "find": find, "replace": "x"}])

    def test_symlink_cannot_escape(self):
        (self.repo / "src/link").symlink_to("/tmp")
        with self.assertRaisesRegex(pilot.Reject, "外"):
            self.attempt(edits=[{"path": "src/link/a.py", "find": "", "replace": "x"}])

    def test_tampered_patch_is_caught_again(self):
        self.attempt()
        (self.repo / "src/test_a.py").write_text("x = 2\n")
        pilot.git(self.repo, "add", "-A")
        pilot.export(self.repo, self.out)
        with self.assertRaisesRegex(pilot.Reject, "触ってはいけない"):
            pilot.check_patch(self.out, CFG, TASK)

    def test_test_written_as_an_edit_is_accepted(self):
        path = "src/test_auto_goal_x.py"
        self.attempt(edits=GOOD["edits"] + [{"path": path, "find": "", "replace": "y = 1"}], test="")
        self.assertEqual((self.repo / path).read_text(), "y = 1\n")

    def test_broken_syntax_is_refused_before_running(self):
        with self.assertRaisesRegex(pilot.Reject, "文法"):
            self.attempt(edits=[{"path": "src/a.py", "find": "return 1", "replace": "return ("}])
        self.assertIn("return 1", (self.repo / "src/a.py").read_text())

    def test_no_change_and_no_test_are_refused(self):
        for change in ({"edits": []}, {"test": " "}):
            with self.subTest(change), self.assertRaises(pilot.Reject):
                self.attempt(**change)


class Proof(unittest.TestCase):
    def judge(self, before, with_test, after):
        rows = dict(before=before, with_test=with_test, after=after)
        return pilot.prove(lambda s: rows[s], *rows)

    def test_fail_then_pass_is_proof(self):
        self.assertEqual(self.judge((True, 5, ""), (False, 6, ""), (True, 6, ""))["tests_after"], 6)

    def test_healing_a_red_suite_is_proof(self):
        self.assertIn("もともと失敗", self.judge((False, 5, ""), None, (True, 6, ""))["proof"])

    def test_weak_evidence_is_refused(self):
        for rows in (((True, 5, ""), (True, 6, ""), (True, 6, "")),   # 変更前でも通るテスト
                     ((True, 5, ""), (False, 6, ""), (False, 6, "")),  # 直っていない
                     ((True, 5, ""), (False, 6, ""), (True, 5, "")),   # 件数が増えない
                     ((True, 5, ""), (False, 6, ""), (True, None, "")),
                     ((True, None, ""), (False, 6, ""), (True, 6, ""))):
            with self.subTest(rows), self.assertRaises(pilot.Reject):
                self.judge(*rows)

    def test_counts(self):
        self.assertEqual(pilot.count_tests("Ran 3 tests in 0s\nOK\nRan 1 test in 0s"), 4)
        self.assertEqual(pilot.count_tests("==== 33 passed, 1 skipped ===="), 33)
        self.assertEqual(pilot.count_tests("# tests 16\n# pass 16"), 16)
        self.assertIsNone(pilot.count_tests("nothing"))


class Heal(unittest.TestCase):
    def tasks(self, changed):
        def api(path, *_, **__):
            if "/compare/" in path:
                self.assertIn("/compare/abc...main", path)
                return {"files": [{"filename": f} for f in changed]}
            if path.endswith("/logs"):
                return 'Traceback\n  File "/w/src/a.py", line 2, in f\nValueError: x'
            if "/jobs" in path:
                return {"jobs": [{"id": 5, "conclusion": "failure"}]}
            return {"workflow_runs": [{"id": 1, "path": ".github/workflows/ci.yml", "event": "push",
                                       "conclusion": "failure", "head_sha": "abc"}]}
        with mock.patch.object(pilot, "api", api):
            return [t["focus"] for t in pilot.heal_tasks("o/r", "main", ["src/a.py"], CFG)]

    def test_failure_is_skipped_once_its_file_has_changed(self):
        self.assertEqual(self.tasks([]), [{"src/a.py": [2]}])
        self.assertEqual(self.tasks(["README.md"]), [{"src/a.py": [2]}])
        self.assertEqual(self.tasks(["src/a.py"]), [])


class Models(unittest.TestCase):
    REPLY = {"choices": [{"message": {"content": "```json\n" + json.dumps(GOOD) + "\n```"}}], "usage": {"cost": 0}}

    def test_falls_through_limits_and_broken_answers(self):
        calls = []

        def send(url, key, body):
            calls.append(body["model"])
            if len(calls) == 1:
                raise urllib.error.HTTPError(url, 429, "", {}, None)
            return {"choices": [{"message": {"content": "sorry"}}]} if len(calls) == 2 else self.REPLY
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "k", "OPENROUTER_API_KEY": "k"}), \
                contextlib.redirect_stdout(io.StringIO()):
            answer, label = pilot.ask("external", "p", 0, send)
        self.assertEqual((answer, label, len(calls)), (GOOD, "groq:openai/gpt-oss-20b", 3))

    def test_no_keys_means_no_external_call(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(pilot.ask("external", "p", 0, lambda *a: self.fail("called"))[0])

    def test_cut_off_answer_explains_itself_to_the_next_round(self):
        cut = {"choices": [{"finish_reason": "length", "message": {"content": '{"summary": "'}}]}
        with contextlib.redirect_stdout(io.StringIO()):
            answer, reason = pilot.ask("local", "p", 0, lambda *a: cut)
        self.assertIsNone(answer)
        self.assertIn("途中で切れた", reason)

    def test_paid_answer_stops_everything(self):
        paid = {**self.REPLY, "usage": {"cost": 0.01}}
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}, clear=True), self.assertRaises(SystemExit):
            pilot.ask("external", "p", 0, lambda *a: paid)

    def test_each_round_starts_with_another_model(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "k"}, clear=True):
            self.assertEqual(len({pilot.candidates("external", n)[0][1]["model"] for n in range(3)}), 3)


class Planning(Case):
    LOG = ("2026-12-22T23:03:48.98Z Traceback (most recent call last):\n"
           '2026-12-22T23:03:48.98Z   File "/home/runner/work/r/r/src/a.py", line 2, in f\n'
           "2026-12-22T23:03:49.00Z ValueError: x\n")

    def test_log_points_to_the_file_and_line(self):
        text = pilot.error_excerpt(self.LOG)
        self.assertNotIn("2026-12", text)
        self.assertEqual(pilot.mentioned(text, ["src/a.py", "a.py"]), {"src/a.py": [2], "a.py": [2]})

    def test_only_owner_issues_become_work(self):
        rows = [{"number": n, "title": "src/a.py を直す", "body": "", "user": {"login": u}}
                for n, u in ((1, "stranger"), (2, "gentaron"))]
        with mock.patch.object(pilot, "api", return_value=rows):
            got = list(pilot.issue_tasks("gentaron/r", ["src/a.py"], CFG))
        self.assertEqual([t["id"] for t in got], ["issue-2"])

    def test_tried_and_published_work_is_skipped(self):
        tasks = [{"id": i, "kind": "goal", "focus": {"a": []}} for i in "abc"]
        self.assertEqual(pilot.pick(tasks, {"a": {"n": 2}}, lambda i: i == "b")["id"], "c")

    def test_clean_inspection_ends_the_run_but_requested_work_asks_again(self):
        answer = {"summary": "問題なし", "edits": [], "test": ""}
        for kind, state in (("explore", "none"), ("heal", "rejected")):
            pilot.write_json(self.out / "task.json", {**TASK, "kind": kind})
            with mock.patch.object(pilot, "ask", return_value=(answer, "m")), mock.patch.object(pilot, "emit") as emit:
                pilot.propose(self.repo, self.out, "external")
            self.assertEqual(emit.call_args.kwargs["state"], state)

    def test_format_mistake_is_fixed_by_the_next_model_in_the_same_job(self):
        pilot.write_json(self.out / "task.json", TASK)
        bad = {**GOOD, "edits": [{"path": "src/a.py", "find": "return 9", "replace": "x"}]}
        prompts = []

        def ask(where, prompt, turn):
            prompts.append(prompt)
            return (bad, "m1") if turn == 0 else (GOOD, "m2")
        with mock.patch.object(pilot, "ask", ask), mock.patch.object(pilot, "emit") as emit:
            pilot.propose(self.repo, self.out, "external")
        self.assertEqual((emit.call_args.kwargs["state"], len(prompts)), ("ok", 2))
        self.assertIn("return 9", prompts[1])
        # コンテナで落ちた案は、テストを除いて次のモデルに見せる
        pilot.write_feedback(self.out, "落ちた理由", pilot.new_test_path(TASK, CFG))
        text = (self.out / "feedback.txt").read_text()
        self.assertIn("+    return 2", text)
        self.assertNotIn("import unittest", text)

    def test_repeating_a_rejected_change_is_not_run_again(self):
        pilot.write_json(self.out / "task.json", TASK)
        other = {**GOOD, "edits": [{"path": "src/a.py", "find": "return 1", "replace": "return 3"}]}
        self.attempt_and_fail()
        with mock.patch.object(pilot, "ask", side_effect=[(GOOD, "m1"), (other, "m2")]), \
                mock.patch.object(pilot, "emit") as emit:
            pilot.propose(self.repo, self.out, "external")
        self.assertEqual(emit.call_args.kwargs["state"], "ok")
        self.assertIn("return 3", (self.out / "changes.patch").read_text())

    def attempt_and_fail(self):
        pilot.apply_answer(self.repo, GOOD, TASK, CFG)
        pilot.export(self.repo, self.out)
        pilot.write_feedback(self.out, "落ちた", pilot.new_test_path(TASK, CFG))
        pilot.git(self.repo, "reset", "-q", "--hard")

    def test_explore_skips_until_the_file_changes(self):
        cfg = {**CFG, "explore": ["src/*"]}
        self.assertEqual(list(pilot.explore_tasks(self.repo, pilot.tracked(self.repo), cfg)), [])  # 小さすぎる
        (self.repo / "src/a.py").write_text("x = 1\n" * 100)
        one = [t["id"] for t in pilot.explore_tasks(self.repo, pilot.tracked(self.repo), cfg)]
        self.assertEqual(len(one), 1)
        self.assertTrue(one[0].startswith("explore-src-a-py-"))

    def test_hyphenated_script_comes_with_a_loading_recipe(self):
        hint = pilot.load_hint({"bin/write-agent-log.py": []})
        self.assertIn('"bin/write-agent-log.py")', hint)
        self.assertFalse(pilot.load_hint({"src/a.py": []}))

    def test_prompt_fits_the_free_limit(self):
        (self.repo / "src/a.py").write_text("".join("値%d = %d  # 長いファイル\n" % (i, i) for i in range(4000)))
        task = {**TASK, "focus": {"src/a.py": [3000]}}
        prompt = pilot.build_prompt(self.repo, task, CFG, "理由" * 2000)
        self.assertLess(pilot.tokens(prompt), pilot.PROMPT_TOKENS + 500)
        self.assertIn("値2999 = 2999", prompt)


class Publish(Case):
    """検証済みの成果を、GitHub の代役に向けて公開する。"""

    def publish(self, pr_error=None, **env):
        pilot.git(self.repo, "reset", "-q", "--hard")
        base = pilot.git(self.repo, "rev-parse", "HEAD").decode().strip()
        task = {**TASK, "base": base}
        pilot.apply_answer(self.repo, GOOD, task, CFG)
        pilot.export(self.repo, self.out)
        pilot.git(self.repo, "reset", "-q", "--hard")
        pilot.write_json(self.out / "task.json", task)
        pilot.write_json(self.out / "meta.json", {"model": "m", "summary": "直した @x", "round": 1})
        pilot.write_json(self.out / "evidence.json",
                         {"proof": "p", "tests_before": 1, "tests_after": 2, "changed_lines": 3})
        calls = []

        def api(path, method="GET", body=None, raw=False):
            calls.append((method, path.split("gentaron/r/")[1], body))
            if path.endswith("/pulls") and pr_error:
                raise urllib.error.HTTPError(path, pr_error, "", {}, None)
            if method == "GET" and "issues?" in path:
                return []
            return {"sha": "s%d" % len(calls), "tree": {"sha": "t"}, "number": 7, "html_url": "https://pr/7"}
        env = {"REPO": "gentaron/r", "BRANCH": "main", "PROVEN": "true", "RISK": "0.1", "GITHUB_OUTPUT": "",
               "PATCH_SHA": hashlib.sha256((self.out / "changes.patch").read_bytes()).hexdigest(), **env}
        with mock.patch.dict(os.environ, env), mock.patch.object(pilot, "api", api):
            pilot.publish(self.repo, self.out)
        return calls, [c for c in calls if c[0] != "GET"]

    def test_proven_change_becomes_a_pull_request_and_a_record(self):
        _, writes = self.publish()
        self.assertEqual([w[1] for w in writes],
                         ["git/blobs", "git/blobs", "git/trees", "git/commits", "git/refs", "pulls", "issues"])
        blobs = [base64.b64decode(w[2]["content"]).decode() for w in writes[:2]]
        self.assertIn("def f():\n    return 2\n", blobs)
        self.assertEqual(writes[4][2]["ref"], "refs/heads/autopilot/goal-x")
        self.assertNotIn("@x", writes[5][2]["body"])
        self.assertIn("https://pr/7", writes[6][2]["body"])

    def test_risky_or_unproven_change_only_leaves_a_record(self):
        for env in ({"RISK": "0.3"}, {"RISK": ""}, {"PROVEN": "false"}):
            with self.subTest(env):
                self.assertEqual([w[1] for w in self.publish(**env)[1]], ["issues"])

    def test_dry_run_writes_nothing(self):
        for env in ({}, {"RISK": "0.9"}):
            self.assertEqual(self.publish(DRY_RUN="true", **env)[1], [])

    def test_blocked_pull_request_keeps_the_branch_link(self):
        _, writes = self.publish(pr_error=403)
        self.assertIn("compare/autopilot/goal-x", writes[-1][2]["body"])

    def test_swapped_patch_is_refused(self):
        with self.assertRaises(SystemExit):
            self.publish(PATCH_SHA="0" * 64)

    def test_merge_only_with_the_switch(self):
        self.assertIn("pulls/7/merge", [w[1] for w in self.publish(AUTOMERGE="true")[1]])


class Publishing(unittest.TestCase):
    def test_merge_needs_switch_size_and_low_risk(self):
        small, big = {"changed_lines": 10}, {"changed_lines": 500}
        self.assertTrue(pilot.may_merge(small, 0.1, True))
        for args in ((small, 0.1, False), (big, 0.1, True), (small, 0.4, True)):
            self.assertFalse(pilot.may_merge(*args))

    def test_model_text_cannot_notify_people(self):
        self.assertEqual(pilot.plain("hi @someone\n```x"), "hi ＠someone x")


if __name__ == "__main__":
    unittest.main()

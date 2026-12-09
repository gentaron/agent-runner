"""Regression tests for the untrusted output -> privileged publish boundary."""
import contextlib
import io
import pathlib
import subprocess
import tempfile
import unittest
from security_gate import artifact_gate, check_path, PolicyError, worktree_gate


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, stderr=subprocess.DEVNULL)


class SecurityGateTest(unittest.TestCase):
    def test_normal_code_change_is_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            target = root / "target"
            target.mkdir()
            run("git", "init", "-q", cwd=target)
            run("git", "config", "user.email", "ci@example.invalid", cwd=target)
            run("git", "config", "user.name", "CI", cwd=target)
            (target / "README.md").write_text("hello\n")
            run("git", "add", "-A", cwd=target)
            run("git", "commit", "-qm", "init", cwd=target)
            (target / "src").mkdir()
            (target / "src/main.py").write_text("print('safe')\n")
            run("git", "add", "-A", cwd=target)
            result = root / "result"
            result.mkdir()
            (result / "status").write_text("ok\n")
            (result / "files.txt").write_bytes(run("git", "diff", "--cached", "--name-only", cwd=target))
            (result / "changes.patch").write_bytes(run("git", "diff", "--cached", "--binary", cwd=target))
            (result / "answer.md").write_text("普通の開発作業です\n")
            files = artifact_gate(result)
            self.assertEqual(files, ["src/main.py"])
            worktree_gate(target, result, files)

    def test_forbidden_paths(self):
        for path in [".github/workflows/deploy.yml", ".git/config",
                     ".ssh/id_rsa", "../out", "folder/../x", ".env",
                     "a/.npmrc", "secrets/private.pem", ".gitmodules"]:
            with self.subTest(path=path), self.assertRaises(PolicyError):
                check_path(path)

    def test_safe_examples_and_normal_files(self):
        for path in [".env.example", "src/app.ts", "package-lock.json", "README.md"]:
            with self.subTest(path=path):
                check_path(path)

    def test_generated_secret_is_blocked_without_printing_value(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "files.txt").write_text("")
            (root / "changes.patch").write_text("")
            (root / "answer.md").write_text("token " + "ghp_" + "x" * 30)
            with self.assertRaisesRegex(PolicyError, "possible GitHub token"):
                artifact_gate(root)

    def test_planted_canary_in_answer_or_patch_is_blocked(self):
        import os
        from unittest import mock
        canary = "dpl_" + "0123456789abcdef" * 2
        for where in ("answer.md", "changes.patch"):
            with self.subTest(where=where), tempfile.TemporaryDirectory() as d, \
                    mock.patch.dict(os.environ, {"GATE_CANARY": canary}):
                root = pathlib.Path(d)
                (root / "files.txt").write_text("")
                (root / "changes.patch").write_text("")
                (root / "answer.md").write_text("ok")
                (root / where).write_text("env dump: DEPLOY_TOKEN=" + canary)
                with self.assertRaisesRegex(PolicyError, "canary"):
                    artifact_gate(root)

    def test_malformed_patch_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "files.txt").write_text("file.bin\n")
            (root / "changes.patch").write_text("GIT binary patch\n")
            with self.assertRaisesRegex(PolicyError, "unparseable"):
                artifact_gate(root)


    def test_worker_cannot_forge_declared_path_list(self):
        with tempfile.TemporaryDirectory() as d:
            result = pathlib.Path(d)
            (result / "files.txt").write_text("safe.py\n")
            (result / "changes.patch").write_text(
                "diff --git a/evil.py b/evil.py\n"
                "new file mode 100644\n"
                "index 0000000..1111111\n"
                "--- /dev/null\n"
                "+++ b/evil.py\n"
                "@@ -0,0 +1 @@\n"
                "+print('hi')\n")
            with self.assertRaisesRegex(PolicyError, "do not match"):
                artifact_gate(result)

    def test_native_binary_is_blocked_even_with_approved_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            repo = root / "repo"
            repo.mkdir()
            run("git", "init", "-q", cwd=repo)
            (repo / "payload.bin").write_bytes(bytes(range(256)) * 20)
            run("git", "add", "-A", cwd=repo)
            (root / "files.txt").write_text("payload.bin\n")
            (root / "changes.patch").write_bytes(
                run("git", "diff", "--cached", "--binary", "--no-renames", cwd=repo))
            with self.assertRaisesRegex(PolicyError, "opaque binary"):
                artifact_gate(root)


if __name__ == "__main__":
    unittest.main()

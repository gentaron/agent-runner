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

    def test_binary_patch_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d)
            (root / "files.txt").write_text("file.bin\n")
            (root / "changes.patch").write_text("GIT binary patch\n")
            with self.assertRaisesRegex(PolicyError, "binary"):
                artifact_gate(root)


if __name__ == "__main__":
    unittest.main()

import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make_handoff.py"


class MakeHandoffTest(unittest.TestCase):
    def test_outputs_four_sections(self):
        with tempfile.TemporaryDirectory() as d:
            repo = pathlib.Path(d)
            subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True, text=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True)
            (repo / "hello.txt").write_text("hello\n", encoding="utf-8")
            subprocess.run(["git", "add", "hello.txt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-m", "Add hello"], cwd=repo, check=True, capture_output=True, text=True)

            r = subprocess.run([sys.executable, str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=True)

            for heading in ("# 引き継ぎ", "## 目的", "## 変更点", "## 未完了", "## 次の一手"):
                self.assertIn(heading, r.stdout)
            self.assertIn("Add hello", r.stdout)
            self.assertIn("hello.txt", r.stdout)


if __name__ == "__main__":
    unittest.main()

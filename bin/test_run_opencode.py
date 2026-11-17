"""run-opencode.sh の失敗分類とやり直し方針（OPS-001）を、偽の opencode で確かめる。ネットワーク不要。"""
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE / "run-opencode.sh"

FAKE = """#!/usr/bin/env bash
# 呼ばれた回数を数え、MODE に応じた失敗/成功を返す
c=$(cat "$COUNTER" 2>/dev/null || echo 0); c=$((c+1)); echo $c > "$COUNTER"
case "$FAKE_MODE" in
  auth) echo '{"type":"error","error":{"message":"401 Unauthorized: invalid api key"}}'; exit 1 ;;
  rate) echo '{"type":"error","error":{"message":"429 Too Many Requests"}}'; exit 1 ;;
  rate_then_ok)
    if [ "$c" -lt 2 ]; then echo '{"type":"error","error":{"message":"429 Too Many Requests"}}'; exit 1; fi
    echo "x" > edited.txt; echo '{"type":"text","part":{"type":"text","text":"done"}}' ;;
esac
"""


class RunOpencodeRetryTest(unittest.TestCase):
    def run_mode(self, mode):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            bindir = tmp / "bin"
            bindir.mkdir()
            fake = bindir / "opencode"
            fake.write_text(FAKE)
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            target = tmp / "target"
            target.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=target, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t",
                            "commit", "-q", "--allow-empty", "-m", "init"], cwd=target, check=True)
            models = tmp / "models.txt"
            models.write_text("m/b\nm/c\n")
            env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}", PROMPT="p", MODEL="m/a",
                       MODELS_FILE=str(models), RESULT_DIR=str(tmp / "result"),
                       TARGET_DIR=str(target), MAX_ATTEMPTS="3", ATTEMPT_SECS="20",
                       BACKOFF_BASE="1", BACKOFF_CAP="1", FAKE_MODE=mode,
                       COUNTER=str(tmp / "count"))
            subprocess.run(["bash", str(SCRIPT)], env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            r = tmp / "result"
            kind = (r / "failure_kind").read_text().strip() if (r / "failure_kind").exists() else ""
            return {
                "calls": int((tmp / "count").read_text()),
                "status": (r / "status").read_text().strip(),
                "kind": kind,
                "attempts": (r / "attempts.txt").read_text(),
            }

    def test_auth_error_stops_without_burning_other_models(self):
        out = self.run_mode("auth")
        self.assertEqual(out["calls"], 1)
        self.assertEqual(out["status"], "failed")
        self.assertEqual(out["kind"], "auth")

    def test_rate_limit_tries_every_model_and_is_reported_as_failure(self):
        out = self.run_mode("rate")
        self.assertEqual(out["calls"], 3)
        self.assertEqual(out["status"], "failed")
        self.assertEqual(out["kind"], "rate_limit")
        self.assertIn("失敗(rate_limit)", out["attempts"])

    def test_rate_limit_then_success_on_fallback(self):
        out = self.run_mode("rate_then_ok")
        self.assertEqual(out["calls"], 2)
        self.assertEqual(out["status"], "ok")


if __name__ == "__main__":
    unittest.main()

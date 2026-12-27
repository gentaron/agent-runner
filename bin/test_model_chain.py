import os
import pathlib
import stat
import subprocess
import tempfile
import unittest

import model_chain as mc

HERE = pathlib.Path(__file__).parent
BP, DS, MM, OR = "opencode/big-pickle", "opencode/deepseek-v4.1-flash-free", "opencode/mimo-v2.6-flash-free", "openrouter/openrouter/free"
FAKE = """#!/usr/bin/env bash
while [ $# -gt 0 ]; do [ "$1" = -m ] && m=$2; shift; done
echo "$m zen=${OPENCODE_API_KEY:-none} or=${OPENROUTER_API_KEY:-none}" >> "$CALLS"
case "$m" in
  opencode/*) echo '{"type":"error","error":{"data":{"message":"'"$FAIL"'"}}}'; exit 1 ;;
  *) echo '{"type":"text","part":{"type":"text","text":"done"}}' ;;
esac
"""


class ChainTest(unittest.TestCase):
    def test_paid_models_never_run(self):
        self.assertEqual(mc.chain("opencode/claude-opus-5-5", [BP, "openrouter/x/y", "openrouter/x/y:free"], None, True), [BP])

    def test_retired_models_and_missing_key_are_dropped(self):
        self.assertEqual(mc.chain(BP, [BP, "opencode/glm-5.3-flash-free", DS, OR], {BP, DS}, False), [BP, DS])

    def test_unreachable_catalogue_keeps_everything(self):
        self.assertEqual(mc.chain(BP, [DS, OR], None, True), [BP, DS, OR])


class FailoverTest(unittest.TestCase):
    """bin/run-opencode.sh を、偽の opencode で最後まで動かす。"""

    def run_script(self, fail, key):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "bin").mkdir()
            fake = d / "bin" / "opencode"
            fake.write_text(FAKE)
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            (d / "bin" / "sleep").write_text("#!/bin/sh\n")
            (d / "bin" / "sleep").chmod(0o755)
            repo = d / "repo"
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
                            "commit", "-q", "--allow-empty", "-m", "i"], check=True)
            env = {**os.environ, "PATH": "%s:%s" % (d / "bin", os.environ["PATH"]), "CALLS": str(d / "calls"), "FAIL": fail,
                   "PROMPT": "p", "MODEL": BP, "MODELS_FILE": str(HERE.parent / "models.txt"), "RESULT_DIR": str(d / "r"),
                   "TARGET_DIR": str(repo), "ZEN_MODELS_URL": "http://127.0.0.1:1", "OPENCODE_API_KEY": "Z", "OPENROUTER_API_KEY": key}
            subprocess.run(["bash", str(HERE / "run-opencode.sh")], env=env, check=True, capture_output=True)
            return (d / "calls").read_text().splitlines(), (d / "r" / "status").read_text().strip()

    def test_rate_limit_jumps_to_the_other_provider(self):
        # 2026-11-17 は opencode/ の4モデルが同時に 429 だった。残りを試しても無駄なので飛ばす
        calls, status = self.run_script("429 Too Many Requests", "R")
        self.assertEqual(calls, [BP + " zen=Z or=none", OR + " zen=none or=R"])
        self.assertEqual(status, "ok")

    def test_other_errors_still_try_the_same_provider(self):
        calls, _ = self.run_script("bad gateway", "R")
        self.assertEqual([c.split()[0] for c in calls], [BP, DS, MM])

    def test_without_a_second_provider_the_rest_is_still_tried(self):
        calls, status = self.run_script("429", "")
        self.assertEqual([c.split()[0] for c in calls], [BP, DS, MM])
        self.assertEqual(status, "failed")


if __name__ == "__main__":
    unittest.main()

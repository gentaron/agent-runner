import contextlib
import io
import json
import pathlib
import re
import tempfile
import unittest

import plan

HERE = pathlib.Path(__file__).parent


class PlanTest(unittest.TestCase):
    def test_every_collected_source_can_be_prompted(self):
        # 2026-12-17〜22 の夜間スカウトは、collect.py が足した github-oss を plan.py が知らずに止まった
        sources = set(re.findall(r'"source":\s*"([\w-]+)"', (HERE / "collect.py").read_text(encoding="utf-8")))
        self.assertIn("github-oss", sources)
        items = [{"id": "i%d" % n, "source": s, "title": s, "summary": "s"} for n, s in enumerate(sorted(sources))]
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump({"items": items}, f)
            f.flush()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                plan.prompt(f.name)
        for item in items:
            self.assertIn("- %s [" % item["id"], out.getvalue())


if __name__ == "__main__":
    unittest.main()

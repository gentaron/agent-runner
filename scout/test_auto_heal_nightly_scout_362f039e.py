import contextlib
import io
import json
import pathlib
import re
import tempfile
import unittest

import plan

HERE = pathlib.Path(__file__).parent

class PromptUnknownSourceTest(unittest.TestCase):
    def test_unknown_source_is_handled(self):
        # unknown source should not crash
        items = [{"id": "i1", "source": "unknown", "title": "t", "summary": "s"}]
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump({"items": items}, f)
            f.flush()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                plan.prompt(f.name)
            # output should contain the item id
            self.assertIn("- i1 [unknown] t — s", out.getvalue())

if __name__ == "__main__":
    unittest.main()

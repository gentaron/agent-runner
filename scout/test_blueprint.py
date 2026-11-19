"""目標の地図（blueprint.md）が選ぶ係の依頼文に入り、layer が記録に残ることを確かめる。"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plan  # noqa: E402

ITEMS = {"items": [{"id": "c01", "source": "hf-paper", "title": "Tiny music model",
                    "summary": "small free model", "url": "https://example.com/p"}]}


class BlueprintTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.items = os.path.join(self.dir, "items.json")
        json.dump(ITEMS, open(self.items, "w"))

    def test_prompt_includes_blueprint(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            plan.prompt(self.items)
        out = buf.getvalue()
        self.assertIn("# 目標の地図", out)
        self.assertIn("音楽制作", out)
        self.assertNotIn("__BLUEPRINT__", out)

    def test_layer_is_kept_in_why(self):
        answer = os.path.join(self.dir, "answer.md")
        allowed = os.path.join(self.dir, "allowed.txt")
        open(allowed, "w").write("gentaron/VAIZ\n")
        open(answer, "w").write(json.dumps({"picks": [{
            "item_id": "c01", "repo": "VAIZ", "title": "BGM の試作",
            "task": "動画に付ける短い BGM を無料で作る関数を1つとテストを足す。", "why": "音楽の箱が空だから",
            "layer": "8. 音楽制作"}]}, ensure_ascii=False))
        buf = io.StringIO()
        with redirect_stdout(buf):
            plan.validate(self.items, answer, allowed)
        picks = json.loads(buf.getvalue())["picks"]
        self.assertEqual(len(picks), 1)
        self.assertTrue(picks[0]["why"].startswith("【8. 音楽制作】"))


if __name__ == "__main__":
    unittest.main()

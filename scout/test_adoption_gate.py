import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from adoption_gate import adoption_gate
import plan


class AdoptionGateTest(unittest.TestCase):
    def test_improvement_is_adopted(self):
        result = adoption_gate([0.5] * 10, [0.7] * 10)
        self.assertTrue(result["adopt"])
        self.assertEqual(result["decision"], "adopt")
        self.assertAlmostEqual(result["gain"], 0.2)

    def test_regression_is_held(self):
        result = adoption_gate([0.8] * 10, [0.6] * 10)
        self.assertFalse(result["adopt"])
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["reason"], "regression against baseline")

    def test_insufficient_evidence_is_held(self):
        result = adoption_gate([0.5] * 2, [0.9] * 2, min_samples=5)
        self.assertFalse(result["adopt"])
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["reason"], "insufficient evidence")

    def test_existing_plan_flow_calls_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = os.path.join(tmp, "items.json")
            answer = os.path.join(tmp, "answer.md")
            allowed = os.path.join(tmp, "allowed.txt")
            with open(items, "w", encoding="utf-8") as f:
                json.dump({"items": [{"id": "c01", "source": "hf-paper", "title": "t",
                                      "url": "https://example.com", "summary": "s"}]}, f)
            with open(answer, "w", encoding="utf-8") as f:
                json.dump({"picks": [{"item_id": "c01", "repo": "demo", "title": "t",
                                      "task": "あ" * 30, "why": "w",
                                      "evidence": {"baseline_scores": [0.8] * 10,
                                                   "candidate_scores": [0.6] * 10}}]}, f)
            with open(allowed, "w", encoding="utf-8") as f:
                f.write("gentaron/demo\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                plan.validate(items, answer, allowed)
            result = json.loads(out.getvalue())

        self.assertEqual(result["picks"], [])
        self.assertIn("採用ゲート", result["rejected"][0]["reason"])


if __name__ == "__main__":
    unittest.main()

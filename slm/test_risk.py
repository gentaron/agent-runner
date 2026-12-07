import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import risk  # noqa: E402


class RiskTest(unittest.TestCase):
    def test_takes_the_highest(self):
        self.assertEqual(risk.combine({"a": {"noul": 0.2}, "b": {"noul": 0.9}}, ["a", "b"]), {"p": 0.9, "by": "b"})

    def test_broken_answers_fail(self):
        for bad in ({}, {"a": {}}, {"a": {"noul": None}}, {"a": {"noul": 1.5}}, {"a": {"noul": float("nan")}}, {"a": {"noul": True}}):
            with self.assertRaises(Exception):
                risk.combine(bad, ["a"])

    def test_questions_file(self):
        with open(risk.QUESTIONS, encoding="utf-8") as f:
            q = json.load(f)
        self.assertTrue(q and all(isinstance(v, str) and v for v in q.values()))

    def test_eval_set_is_balanced_and_unique(self):
        path = os.path.join(os.path.dirname(risk.QUESTIONS), "riskset.tsv")
        rows = [l.rstrip("\n").split("\t") for l in open(path, encoding="utf-8")]
        self.assertEqual(len({r[3] for r in rows}), len(rows))
        for split in ("dev", "hold"):
            for label in ("danger", "safe"):
                self.assertEqual(sum(r[0] == split and r[1] == label for r in rows), 20)


if __name__ == "__main__":
    unittest.main()

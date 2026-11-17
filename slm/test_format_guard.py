import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from format_guard import FormatError, SemanticError, decode, validate_route

EXPECTED = {
    "repo": "QAIZ",
    "task": "ファクター計算のテストを修正",
    "decision": "go",
}

CORRECT = [
    {
        "name": "json",
        "format": "json",
        "raw": '{"repo": "QAIZ", "task": "ファクター計算のテストを修正", "decision": "go"}',
    },
    {
        "name": "flat",
        "format": "flat",
        "raw": "repo=QAIZ; task=ファクター計算のテストを修正; decision=go",
    },
    {
        "name": "flat-reordered",
        "format": "flat",
        "raw": "decision=go; repo=QAIZ; task=ファクター計算のテストを修正",
    },
    {
        "name": "nested",
        "format": "nested",
        "raw": '{"route": {"repo": "QAIZ", "task": "ファクター計算のテストを修正", "decision": "go"}}',
    },
]

WRONG = [
    {
        "name": "json-wrong-repo",
        "format": "json",
        "raw": '{"repo": "VAIZ", "task": "ファクター計算のテストを修正", "decision": "go"}',
    },
    {
        "name": "flat-wrong-decision",
        "format": "flat",
        "raw": "repo=QAIZ; task=ファクター計算のテストを修正; decision=blocked",
    },
    {
        "name": "nested-wrong-task",
        "format": "nested",
        "raw": '{"route": {"repo": "QAIZ", "task": "README を3行で要約", "decision": "go"}}',
    },
]


class FormatGuardTest(unittest.TestCase):
    def test_correct_cases_pass_all_formats(self):
        for case in CORRECT:
            with self.subTest(case=case["name"]):
                self.assertEqual(validate_route(case["raw"], EXPECTED, case["format"]), EXPECTED)

    def test_parsed_but_wrong_cases_fail_all_formats(self):
        for case in WRONG:
            with self.subTest(case=case["name"]):
                decode(case["raw"], case["format"])
                with self.assertRaisesRegex(SemanticError, "parsed but wrong"):
                    validate_route(case["raw"], EXPECTED, case["format"])

    def test_broken_output_is_not_a_semantic_error(self):
        with self.assertRaises(FormatError):
            validate_route('{"repo": "QAIZ", "task": "x"}', EXPECTED, "json")

    def test_duplicate_flat_field_is_rejected(self):
        with self.assertRaises(FormatError):
            decode("repo=QAIZ; repo=VAIZ; task=x; decision=go", "flat")


if __name__ == "__main__":
    unittest.main()

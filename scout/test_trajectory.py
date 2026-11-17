import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from trajectory import extract_actions


class TrajectoryTest(unittest.TestCase):
    def test_extracts_representative_log_actions(self):
        log = """
$ rg "connectToServer" -n src
src/services/process.ts:712: function connectToServer() {
[tool:Edit] filePath=src/services/process.ts
Updated error handling in connectToServer
$ pytest tests/test_process.py -q
1 passed
"""
        self.assertEqual(
            extract_actions(log),
            ["repo_search", "file_edit", "test_execution"],
        )

    def test_empty_log(self):
        self.assertEqual(extract_actions(""), [])


if __name__ == "__main__":
    unittest.main()

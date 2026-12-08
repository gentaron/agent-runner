import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shortlist  # noqa: E402


class SureTest(unittest.TestCase):
    def test_only_a_clear_winner(self):
        self.assertEqual(shortlist.sure([(11, "seo"), (2, "x")]), "seo")
        self.assertEqual(shortlist.sure([(8, "VAIZ"), (3, "x")]), "VAIZ")
        self.assertEqual(shortlist.sure([(9, "only")]), "only")
        for weak in ([], [(7, "a")], [(6, "minagal"), (1, "b")], [(9, "a"), (4, "b")]):
            self.assertIsNone(shortlist.sure(weak))


if __name__ == "__main__":
    unittest.main()

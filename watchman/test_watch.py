import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import watch as w


class WatchTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(w.findings([{"sha": "a" * 40, "message": "m"}], lambda s: True,
                                    [{"before": "b" * 40, "head": "a" * 40}], lambda b, h: "ahead"), [])

    def test_direct_push_and_force_push(self):
        out = w.findings([{"sha": "a" * 40, "message": "evil"}], lambda s: False,
                         [{"before": "b" * 40, "head": "a" * 40}], lambda b, h: "diverged")
        self.assertEqual(len(out), 2)


if __name__ == "__main__":
    unittest.main()

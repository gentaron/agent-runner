"""Regression test for parse_patch with filenames containing ' b/'."""
import importlib.util
import unittest


def load_target():
    spec = importlib.util.spec_from_file_location("target", "bin/write-agent-log.py")
    target = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(target)
    return target


class ParsePatchTest(unittest.TestCase):
    def test_filename_containing_space_b_slash(self):
        target = load_target()
        patch = (
            "diff --git a/dir b/x.txt b/dir b/x.txt\n"
            "index 0000000..1111111 100644\n"
            "--- a/dir b/x.txt\n"
            "+++ b/dir b/x.txt\n"
            "@@ -1 +1 @@\n"
            "-old\n"
            "+new\n"
        )
        stats = target.parse_patch(patch)
        self.assertIn("dir b/x.txt", stats)
        self.assertEqual(stats["dir b/x.txt"]["add"], 1)
        self.assertEqual(stats["dir b/x.txt"]["del"], 1)


if __name__ == "__main__":
    unittest.main()

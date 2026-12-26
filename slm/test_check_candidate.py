"""候補の記録と、CPU 容量・重みキャッシュの判定が未検証として扱われることを確かめる。"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_candidate


def memfile(tmp, mb):
    path = os.path.join(tmp, "meminfo")
    with open(path, "w", encoding="utf-8") as f:
        f.write("MemTotal:       %d kB\nMemAvailable:   %d kB\n" % (mb * 1024, mb * 1024))
    return path


class CandidateCheckTest(unittest.TestCase):
    def setUp(self):
        with open(check_candidate.DEFAULT_CONFIG, encoding="utf-8") as f:
            self.cand = json.load(f)["candidates"][0]

    def test_recorded_version_and_license(self):
        self.assertEqual(self.cand["id"], "Qwen/Qwen4-35B-A3B")
        self.assertEqual(self.cand["version"], "Qwen4-35B-A3B")
        self.assertEqual(self.cand["license"], "Apache-2.0")
        self.assertFalse(self.cand["enable"])

    def test_ci_capacity_is_below_estimate_and_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = check_candidate.inspect(self.cand, memfile(tmp, 16384), os.path.join(tmp, "hub"))
        checks = out["checks"]
        self.assertEqual(out["status"], "unverified")
        self.assertEqual(out["license"], "Apache-2.0")
        self.assertFalse(checks["pinned_version"]["verified"])
        self.assertEqual(checks["cpu_capacity"]["ram_gib"], 16.0)
        self.assertGreater(checks["cpu_capacity"]["required_gib_estimate"], 16.0)
        self.assertFalse(checks["cpu_capacity"]["fits_estimate"])
        self.assertEqual(checks["weights"]["cached_files"], 0)
        self.assertFalse(checks["free_tier"]["verified"])

    def test_large_ram_and_cached_weights_stay_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "hub", "Qwen", "Qwen4-35B-A3B")
            os.makedirs(root)
            open(os.path.join(root, "model-00001-of-00001.safetensors"), "wb").close()
            out = check_candidate.inspect(self.cand, memfile(tmp, 65536), os.path.join(tmp, "hub"))
        self.assertTrue(out["checks"]["cpu_capacity"]["fits_estimate"])
        self.assertEqual(out["checks"]["weights"]["cached_files"], 1)
        self.assertEqual(out["status"], "unverified")


if __name__ == "__main__":
    unittest.main()

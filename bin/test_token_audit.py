"""token_audit の判定（ネットワークなし）。"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import token_audit as t


class TokenAuditTest(unittest.TestCase):
    def test_kind_never_echoes_value(self):
        self.assertEqual(t.token_kind("github_pat_" + "x" * 50), "fine-grained PAT")
        self.assertTrue(t.token_kind("ghp_" + "y" * 36).startswith("classic"))
        self.assertEqual(t.token_kind("ghs_abc"), "GitHub App installation token")

    def test_clean_short_lived_token_passes(self):
        text, risk = t.summarize("GitHub App installation token", "2026-11-17 13:00:00 UTC", None,
                                 ["gentaron/a"], ["gentaron/a"], {"gentaron/a": []}, set(), {})
        self.assertFalse(risk)
        self.assertNotIn("ghs_", text)

    def test_risks_are_flagged(self):
        cases = [
            ("classic PAT（範囲が広い）", "2026-12-01", set(), {}),
            ("fine-grained PAT", None, set(), {}),                      # 期限なし
            ("fine-grained PAT", "2026-12-01", {"gentaron/private"}, {}),  # 範囲が広い
            ("fine-grained PAT", "2026-12-01", set(), {"gentaron/a": ["secrets"]}),
        ]
        for kind, exp, extra, excess in cases:
            with self.subTest(kind=kind, exp=exp, extra=extra, excess=excess):
                _, risk = t.summarize(kind, exp, None, ["gentaron/a"], ["gentaron/a"],
                                      excess or {"gentaron/a": []}, extra, {})
                self.assertTrue(risk)


if __name__ == "__main__":
    unittest.main()

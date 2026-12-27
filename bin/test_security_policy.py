import unittest

import security_policy as policy


class AutopilotBoundary(unittest.TestCase):
    def setUp(self):
        self.main = (policy.WORKFLOWS / "autopilot.yml").read_text(encoding="utf-8")
        self.round = (policy.WORKFLOWS / "autopilot-round.yml").read_text(encoding="utf-8")

    def test_current_workflows_pass(self):
        self.assertEqual(policy.audit(), [])

    def test_each_broken_boundary_is_reported(self):
        cases = (
            (self.main.replace("issues: read", "issues: write"), self.round, "outside the publish"),
            (self.main + "\n        run: bash engine/slm/start-models.sh", self.round, "must not run models"),
            (self.main, self.round + "\n          GH_TOKEN: x", "generated code runs"),
            (self.main.replace(" && needs.plan.outputs.public == 'true'", "", 1), self.round, "private code"),
        )
        for main, round_, expected in cases:
            with self.subTest(expected):
                self.assertTrue(any(expected in i for i in policy.audit_autopilot(main, round_)))

    def test_openrouter_needs_a_zero_price_cap(self):
        def config(cap, collect="deny"):
            return {"provider": {"openrouter": {"models": {"m": {"options": {"provider": {"max_price": cap, "data_collection": collect}}}}}}}
        zero = {"prompt": 0, "completion": 0, "request": 0, "image": 0}
        self.assertEqual(policy.audit_price_cap("x", config(zero)), [])
        self.assertTrue(policy.audit_price_cap("x", config({**zero, "prompt": 1})))
        self.assertTrue(policy.audit_price_cap("x", config(zero, "allow")))


if __name__ == "__main__":
    unittest.main()

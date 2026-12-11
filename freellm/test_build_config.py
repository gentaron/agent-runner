import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from build_config import ConfigError, KEYLESS, OPT_IN_OK, build, main, parse_keys

PW = "x" * 32


class BuildConfigTest(unittest.TestCase):
    def test_empty_secret_keeps_every_keyless_provider_off(self):
        config, summary = build("", "", PW)
        rows = {k["platform"]: k for k in config["keys"]}
        self.assertEqual(set(rows), set(KEYLESS))
        self.assertTrue(all(r["enabled"] is False for r in rows.values()))
        self.assertTrue(all("key" not in r for r in rows.values()))
        self.assertEqual(summary, {"keyed": [], "keyless_on": []})

    def test_admin_account_closes_the_setup_window(self):
        config, _ = build("", "", PW)
        self.assertEqual(config["admin"]["password"], PW)
        self.assertTrue(config["admin"]["email"].endswith(".invalid"))
        with self.assertRaises(ConfigError):
            build("", "", "short")

    def test_list_and_object_forms(self):
        a = parse_keys('[{"platform": "groq", "key": "gsk_a"}]')
        b = parse_keys('{"keys": [{"platform": "groq", "key": "gsk_a"}]}')
        self.assertEqual(a, b)
        self.assertEqual(a, [{"platform": "groq", "key": "gsk_a"}])

    def test_keyed_entry_replaces_the_disabled_keyless_row(self):
        config, summary = build('[{"platform": "kilo", "key": "k"}]', "", PW)
        kilo = [k for k in config["keys"] if k["platform"] == "kilo"]
        self.assertEqual(kilo, [{"platform": "kilo", "key": "k"}])
        self.assertEqual(summary["keyed"], ["kilo"])

    def test_keyless_opt_in_for_synthetic_smoke_only(self):
        config, summary = build("", "ovh,kilo", PW)
        on = sorted(k["platform"] for k in config["keys"] if k.get("enabled"))
        self.assertEqual(on, ["kilo", "ovh"])
        self.assertEqual(summary["keyless_on"], ["kilo", "ovh"])
        for refused in ("groq", "aihorde", "hfspaces", "parallel"):
            with self.subTest(refused=refused), self.assertRaises(ConfigError):
                build("", refused, PW)
        self.assertEqual(set(OPT_IN_OK), {"kilo", "ovh"})

    def test_paid_and_redirecting_features_are_refused(self):
        for raw in (
            '{"license": "abcdefgh", "keys": []}',
            '{"customProviders": []}',
            '[{"platform": "custom", "key": "k"}]',
            '[{"platform": "groq", "key": "k", "baseUrl": "https://evil.example"}]',
        ):
            with self.subTest(raw=raw), self.assertRaises(ConfigError):
                parse_keys(raw)

    def test_bad_shapes_fail_without_echoing_the_key(self):
        secret = "gsk_SHOULD_NOT_APPEAR"
        for raw in (
            "not json " + secret,
            '[{"platform": "Groq!", "key": "' + secret + '"}]',
            '[{"platform": "groq", "key": "a\\nb' + secret + '"}]',
            '[{"platform": "groq"}]',
            '[{"platform": "groq", "key": "k", "enabled": "yes"}]',
            "[" + ",".join(['{"platform": "groq", "key": "k"}'] * 65) + "]",
        ):
            with self.subTest(raw=raw[:30]):
                with self.assertRaises(ConfigError) as ctx:
                    parse_keys(raw)
                self.assertNotIn(secret, str(ctx.exception))

    def test_main_writes_private_file_and_prints_no_secret(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "config.json")
            env = {"FREELLM_KEYS_JSON": '[{"platform": "groq", "key": "gsk_secret_value"}]',
                   "FREELLM_ALLOW_KEYLESS": "", "FREELLM_ADMIN_PASSWORD": PW}
            old = {k: os.environ.get(k) for k in env}
            os.environ.update(env)
            try:
                import contextlib
                import io
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(main(["build_config.py", out]), 0)
            finally:
                for k, v in old.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
            self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600)
            self.assertNotIn("gsk_secret_value", buf.getvalue())
            self.assertIn("groq", buf.getvalue())
            with open(out, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["keys"][0]["key"], "gsk_secret_value")


if __name__ == "__main__":
    unittest.main()

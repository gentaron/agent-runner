from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import prepare

HOME = '<link rel="canonical" href="https://genesisvault.netlify.app/"><script>fetch("/api/unlock")</script>'


class Prepare(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "index.html").write_text(HOME, encoding="utf-8")

    def test_passwords_never_go_to_the_mirror_host(self):
        (self.root / "a.js").write_text("post(`/api/views`);x='/api/unlock'", encoding="utf-8")
        (self.root / "sw.js").write_text("x", encoding="utf-8")
        prepare.prepare(self.root)
        text = (self.root / "index.html").read_text() + (self.root / "a.js").read_text()
        self.assertNotRegex(text, r"""["'`]/api/""")
        self.assertIn("https://genesisvault.netlify.app/api/unlock", text)
        self.assertFalse((self.root / "sw.js").exists())

    def test_refuses_keys_links_and_broken_builds(self):
        (self.root / "k.txt").write_text("ghp_" + "a" * 36, encoding="utf-8")
        with self.assertRaises(SystemExit):
            prepare.prepare(self.root)
        (self.root / "k.txt").unlink()
        (self.root / "l").symlink_to("/etc/passwd")
        with self.assertRaises(SystemExit):
            prepare.prepare(self.root)
        (self.root / "l").unlink()
        (self.root / "index.html").write_text("no canonical", encoding="utf-8")
        with self.assertRaises(SystemExit):
            prepare.prepare(self.root)

    def test_refuses_more_files_than_the_host_takes(self):
        for i in range(prepare.MAX_FILES):
            (self.root / f"{i}.css").touch()
        with self.assertRaises(SystemExit):
            prepare.prepare(self.root)


if __name__ == "__main__":
    unittest.main()

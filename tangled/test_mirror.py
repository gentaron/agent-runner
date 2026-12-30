import subprocess
import tempfile
import unittest
from pathlib import Path

import mirror


def repo(name, **extra):
    return {"name": name, "private": False, "fork": False, "size": 5, "default_branch": "main", **extra}


class Choose(unittest.TestCase):
    def test_only_proven_public_sources_are_copied(self):
        unknown = repo("unknown")
        del unknown["private"]
        repos = [repo("b", size=9), repo("a"), repo("secret", private=True), repo("fork", fork=True),
                 repo("empty", size=0), repo("held"), unknown, repo("../evil")]
        self.assertEqual([r["name"] for r in mirror.choose(repos, {"held"})], ["a", "b"])

    def test_hold_list_ignores_comments(self):
        self.assertEqual(mirror.held("# x\na  # why\n\nb\n"), {"a", "b"})
        self.assertIn("edu", mirror.held(mirror.HOLD.read_text(encoding="utf-8")))


class FakeNetwork:
    def __init__(self, records=()):
        self.calls, self.records = [], list(records)

    def __call__(self, url, body=None, token=None):
        self.calls.append((url, body, token))
        if "createSession" in url:
            return {"did": "did:plc:me", "accessJwt": "session"}
        if "getServiceAuth" in url:
            return {"token": "knot-only"}
        if "createRepo" in url:
            return {"did": "did:plc:repo"}
        if "listRecords" in url:
            return {"records": self.records}
        return {"uri": "at://did:plc:me/x/rkey1"}


class Client(unittest.TestCase):
    def client(self, **kwargs):
        network = FakeNetwork(**kwargs)
        return mirror.Tangled("https://pds.test", "me.test", "app-pass", "knot.test", network), network

    def test_password_goes_only_to_the_account_server(self):
        client, network = self.client()
        client.create(repo("tool", description="x" * 200))
        client.remove_key(client.add_key("ssh-ed25519 AAAA"))
        for url, body, token in network.calls[1:]:
            self.assertNotIn("app-pass", str(body))
            if url.startswith("https://knot.test"):
                self.assertEqual(token, "knot-only")
                self.assertEqual(len(body["description"]), 140)
                self.assertIs(body["private"], False)

    def test_the_new_repository_is_declared_under_its_name(self):
        client, network = self.client()
        client.create(repo("tool"))
        body = network.calls[-1][1]
        self.assertEqual((body["rkey"], body["record"]["repo"]), ("tool", "did:plc:repo"))

    def test_existing_repositories_are_recognised(self):
        client, _ = self.client(records=[{"uri": "at://did:plc:me/org.tangled.repo.declaration/tool"}])
        self.assertEqual(client.declared(), {"tool"})

    def test_temporary_key_is_removed_even_when_a_push_fails(self):
        client, network = self.client()
        original = mirror.push
        mirror.push = lambda *a, **k: (_ for _ in ()).throw(mirror.MirrorError("no"))
        try:
            self.assertEqual(mirror.run(client, [repo("tool")], "git@x:me"), ["tool"])
        finally:
            mirror.push = original
        self.assertIn("deleteRecord", network.calls[-1][0])


class Push(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source, self.target = self.root / "source", self.root / "target.git"
        self.sh("init", "-q", "-b", "main", str(self.source))
        self.commit("one")
        self.sh("tag", "v1", cwd=self.source)
        self.sh("branch", "side", cwd=self.source)
        self.sh("init", "-q", "--bare", str(self.target))

    def sh(self, *args, cwd=None):
        return subprocess.run(("git", "-c", "user.name=t", "-c", "user.email=t@t") + args, cwd=cwd, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, text, *extra):
        self.sh("commit", "-q", "--allow-empty", "-m", text, *extra, cwd=self.source)

    def push(self, name):
        return mirror.push(str(self.source), str(self.target), "main", str(self.root / name), attempts=1, wait=0)

    def test_history_branches_and_tags_arrive_and_update(self):
        self.assertEqual(self.push("a"), "")
        self.commit("two")
        self.assertEqual(self.push("b"), "")
        refs = self.sh("for-each-ref", "--format=%(refname)", cwd=self.target).split()
        self.assertEqual(refs, ["refs/heads/main", "refs/heads/side", "refs/tags/v1"])
        self.assertEqual(self.sh("rev-parse", "main", cwd=self.target), self.sh("rev-parse", "main", cwd=self.source))

    def test_work_done_on_the_other_side_is_never_overwritten(self):
        self.push("a")
        before = self.sh("rev-parse", "main", cwd=self.target)
        self.commit("rewritten", "--amend")
        with self.assertRaises(mirror.MirrorError):
            self.push("b")
        self.assertEqual(self.sh("rev-parse", "main", cwd=self.target), before)


if __name__ == "__main__":
    unittest.main()

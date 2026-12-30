#!/usr/bin/env python3
"""公開リポジトリを Tangled（tangled.org）へ写す。

  mirror.py plan                 何を写すかを出すだけ。鍵は要らない
  mirror.py push --repo NAME     1つだけ写す
  mirror.py push --all           公開・フォーク以外・保留以外をすべて写す

非公開のリポジトリは扱わない。公開だと確かめたものだけを、認証なしで取りに行く。
GH_TOKEN は一覧の回数制限を避けるためだけに使う。
Tangled 側を強制上書きしない。送信用の SSH 鍵は毎回作り、終わったら登録ごと消す。
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

OWNER = "gentaron"
HOLD = Path(__file__).with_name("hold.txt")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
HOST = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")
DECLARATION = "org.tangled.repo.declaration"
SSH_KEY = "org.tangled.key.sshKey"


class MirrorError(Exception):
    pass


def http(url, body=None, token=None, timeout=60):
    headers = {"Accept": "application/json", "User-Agent": "gentaron-tangled-mirror"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as err:
        # 応答の本文だけを出す。送った中身（パスワードなど）は出さない
        detail = err.read(300).decode("utf-8", "replace")
        path = urllib.parse.urlsplit(url).path
        raise MirrorError("%s: HTTP %d %s" % (path, err.code, detail)) from None


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def held(text):
    return {line.split("#")[0].strip() for line in text.splitlines()} - {""}


def choose(repos, hold):
    """写す対象。公開だと確かめられないものは外す。"""
    keep = []
    for repo in repos:
        if repo.get("private") is not False or repo.get("fork") or not repo.get("size"):
            continue
        if repo["name"] in hold or not NAME.match(repo["name"]):
            continue
        keep.append(repo)
    return sorted(keep, key=lambda repo: repo["size"])


def github_repos():
    found = []
    for page in range(1, 11):
        batch = http("https://api.github.com/users/%s/repos?type=owner&per_page=100&page=%d" % (OWNER, page),
                     token=os.environ.get("GH_TOKEN"))
        found += batch
        if len(batch) < 100:
            return found
    raise MirrorError("too many repositories")


def pds_of(did):
    if did.startswith("did:plc:"):
        doc = http("https://plc.directory/" + did)
    elif did.startswith("did:web:") and HOST.match(did[8:]):
        doc = http("https://%s/.well-known/did.json" % did[8:])
    else:
        raise MirrorError("unsupported account id")
    for service in doc.get("service", []):
        url = service.get("serviceEndpoint", "")
        if service.get("id", "").endswith("#atproto_pds") and url.startswith("https://"):
            return url.rstrip("/")
    raise MirrorError("account server not found")


class Tangled:
    def __init__(self, pds, handle, password, knot, call=http):
        self.pds, self.handle, self.knot, self.call = pds, handle, knot, call
        session = call(pds + "/xrpc/com.atproto.server.createSession",
                       {"identifier": handle, "password": password})
        self.did, self.token = session["did"], session["accessJwt"]

    def _pds(self, method, body=None, **query):
        url = self.pds + "/xrpc/" + method + ("?" + urllib.parse.urlencode(query) if query else "")
        return self.call(url, body, self.token)

    def declared(self):
        names, cursor = set(), None
        while True:
            query = {"repo": self.did, "collection": DECLARATION, "limit": 100}
            if cursor:
                query["cursor"] = cursor
            page = self._pds("com.atproto.repo.listRecords", **query)
            names |= {record["uri"].rsplit("/", 1)[1] for record in page.get("records", [])}
            cursor = page.get("cursor")
            if not cursor or not page.get("records"):
                return names

    def create(self, repo):
        method = "org.tangled.repo.createRepo"
        auth = self._pds("com.atproto.server.getServiceAuth", aud="did:web:" + self.knot, lxm=method,
                         exp=int(time.time()) + 60)
        body = {"name": repo["name"], "defaultBranch": repo["default_branch"], "createdAt": now(), "private": False}
        description = (repo.get("description") or "").strip()[:140]
        if description:
            body["description"] = description
        made = self.call("https://%s/xrpc/%s" % (self.knot, method), body, auth["token"])
        if not str(made.get("did", "")).startswith("did:"):
            raise MirrorError("knot did not return a repository id")
        self._pds("com.atproto.repo.putRecord", {
            "repo": self.did, "collection": DECLARATION, "rkey": repo["name"],
            "record": {"$type": DECLARATION, "repo": made["did"], "createdAt": now()}})

    def add_key(self, public_key):
        made = self._pds("com.atproto.repo.createRecord", {
            "repo": self.did, "collection": SSH_KEY,
            "record": {"$type": SSH_KEY, "name": "github-mirror (temporary)", "publicKey": public_key,
                       "createdAt": now()}})
        return made["uri"].rsplit("/", 1)[1]

    def remove_key(self, rkey):
        self._pds("com.atproto.repo.deleteRecord", {"repo": self.did, "collection": SSH_KEY, "rkey": rkey})


def git(*args, cwd=None, env=None, timeout=900):
    clean = {key: value for key, value in os.environ.items() if not key.startswith("TANGLED_")}
    clean.update(GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1", **(env or {}))
    return subprocess.run(("git",) + args, cwd=cwd, env=clean, timeout=timeout,
                          capture_output=True, text=True, errors="replace")


def push(source, target, branch, folder, env=None, attempts=6, wait=10):
    """枝とタグを送る。既定の枝が届かなければ失敗。ほかの枝が食い違うときは知らせるだけ。"""
    done = git("clone", "--quiet", "--mirror", source, folder)
    if done.returncode:
        raise MirrorError("clone failed: " + done.stderr.strip()[-200:])
    main = "refs/heads/%s:refs/heads/%s" % (branch, branch)
    for attempt in range(attempts):
        # 作ったばかりのリポジトリと鍵が行き渡るまで、少しかかることがある
        done = git("push", "--quiet", target, main, cwd=folder, env=env)
        if done.returncode == 0:
            break
        if "rejected" in done.stderr or attempt == attempts - 1:
            raise MirrorError("push failed: " + done.stderr.strip()[-300:])
        time.sleep(wait)
    rest = git("push", "--quiet", target, "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*", cwd=folder, env=env)
    return "" if rest.returncode == 0 else "some branches or tags were not updated"


def run(client, repos, base):
    existing, failed = client.declared(), []
    with tempfile.TemporaryDirectory() as work:
        key = os.path.join(work, "key")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "mirror", "-f", key], check=True)
        rkey = client.add_key(Path(key + ".pub").read_text().strip())
        env = {"GIT_SSH_COMMAND": "ssh -i %s -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=20 "
                                  "-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=%s/hosts" % (key, work)}
        try:
            for repo in repos:
                name = repo["name"]
                try:
                    if name not in existing:
                        client.create(repo)
                    with tempfile.TemporaryDirectory(dir=work) as folder:
                        note = push("https://github.com/%s/%s.git" % (OWNER, name), "%s/%s" % (base, name),
                                    repo["default_branch"], folder, env)
                    print("ok    %s%s" % (name, " (%s)" % note if note else ""), flush=True)
                except (MirrorError, OSError, KeyError, subprocess.TimeoutExpired) as err:
                    failed.append(name)
                    print("fail  %s: %s" % (name, err), flush=True)
        finally:
            client.remove_key(rkey)
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("plan", "push"))
    parser.add_argument("--repo", default="")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    hold = held(HOLD.read_text(encoding="utf-8"))
    repos = choose(github_repos(), hold)
    if args.repo:
        repos = [repo for repo in repos if repo["name"] == args.repo]
        if not repos:
            raise MirrorError("not a public repository of %s, or on hold: %s" % (OWNER, args.repo))
    if args.mode == "plan":
        for repo in repos:
            print("%8d KB  %s" % (repo["size"], repo["name"]))
        print("total %d repositories; on hold: %s" % (len(repos), ", ".join(sorted(hold))))
        return 0
    if not args.repo and not args.all:
        raise MirrorError("choose --repo NAME or --all")
    handle = os.environ.get("TANGLED_HANDLE", "").strip().lstrip("@").lower()
    password = os.environ.get("TANGLED_APP_PASSWORD", "").strip()
    knot = os.environ.get("TANGLED_KNOT", "").strip() or "knot1.tangled.sh"
    if not HOST.match(handle) or not password or not HOST.match(knot):
        raise MirrorError("TANGLED_HANDLE or TANGLED_APP_PASSWORD is missing or malformed")
    found = http("https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle?"
                 + urllib.parse.urlencode({"handle": handle}))
    client = Tangled(pds_of(found["did"]), handle, password, knot)
    if client.did != found["did"]:
        raise MirrorError("signed in to a different account")
    failed = run(client, repos, "git@tangled.org:" + handle)
    print("done: %d ok, %d failed" % (len(repos) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except MirrorError as err:
        print("::error::" + str(err), file=sys.stderr)
        raise SystemExit(1)

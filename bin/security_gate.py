#!/usr/bin/env python3
"""Fail-closed boundary between untrusted coding output and a token-bearing PR publisher.

No dependencies, no network, no secret values in diagnostic output.
The work job runs this after model execution (without its model API credential).
The publish job rechecks untrusted downloaded artifacts before handling TARGET_TOKEN.
"""
import os
import pathlib
import re
import subprocess
import sys

MAX_PATCH_BYTES = 25 * 1024 * 1024
SECRET_PATTERNS = {
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    "LLM API key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b"),
    "AWS access key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "private key": re.compile(r"-----BEGIN (?:OPENSSH|RSA|EC|DSA|PGP) PRIVATE KEY-----"),
}
DENIED_NAMES = {".gitmodules", ".npmrc", ".pypirc", ".netrc", "id_rsa", "id_ed25519",
                "credentials.json", "service-account.json", "opencode-auth.json"}
DENIED_SUFFIX = (".pem", ".p12", ".pfx", ".key", ".jks", ".keystore")
MEDIA_SUFFIX = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".ico", ".bmp", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".wav", ".ogg", ".mp4", ".webm", ".pdf"}


class PolicyError(Exception):
    pass


def check_path(value):
    if not value or "\x00" in value or "\n" in value or "\r" in value:
        raise PolicyError("unsafe or ambiguous path")
    if value.startswith("/") or "\\" in value or ".." in pathlib.PurePosixPath(value).parts:
        raise PolicyError("invalid file path")
    parts = pathlib.PurePosixPath(value).parts
    lowered = [p.lower() for p in parts]
    if ".git" in lowered or ".github" in lowered or ".ssh" in lowered:
        raise PolicyError("protected control-plane / credential path")
    if any(p.startswith(".env") and p not in (".env.example", ".env.sample", ".env.template") for p in lowered):
        raise PolicyError("environment/credential file")
    if lowered[-1] in DENIED_NAMES or lowered[-1].endswith(DENIED_SUFFIX):
        raise PolicyError("credential-bearing file type")


def check_material(text):
    # SEC-014: per-run canary planted in the model environment. Any echo of it means
    # the model was steered into dumping its environment; fail closed.
    canary = os.environ.get("GATE_CANARY", "")
    if len(canary) >= 16 and canary in text:
        raise PolicyError("planted canary secret leaked into generated output")
    for label, pat in SECRET_PATTERNS.items():
        if pat.search(text):
            raise PolicyError("possible " + label + " in generated output; secret value withheld")


def artifact_gate(result):
    if not result.is_dir():
        raise PolicyError("missing result directory")
    files_path = result / "files.txt"
    patch_path = result / "changes.patch"
    # An answer without a file change is still untrusted data later sent to GitHub.
    answer = result / "answer.md"
    for filename in ("answer.md", "attempts.txt", "model", "status"):
        generated = result / filename
        if not generated.is_file():
            continue
        if generated.stat().st_size > 200_000:
            raise PolicyError("excessively large generated output")
        check_material(generated.read_text(encoding="utf-8", errors="replace"))
    if not files_path.is_file() or not patch_path.is_file():
        raise PolicyError("missing patch metadata")
    if patch_path.stat().st_size > MAX_PATCH_BYTES:
        raise PolicyError("patch too large for safe automated publishing")
    paths = files_path.read_text(encoding="utf-8", errors="strict").splitlines()
    if len(paths) != len(set(paths)):
        raise PolicyError("duplicate file paths")
    if len(paths) > 100:
        raise PolicyError("too many files in one automated PR")
    for path in paths:
        check_path(path)
    raw = patch_path.read_text(encoding="utf-8", errors="replace")
    check_material(raw)
    # Never trust files.txt supplied by an untrusted worker: derive the actual
    # changed paths independently from Git's patch parser, on the publish runner.
    if raw.strip():
        parsed = subprocess.run(["git", "apply", "--numstat"],
                                input=patch_path.read_bytes(),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if parsed.returncode:
            raise PolicyError("unparseable or malformed submitted patch")
        patched = []
        for line in parsed.stdout.decode("utf-8", errors="strict").splitlines():
            cols = line.split("\t", 2)
            if len(cols) != 3:
                raise PolicyError("ambiguous patched file name")
            check_path(cols[2])
            patched.append(cols[2])
        if sorted(patched) != sorted(paths):
            raise PolicyError("actual patch paths do not match declared paths")
        for line in raw.splitlines():
            if line.startswith(("new file mode ", "old mode ", "new mode ", "deleted file mode ")):
                if line.rsplit(" ", 1)[-1] not in ("100644", "100755"):
                    raise PolicyError("special file mode in patch")
    # Keep PWA icons, media, and other legitimate binary development working.
    # Reject native binaries/archives that a reviewer cannot audit as source.
    for section in re.split(r"(?=^diff --git )", raw, flags=re.M):
        if "GIT binary patch" not in section and "Binary files " not in section:
            continue
        header = section.splitlines()[0]
        match = re.match(r"^diff --git a/(.+?) b/(.+)$", header)
        if not match or pathlib.PurePosixPath(match.group(2)).suffix.lower() not in MEDIA_SUFFIX:
            raise PolicyError("non-media executable or opaque binary requires manual review")
    if bool(paths) != bool(raw.strip()):
        raise PolicyError("files/patch mismatch")
    return paths


def git(*args):
    p = subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    return p.stdout


def worktree_gate(target, result, paths):
    actual = git("-C", str(target), "diff", "--cached", "--name-only", "-z",
                 "--no-renames").decode("utf-8", errors="strict").rstrip("\x00").split("\x00")
    if actual == [""]:
        actual = []
    if sorted(actual) != sorted(paths):
        raise PolicyError("staged files do not match result list")
    for path in paths:
        output = git("-C", str(target), "ls-files", "--stage", "-z", "--", path)
        if not output:
            # Removed files have no staged index entry, and may be legitimate fixes.
            continue
        mode = output.split(b" ", 1)[0]
        if mode not in (b"100644", b"100755"):
            raise PolicyError("symlink/submodule/special file change")
    # Detect any changes added after artifact generation.
    current = git("-C", str(target), "diff", "--cached", "--binary", "--no-renames")
    if current != (result / "changes.patch").read_bytes():
        raise PolicyError("staged diff differs from submitted patch")


def main():
    try:
        result = pathlib.Path(sys.argv[1])
        paths = artifact_gate(result)
        if len(sys.argv) > 2:
            worktree_gate(pathlib.Path(sys.argv[2]), result, paths)
        print("security gate passed: %d files; credentials and protected paths checked" % len(paths))
        return 0
    except (PolicyError, OSError, ValueError, IndexError, subprocess.CalledProcessError) as err:
        print("::error::security gate blocked changes: " + str(err), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

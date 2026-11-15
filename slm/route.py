"""Needle 3 で依頼文を「どのリポジトリで何をするか」に振り分ける。

入力: 環境変数 QUERY（依頼文）、allowed-repos.txt
出力: 標準出力に JSON 1行 {"repo": ..., "task": ..., "confidence": ..., "raw": ...}
"""
import json
import os
import sys

os.environ.setdefault("NEEDLE_TELEMETRY", "0")  # 利用状況の外部送信を止める

import needle  # noqa: E402
from needle.agent import fetch as _fetch  # noqa: E402


def _pin_published_engine():
    """パッケージが指す版のエンジンが Hub に無いことがあるので、実在する最新版に合わせる。"""
    from huggingface_hub import list_repo_files
    tag = "manylinux2014_x86_64"
    found = []
    for f in list_repo_files(_fetch.ENGINE_REPOS[3]):
        if f.startswith("python/cactus_needle-") and f.endswith(tag + ".whl"):
            found.append(f.split("cactus_needle-")[1].split("-py3")[0])
    if not found:
        return
    key = lambda v: tuple(int(x) for x in v.split(".") if x.isdigit())
    if _fetch.ENGINE_VERSIONS[3] not in found:
        _fetch.ENGINE_VERSIONS[3] = max(found, key=key)
    print("engine", _fetch.ENGINE_VERSIONS[3], "available:", sorted(found, key=key)[-3:], file=sys.stderr)


_pin_published_engine()

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "..", "allowed-repos.txt"), encoding="utf-8") as f:
    repos = [line.strip() for line in f if line.strip() and not line.startswith("#")]
names = [r.split("/", 1)[1] for r in repos]

tools = [
    {
        "name": "run_opencode",
        "description": "Ask a coding agent to work on one GitHub repository. "
                       "Use when the request is about changing, fixing, reading or summarising code or files in a repository.",
        "parameters": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "enum": names,
                         "description": "Repository name. Known repositories: " + ", ".join(names)},
                "task": {"type": "string",
                         "description": "What the agent should do, copied from the request"},
            },
            "required": ["repo", "task"],
        },
    },
    {
        "name": "no_action",
        "description": "Use when the request does not name a repository or is not a coding task.",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
]

query = os.environ.get("QUERY", "").strip()
if not query:
    print(json.dumps({"error": "QUERY is empty"}))
    sys.exit(1)

agent = needle.Needle(tools=tools, stateless=True, auto_date=False)
res = agent.complete(query)

repo, task = None, None
for call in res.get("tool_calls") or res.get("calls") or []:
    name = call.get("name") or call.get("function", {}).get("name")
    args = call.get("arguments") or call.get("args") or call.get("function", {}).get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    if name == "run_opencode" and args.get("repo") in names:
        repo, task = "gentaron/" + args["repo"], args.get("task") or query
        break

print(json.dumps({"repo": repo, "task": task, "confidence": res.get("confidence"), "raw": res},
                 ensure_ascii=False))

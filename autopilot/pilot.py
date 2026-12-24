#!/usr/bin/env python3
"""自走アップデートの本体（標準ライブラリのみ）。Claude などの有料 AI は使わない。

  pilot.py plan    TARGET OUT               次にやる作業を1つ決める（AI 不使用）
  pilot.py propose TARGET OUT external|local  無料 API か CPU のローカルモデルに変更案を書かせる
  pilot.py verify  TARGET OUT               ネットワークなしのコンテナで「直った証拠」を確かめる
  pilot.py publish TARGET OUT               PR を作り、結果を記録する

AI は変更案を書くだけ。通すかどうかはコードが決める:
  1. 触ってよい場所だけか（既存テスト・CI・依存定義・安全装置は不可）
  2. 新しいテストが、変更前のコードで失敗し、変更後のコードで通るか
  3. 既存のテストが全部通り、テストの件数が減っていないか
"""
import base64
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "bin"))
import security_gate as gate  # noqa: E402

CONFIG = ".autopilot.json"
MAX_EDITS, MAX_CHANGED_LINES, MERGE_LINES = 6, 300, 80
MAX_ATTEMPTS, MAX_OPEN = 2, 3
# Groq 無料枠は 1 分 8,000 トークン。入力と出力の合計をこの中に収める
PROMPT_TOKENS, REQUEST_TOKENS, MAX_ANSWER_TOKENS, LOCAL_ANSWER_TOKENS = 4600, 7600, 4000, 3500
LOCAL_URL = "http://127.0.0.1:8082/v1/chat/completions"
ALWAYS_DENY = (
    CONFIG, "autopilot/*", "security/*", ".circleci/*", "SECURITY.md", "AGENTS.md", "CLAUDE.md",
    "*conftest.py", "*sitecustomize.py", "*pyproject.toml", "*setup.py", "*setup.cfg", "*pytest.ini", "*tox.ini",
    "*requirements*.txt", "*package.json", "*package-lock.json", "*vercel.json", "*Dockerfile*",
)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["plan", "summary", "edits", "test"],
    "properties": {
        "plan": {"type": "string"},
        "summary": {"type": "string"},
        "edits": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["path", "find", "replace"],
            "properties": {k: {"type": "string"} for k in ("path", "find", "replace")}}},
        "test": {"type": "string"}},
}


class Reject(Exception):
    """変更案を通さない理由。次の回の AI にそのまま渡す。"""


class Unneeded(Reject):
    """AI が「直すところはない」と答えた。"""


# ---------------------------------------------------------------- 共通

def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")


def emit(**values):
    """GitHub Actions の step output。改行を含む値は渡さない。"""
    target = os.environ.get("GITHUB_OUTPUT")
    for key, value in values.items():
        line = "%s=%s" % (key, str(value).replace("\n", " "))
        print(line)
        if target:
            with open(target, "a", encoding="utf-8") as f:
                f.write(line + "\n")


def show(text):
    """AI が書いた文をログに出す。行頭に印を付け、Actions への命令（::…）として読まれないようにする。"""
    print("\n".join("| " + line for line in text.splitlines()))


def git(target, *args, data=None):
    p = subprocess.run(["git", "-C", str(target), *args], input=data, capture_output=True)
    if p.returncode:
        raise Reject("git %s: %s" % (args[0], p.stderr.decode(errors="replace")[-400:]))
    return p.stdout


def load_config(target):
    cfg = read_json(Path(target) / CONFIG)
    if not isinstance(cfg, dict) or not all(isinstance(cfg.get(k), str) for k in ("image", "test", "new_test")):
        raise SystemExit("%s に image / test / new_test が必要です" % CONFIG)
    if not re.fullmatch(r"[a-z0-9./-]+:[A-Za-z0-9._-]+(@sha256:[0-9a-f]{64})?", cfg["image"]):
        raise SystemExit("image が不正です")
    return cfg


def matches(path, patterns):
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def is_test(path, cfg):
    return matches(path, cfg.get("tests", ["*test_*.py", "*.test.js", "*.test.mjs"]))


def tracked(target):
    return git(target, "ls-files", "-z").decode().rstrip("\0").split("\0")


def tokens(text):
    """粗いトークン見積もり。日本語は1文字1トークンとして多めに数える。"""
    wide = sum(ord(c) > 127 for c in text)
    return (len(text) - wide) // 3 + wide + 1


# ---------------------------------------------------------------- GitHub

def api(path, method="GET", body=None, raw=False):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "autopilot",
               "X-GitHub-Api-Version": "2022-11-28"}
    request = urllib.request.Request("https://api.github.com/" + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    # ログの取得先は別ホストへ転送される。転送先にトークンを渡さない
    request.add_unredirected_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urllib.request.urlopen(request, timeout=30) as r:
        data = r.read()
    return data.decode("utf-8", "replace") if raw else json.loads(data or b"null")


def ledger(repo):
    """記録用 Issue。GitHub Actions 自身が作ったものだけを信用する。"""
    rows = api("repos/%s/issues?state=open&labels=autopilot-log&creator=%s&per_page=5"
               % (repo, urllib.parse.quote("github-actions[bot]")))
    for row in rows:
        m = re.search(r"```json\n(.*?)\n```", row.get("body") or "", re.S)
        if m:
            return row["number"], json.loads(m.group(1))
    return None, {}


ERROR = re.compile(r"Error|Exception|FAIL|failed|失敗|not ok|exit code", re.I)
STAMP = re.compile(r"^\S*\d{4}-\d\d-\d\dT[\d:.]+Z ?")


def error_excerpt(log, limit=2600):
    """ログから、エラーの周りだけを取り出す（命令の表示行は除く）。"""
    lines = [STAMP.sub("", x) for x in log.splitlines()]
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", x) for x in lines if "\x1b[36;1m" not in x]
    hits = [i for i, x in enumerate(lines) if "Traceback" in x or ERROR.search(x)]
    # Traceback があればそれを、なければ最後のエラーを使う
    traces = [i for i in hits if "Traceback" in lines[i]]
    if not hits:
        return ""
    at = traces[-1] if traces else hits[-1]
    return "\n".join(lines[max(0, at - (3 if traces else 25)):at + 28])[:limit]


def mentioned(text, files):
    """文章に出てくるリポジトリ内のファイルを、出てきた行番号つきで返す。"""
    found = {}
    for m in re.finditer(r"([\w./-]+\.(?:py|js|mjs|ts|sh|json|md))(?:\", line |:)?(\d+)?", text):
        for f in files:
            if m.group(1) == f or m.group(1).endswith("/" + f):
                found.setdefault(f, set()).update({int(m.group(2))} if m.group(2) else set())
    return {k: sorted(v) for k, v in found.items()}


def touched_since(repo, sha, branch):
    """その時点から今までに変わったファイル。"""
    diff = api("repos/%s/compare/%s...%s" % (repo, sha, urllib.parse.quote(branch, safe="")))
    return {f["filename"] for f in diff.get("files", [])}


def heal_tasks(repo, branch, files, cfg):
    seen = set()
    runs = api("repos/%s/actions/runs?branch=%s&status=completed&per_page=60" % (repo, urllib.parse.quote(branch)))
    for run in runs["workflow_runs"]:
        name = PurePosixPath(run["path"].split("@")[0]).stem
        if name in seen or run["event"] not in ("push", "schedule", "workflow_dispatch"):
            continue
        seen.add(name)  # ワークフローごとに最新の1回だけを見る
        if run["conclusion"] != "failure" or name.startswith("autopilot") or name in cfg.get("heal_ignore", []):
            continue
        for job in api("repos/%s/actions/runs/%d/jobs?per_page=50" % (repo, run["id"]))["jobs"]:
            if job["conclusion"] != "failure":
                continue
            text = error_excerpt(api("repos/%s/actions/jobs/%d/logs" % (repo, job["id"]), raw=True))
            focus = {f: n for f, n in mentioned(text, files).items() if editable(f, cfg)}
            if not focus:
                continue  # 通信障害など、コードでは直せない失敗
            if touched_since(repo, run["head_sha"], branch) & set(focus):
                continue  # 失敗した後に、もう手が入っている。次の実行結果を待つ
            sig = hashlib.sha256(re.sub(r"\d+", "", text).encode()).hexdigest()[:8]
            yield {"id": "heal-%s-%s" % (slug(name), sig), "kind": "heal", "title": "CI「%s」の失敗を直す" % name,
                   "text": "このCIが失敗している。原因を直す。\nログ:\n" + text, "focus": focus}


def issue_tasks(repo, files, cfg):
    owner = repo.split("/")[0]
    for row in api("repos/%s/issues?state=open&labels=autopilot&sort=created&direction=asc&per_page=20" % repo):
        # 公開リポジトリでは誰でも Issue を書ける。持ち主が書いたものだけを作業にする
        if "pull_request" in row or row["user"]["login"] != owner:
            continue
        text = (row["title"] + "\n" + (row.get("body") or ""))[:3000]
        yield {"id": "issue-%d" % row["number"], "kind": "issue", "issue": row["number"],
               "title": row["title"][:80], "text": text, "focus": focus_for(text, files, cfg)}


def focus_for(text, files, cfg):
    direct = {f: n for f, n in mentioned(text, files).items() if editable(f, cfg)}
    if direct:
        return direct
    words = set(re.findall(r"[a-z]{3,}", text.lower()))
    scored = sorted(((len(words & set(re.findall(r"[a-z]{3,}", f.lower()))), f)
                     for f in files if editable(f, cfg)), reverse=True)
    return {f: [] for s, f in scored[:2] if s}


def goal_tasks(files, cfg):
    for g in cfg.get("goals", []):
        focus = {f: [] for f in g.get("files", []) if f in files} or focus_for(g["text"], files, cfg)
        yield {"id": "goal-" + slug(g["id"]), "kind": "goal", "title": g["text"][:80], "text": g["text"], "focus": focus}


def explore_tasks(target, files, cfg):
    """直すものがない夜は、1ファイルずつ点検する。中身が変わるまで同じファイルは見ない。"""
    pool = [f for f in files if matches(f, cfg.get("explore", [])) and editable(f, cfg)
            and (Path(target) / f).stat().st_size > 400]
    if pool:
        turn = int(time.time() // 86400) % len(pool)
        for f in pool[turn:] + pool[:turn]:
            blob = git(target, "rev-parse", "HEAD:" + f).decode().strip()[:8]
            yield {"id": "explore-%s-%s" % (slug(f), blob), "kind": "explore", "title": "%s の点検" % f,
                   "text": "%s を読み、実際に誤動作する入力を1つ見つけて最小限に直す。"
                           "確かな不具合がなければ edits を空にする。見た目や書き方だけの変更はしない。" % f,
                   "focus": {f: []}}


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "x"


def pick(tasks, state, has_pr):
    for t in tasks:
        limit = 1 if t["kind"] == "explore" else MAX_ATTEMPTS
        if t["focus"] and state.get(t["id"], {}).get("n", 0) < limit and not has_pr(t["id"]):
            return t
    return None


def plan(target, out):
    repo, branch = os.environ["REPO"], os.environ["BRANCH"]
    cfg, files = load_config(target), tracked(target)
    owner = repo.split("/")[0]
    pulls = api("repos/%s/pulls?state=open&per_page=100" % repo)
    waiting = sum(p["head"]["ref"].startswith("autopilot/") for p in pulls)
    if waiting >= MAX_OPEN:
        emit(found="false", reason="確認待ちの PR が %d 件あるので休み" % waiting)
        return

    def has_pr(task_id):
        return bool(api("repos/%s/pulls?state=all&head=%s:autopilot/%s" % (repo, owner, task_id)))

    def tasks():
        yield from heal_tasks(repo, branch, files, cfg)
        yield from issue_tasks(repo, files, cfg)
        yield from goal_tasks(files, cfg)
        yield from explore_tasks(target, files, cfg)

    task = pick(tasks(), ledger(repo)[1], has_pr)
    if not task:
        emit(found="false", reason="やることなし")
        return
    task["base"] = git(target, "rev-parse", "HEAD").decode().strip()
    gate.check_material(json.dumps(task))  # ログに鍵が混ざっていたら止める
    write_json(Path(out) / "task.json", task)
    emit(found="true", task=task["id"], base=task["base"],
         public=str(api("repos/" + repo)["private"] is False).lower())


# ---------------------------------------------------------------- 変更案

def editable(path, cfg):
    try:
        gate.check_path(path)
    except gate.PolicyError:
        return False
    return (not is_test(path, cfg) and matches(path, cfg.get("paths", ["*"]))
            and not matches(path, ALWAYS_DENY) and not matches(path, cfg.get("deny", [])))


def excerpt(text, lines, budget):
    """長いファイルは、注目行の周りと先頭だけを見せる。"""
    if tokens(text) <= budget:
        return text
    rows = text.splitlines()
    keep, order = set(), []
    for radius in range(0, len(rows)):
        order += [n - 1 + d for n in (lines or [1]) for d in {radius, -radius}]
        if radius < 40:
            order.append(radius)
    spent = 0
    for i in order:
        if 0 <= i < len(rows) and i not in keep:
            spent += tokens(rows[i])
            if spent > budget:
                break
            keep.add(i)
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append("…（省略）…")
        out.append(rows[i])
        last = i
    return "\n".join(out)


def sample_test(target, focus, cfg):
    files = [f for f in tracked(target) if is_test(f, cfg)]
    stems = [PurePosixPath(f).stem for f in focus]
    files.sort(key=lambda f: (not any(s in f for s in stems),
                              not any(PurePosixPath(f).parent == PurePosixPath(x).parent for x in focus), f))
    if not files:
        return ""
    return "既存テストの書き方の例（%s）:\n%s" % (
        files[0], excerpt((Path(target) / files[0]).read_text(encoding="utf-8"), [], 450))


def load_hint(focus):
    """import 文では読めない名前（ハイフン入り）の Python ファイルの読み込み方。"""
    odd = [f for f in focus if f.endswith(".py") and not PurePosixPath(f).stem.isidentifier()]
    return odd and (
        "%s は名前にハイフンがあり import 文では読めない。テストではこう読み込む:\n"
        "import importlib.util\n"
        "spec = importlib.util.spec_from_file_location(\"target\", \"%s\")\n"
        "target = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(target)" % (odd[0], odd[0]))


def build_prompt(target, task, cfg, feedback):
    fixed = [
        "あなたは慎重なソフトウェア技術者。次の作業を、最小限の変更で行う。",
        "作業:\n" + task["text"],
        "答えは JSON だけ: {\"plan\": 原因と直し方。例の入力を新しいコードで1行ずつたどって結果を確かめる（500字まで）, \"summary\": 日本語で何をなぜ変えたか, \"edits\": [{\"path\", \"find\", \"replace\"}], "
        "\"test\": 新しいテストファイルの全文}",
        "決まり:\n"
        "- find は元のファイルの連続した部分をそのまま写す。ファイル内で1か所だけに一致する長さにする。新規ファイルは find を空にする\n"
        "- test は、変更前のコードでは失敗し、変更後は通るテスト。置き場所は %s。通信しない\n"
        "- test で確かめるのは、作業に書かれた例と、直した不具合そのものだけ。推測で難しい例を足さない\n"
        "- 考えた過程はコードのコメントに書かない。plan に書く\n"
        "- 既存テスト、CI、依存の追加、安全装置は変えない。検査を弱めて通さない\n"
        "- 直せない、直すべきでないなら edits を空にして理由を summary に書く"
        % new_test_path(task, cfg),
        load_hint(task["focus"]),
        sample_test(target, task["focus"], cfg),
    ]
    if feedback:
        fixed.append("前回の案は通らなかった。同じ間違いを避ける。理由:\n" + feedback[:2600])
    room = PROMPT_TOKENS - sum(map(tokens, fixed))
    each = max(300, room // max(1, len(task["focus"])))
    shown = ["ファイル %s:\n<<<\n%s\n>>>" % (f, excerpt((Path(target) / f).read_text(encoding="utf-8"), n, each))
             for f, n in list(task["focus"].items())[:4]]
    return "\n\n".join(x for x in fixed[:2] + shown + fixed[2:] if x)


def new_test_path(task, cfg):
    first = next(iter(task["focus"]))
    return cfg["new_test"].format(dir=str(PurePosixPath(first).parent), slug=slug(task["id"]).replace("-", "_"))


def parse_answer(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    try:
        value = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        raise Reject("答えが JSON ではない") from None
    if (not isinstance(value, dict) or not isinstance(value.get("edits"), list)
            or not all(isinstance(value.get(k), str) for k in ("summary", "test"))
            or not all(isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("path", "find", "replace"))
                       for e in value["edits"])):
        raise Reject("JSON の形が違う（summary / edits / test）")
    return value


def apply_answer(target, answer, task, cfg):
    """検査しながら作業ツリーに反映する。1つでも違反があれば全体を通さない。"""
    if not answer["edits"]:
        raise Unneeded("変更不要と判断: " + answer["summary"][:300])
    # 新しいテストを edits に書くモデルもある。test 欄が空ならそれを使い、あれば test 欄を優先する
    test = new_test_path(task, cfg)
    extra = [e for e in answer["edits"] if e["path"] == test]
    edits = [e for e in answer["edits"] if e["path"] != test]
    test_body = answer["test"] if answer["test"].strip() or not extra else extra[0]["replace"]
    if len(edits) > MAX_EDITS:
        raise Reject("変更箇所が多すぎる")
    target = Path(target).resolve()
    known, staged = set(tracked(target)), {}
    for e in edits:
        path = e["path"]
        if not editable(path, cfg):
            raise Reject("触ってはいけない場所: " + path[:120])
        file = target / path
        if file.is_symlink() or target not in file.resolve().parents:
            raise Reject("リポジトリの外を指している: " + path[:120])
        if path not in known:
            if e["find"] or path in staged:
                raise Reject("存在しないファイル: " + path[:120])
            staged[path] = e["replace"]
            continue
        old = staged.get(path, file.read_text(encoding="utf-8"))
        if not e["find"] or old.count(e["find"]) != 1:
            raise Reject("%s の find が %d か所に一致（1か所だけにする）: %s"
                         % (path, old.count(e["find"]) if e["find"] else 0, e["find"][:200]))
        staged[path] = old.replace(e["find"], e["replace"])
    if not test_body.strip() or test in known:
        raise Reject("新しいテストがない")
    staged[test] = test_body.rstrip() + "\n"
    for path, text in staged.items():
        if path.endswith(".py"):
            try:
                compile(text, path, "exec", dont_inherit=True)  # 文法だけを見る。実行はしない
            except (SyntaxError, ValueError) as e:
                raise Reject("%s の文法が壊れる: %s（%s 行目）" % (path, e, getattr(e, "lineno", "?"))) from None
    for path, text in staged.items():
        (target / path).parent.mkdir(parents=True, exist_ok=True)
        (target / path).write_text(text, encoding="utf-8")
    git(target, "add", "-A", "--", *staged)
    return test


def export(target, out):
    out = Path(out)
    patch = git(target, "diff", "--cached", "--binary", "--no-renames")
    names = git(target, "diff", "--cached", "--name-only", "--no-renames").decode()
    if not patch:
        raise Reject("変更がない")
    (out / "changes.patch").write_bytes(patch)
    (out / "files.txt").write_text(names, encoding="utf-8")


def check_patch(out, cfg, task):
    """パッチだけを見て、もう一度すべての決まりを確かめる（verify と publish の両方で使う）。"""
    paths = gate.artifact_gate(Path(out))
    test = new_test_path(task, cfg)
    for path in paths:
        if path != test and not editable(path, cfg):
            raise Reject("触ってはいけない場所: " + path[:120])
    if test not in paths or len(paths) < 2:
        raise Reject("コードの変更と新しいテストの両方が必要")
    body = (Path(out) / "changes.patch").read_text(encoding="utf-8")
    changed = sum(1 for x in body.splitlines() if re.match(r"[+-](?![+-]{2} )", x))
    if changed > MAX_CHANGED_LINES:
        raise Reject("変更が大きすぎる（%d 行）" % changed)
    return paths, test, changed


def chat(url, key, body):
    headers = {"Content-Type": "application/json", "User-Agent": "autopilot"}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=90 if key else 2400) as r:
        return json.load(r)


def candidates(where, round_no):
    """回ごとに先頭のモデルを変える。同じモデルに同じ間違いを繰り返させない。"""
    if where == "local":
        return [("local", {"model": "local", "extra": {
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "patch", "schema": SCHEMA}}}}, LOCAL_URL, None)]
    table = read_json(HERE / "providers.json")
    rows = []
    for name, url, env in (("groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
                           ("openrouter", "https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY")):
        if os.environ.get(env):
            rows += [(name, m, url, os.environ[env]) for m in table[name]]
    shift = round_no % len(rows) if rows else 0
    return rows[shift:] + rows[:shift]


def error_code(error):
    """エラーの種類だけを取り出す（本文には送った内容が入ることがあるので出さない）。"""
    try:
        return re.sub(r"[^\w-]", "", str(json.load(error)["error"]["code"]))[:60]
    except Exception:
        return ""


def ask(where, prompt, round_no, send=chat):
    """使えるモデルから答えを1つもらう。→ (答え, モデル名)。どれも使えなければ (None, 理由)。"""
    reason = "モデルから使える答えが返らなかった"
    for provider, m, url, key in candidates(where, round_no):
        label = "%s:%s" % (provider, m["model"])
        body = {"model": m["model"], "messages": [{"role": "user", "content": prompt}], "temperature": 0.2,
                "max_completion_tokens" if provider == "groq" else "max_tokens":
                LOCAL_ANSWER_TOKENS if provider == "local" else min(MAX_ANSWER_TOKENS, REQUEST_TOKENS - tokens(prompt)), **m["extra"]}
        if provider != "local":
            # gpt-oss は、決めた形の JSON 以外を書けないようにできる（Groq の strict モード）
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "patch", "strict": True, "schema": SCHEMA}} if "gpt-oss" in label else {"type": "json_object"}
        try:
            d = send(url, key, body)
            if provider == "openrouter" and d["usage"]["cost"] != 0:
                raise SystemExit("OpenRouter が費用を報告したので停止")
            if d["choices"][0].get("finish_reason") == "length":
                raise Reject("答えが長すぎて途中で切れた。変更もテストも短くする")
            answer = parse_answer(d["choices"][0]["message"]["content"])
            print("model: %s" % label)
            return answer, label
        except urllib.error.HTTPError as e:
            print("%s: HTTP %d %s" % (label, e.code, error_code(e)))
        except (Reject, KeyError, IndexError, TypeError, ValueError, OSError) as e:
            print("%s: %s" % (label, e if isinstance(e, Reject) else type(e).__name__))
            if isinstance(e, Reject):
                reason = str(e)
    return None, reason


def code_part(out, test):
    """案のうちコードの部分。テストは長いので除く。"""
    parts = re.split(r"(?=^diff --git )", (Path(out) / "changes.patch").read_text(encoding="utf-8"), flags=re.M)
    return "".join(x for x in parts if x and " b/%s\n" % test not in x)[:1200]


def write_feedback(out, reason, test=None):
    """次のモデルに渡す文。落ちた理由と、コンテナで落ちた案のコード。"""
    text = str(reason)[:2500 if "落ちた案" in str(reason) else 1300]
    if test and (Path(out) / "changes.patch").is_file():
        text += "\n\n落ちた案のコード:\n" + code_part(out, test)
    (Path(out) / "feedback.txt").write_text(text, encoding="utf-8")


def propose(target, out, where):
    out, cfg = Path(out), load_config(target)
    task, saved = read_json(out / "task.json"), out / "feedback.txt"
    round_no = int(os.environ.get("ROUND", "1"))
    # 書式の間違いなど、動かす前に分かる失敗は、その場で次のモデルに直させる。遅い CPU では1回だけ
    for attempt in range(3 if where == "external" else 1):
        feedback = saved.read_text(encoding="utf-8") if saved.is_file() else ""
        answer, model = ask(where, build_prompt(target, task, cfg, feedback), round_no - 1 + attempt)
        if answer is None:
            # 外部が全滅なら、呼び出し側がローカルモデルに切り替える
            if where == "local":
                write_feedback(out, (feedback + "\n" + model).strip())
            emit(answered="false", state="no-answer")
            return
        try:
            apply_answer(target, answer, task, cfg)
            export(target, out)
            write_json(out / "meta.json", {"model": model, "summary": answer["summary"][:1500], "round": round_no})
            check_patch(out, cfg, task)
            gate.check_material(answer["summary"])
            if code_part(out, new_test_path(task, cfg)) in feedback:
                raise Reject("前に落ちた案と同じ。別の直し方にする。\n" + feedback)
            show(answer["summary"] + "\n\n" + (out / "changes.patch").read_text(encoding="utf-8"))
            emit(answered="true", state="ok")
            return
        except (Reject, gate.PolicyError) as e:
            show("不採用: %s" % e)
            write_feedback(out, e)
            (out / "changes.patch").unlink(missing_ok=True)
            git(target, "reset", "-q", "--hard")
            # 点検で「問題なし」なら終わり。頼まれた作業や CI の失敗なら、別のモデルにも聞く
            if isinstance(e, Unneeded) and task["kind"] == "explore":
                emit(answered="true", state="none")
                return
    emit(answered="true", state="rejected")


# ---------------------------------------------------------------- 証拠

COUNTS = (re.compile(r"^Ran (\d+) tests? in", re.M), re.compile(r"\b(\d+) passed\b"), re.compile(r"^(?:#|ℹ) pass (\d+)", re.M))


def count_tests(output):
    for rx in COUNTS:
        found = rx.findall(output)
        if found:
            return sum(map(int, found))
    return None


def docker(*args, timeout=900):
    return subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", timeout=timeout)


def prepare_image(target, cfg):
    """依存は、変更前のコードだけを使って、ここで一度だけ入れる。"""
    name = "autopilot-env"
    docker("rm", "-f", name)
    p = docker("run", "--name", name, "-v", "%s:/w" % Path(target).resolve(), "-w", "/w", cfg["image"],
               "sh", "-c", cfg.get("setup") or "true")
    if p.returncode:
        raise SystemExit("準備に失敗: " + (p.stdout + p.stderr)[-1500:])
    if docker("commit", name, name + ":ready").returncode:
        raise SystemExit("準備したコンテナを保存できない")
    docker("rm", "-f", name)
    return name + ":ready"


def run_suite(target, cfg, image):
    """AI が書いたコードを動かす唯一の場所。通信なし・権限なし・鍵なし。.git を除いた使い捨ての写しだけを渡す。"""
    name = "autopilot-test"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        shutil.copytree(target, tmp + "/w", symlinks=True, ignore=shutil.ignore_patterns(".git"))
        try:
            p = docker("run", "--rm", "--name", name, "--network", "none", "--cap-drop", "ALL",
                       "--security-opt", "no-new-privileges", "--pids-limit", "512", "--memory", "4g",
                       "--user", "%d:%d" % (os.getuid(), os.getgid()), "-e", "HOME=/tmp",
                       *(x for k in ("AUTHOR", "COMMITTER") for x in (
                           "-e", "GIT_%s_NAME=test" % k, "-e", "GIT_%s_EMAIL=test@example.invalid" % k)),
                       "-v", tmp + "/w:/w", "-w", "/w", image, "sh", "-c", cfg["test"])
        except subprocess.TimeoutExpired:
            docker("rm", "-f", name)
            return False, None, "テストが時間切れ"
    text = p.stdout + p.stderr
    return p.returncode == 0, count_tests(text), text


def prove(suite, before, with_test, after):
    """3通りのコードで同じテストを走らせ、直った証拠があるかを判定する。

    before    : 変更前
    with_test : 変更前 + 新しいテストだけ
    after     : 変更後 + 新しいテスト
    """
    ok0, n0, _ = suite(before)
    proof = "もともと失敗していたテストが通るようになった"
    if ok0:
        if n0 is None:
            raise Reject("テストの件数を読めない")
        if suite(with_test)[0]:
            raise Reject("新しいテストが変更前のコードでも通る。直した内容を確かめるテストになっていない")
        proof = "新しいテストは変更前のコードで失敗し、変更後は通る"
    ok1, n1, log = suite(after)
    if not ok1:
        raise Reject("変更後のテストが失敗:\n" + (error_excerpt(log, 1500) or log[-1500:]))
    if n1 is None or n1 <= (n0 or 0):
        raise Reject("テストの件数が増えていない（%s → %s）" % (n0, n1))
    return {"proof": proof, "tests_before": n0, "tests_after": n1}


def verify(target, out):
    target, out = Path(target), Path(out)
    cfg, task = load_config(target), read_json(out / "task.json")
    try:
        _, test, changed = check_patch(out, cfg, task)
        patch = (out / "changes.patch").read_bytes()
        image = prepare_image(target, cfg)
        steps = {
            "before": lambda: None,
            "with_test": lambda: git(target, "apply", "--include=" + test, "-", data=patch),
            "after": lambda: git(target, "apply", "--exclude=" + test, "-", data=patch),
        }

        def suite(stage):
            if stage == "after" and not (target / test).exists():
                steps["with_test"]()
            steps[stage]()
            result = run_suite(target, cfg, image)
            print("%s: %s（%s 件）" % (stage, "合格" if result[0] else "失敗", result[1]))
            return result

        evidence = prove(suite, "before", "with_test", "after")
    except (Reject, gate.PolicyError) as e:
        show("証拠なし: %s" % e)
        write_feedback(out, e, new_test_path(task, cfg))
        emit(ok="false")
        return
    evidence["changed_lines"] = changed
    write_json(out / "evidence.json", evidence)
    emit(ok="true", sha=hashlib.sha256(patch).hexdigest())


# ---------------------------------------------------------------- PR

def commit_files(target, repo, task, paths, message):
    """Git データ API で枝を作る（トークンを git に渡さない）。"""
    base = task["base"]
    tree = []
    for path in paths:
        mode = git(target, "ls-files", "-s", "--", path).split()[0].decode()
        blob = api("repos/%s/git/blobs" % repo, "POST",
                   {"encoding": "base64", "content": base64.b64encode((Path(target) / path).read_bytes()).decode()})
        tree.append({"path": path, "mode": mode, "type": "blob", "sha": blob["sha"]})
    parent = api("repos/%s/git/commits/%s" % (repo, base))
    made = api("repos/%s/git/trees" % repo, "POST", {"base_tree": parent["tree"]["sha"], "tree": tree})
    commit = api("repos/%s/git/commits" % repo, "POST", {"message": message, "tree": made["sha"], "parents": [base]})
    api("repos/%s/git/refs" % repo, "POST", {"ref": "refs/heads/autopilot/" + task["id"], "sha": commit["sha"]})
    return commit["sha"]


def record(repo, task, result):
    number, state = ledger(repo)
    old = state.get(task["id"], {})
    state[task["id"]] = {"n": old.get("n", 0) + 1, "at": time.strftime("%Y-%m-%d"), "result": result[:200]}
    state = dict(sorted(state.items(), key=lambda kv: kv[1]["at"])[-150:])
    rows = "\n".join("- %s `%s` — %s" % (v["at"], k, v["result"]) for k, v in reversed(list(state.items())[-20:]))
    body = "自走アップデートの記録です。同じ作業は%d回までしか試しません。\n\n%s\n\n```json\n%s\n```\n" % (
        MAX_ATTEMPTS, rows, json.dumps(state, ensure_ascii=False))
    if number:
        api("repos/%s/issues/%d" % (repo, number), "PATCH", {"body": body})
    else:
        api("repos/%s/issues" % repo, "POST", {"title": "🤖 自走アップデートの記録", "body": body, "labels": ["autopilot-log"]})


def plain(text):
    """モデルの文章から @通知 と記録欄を壊す文字を外す。"""
    return re.sub(r"[`\s]+", " ", text).replace("@", "＠").strip()


def may_merge(evidence, risk, enabled):
    return enabled and evidence["changed_lines"] <= MERGE_LINES and risk < 0.3


def publish(target, out):
    target, out = Path(target), Path(out)
    repo, dry = os.environ["REPO"], os.environ.get("DRY_RUN") == "true"
    task, cfg = read_json(out / "task.json"), load_config(target)
    risk = float(os.environ.get("RISK") or 1)
    if os.environ.get("PROVEN") != "true" or not risk < 0.3:
        reason = "証拠を作れなかった" if os.environ.get("PROVEN") != "true" else "危険判定で停止（%.2f）" % risk
        why = (out / "feedback.txt").read_text(encoding="utf-8")[:160] if (out / "feedback.txt").is_file() else ""
        result = plain(why if why.startswith("変更不要") else reason + " " + why)
        if not dry:
            record(repo, task, result)
        emit(result=result)
        return
    patch = (out / "changes.patch").read_bytes()
    if hashlib.sha256(patch).hexdigest() != os.environ["PATCH_SHA"]:
        raise SystemExit("検証したパッチと違う")
    paths, _, _ = check_patch(out, cfg, task)
    if git(target, "rev-parse", "HEAD").decode().strip() != task["base"]:
        raise SystemExit("検証した版と違う")
    git(target, "apply", "--index", "-", data=patch)
    meta, evidence = read_json(out / "meta.json"), read_json(out / "evidence.json")
    title = "autopilot: " + task["title"]
    body = "\n".join([
        plain(meta["summary"]), "", "## 証拠", "- " + evidence["proof"],
        "- テスト: %s 件 → %s 件、すべて合格（通信なしのコンテナ）" % (evidence["tests_before"], evidence["tests_after"]),
        "- 危険度（CPU の d1-2B）: %d%%" % round(risk * 100),
        "- 書いたモデル: `%s`（%d 回目の案）" % (meta["model"], meta["round"]), "",
        "作業: `%s`%s" % (task["id"], " / Closes #%d" % task["issue"] if task.get("issue") else ""),
        "[実行ログ](%s)" % os.environ.get("RUN_URL", ""), "",
        "この PR では通常の CI が自動で始まりません。上の証拠は PR を作る前に取ったものです。"])
    if dry:
        emit(result="試運転: " + title)
        show(body + "\n\n" + patch.decode(errors="replace"))
        return
    sha = commit_files(target, repo, task, paths, title + "\n\n" + evidence["proof"])
    branch = "autopilot/" + task["id"]
    try:
        pr = api("repos/%s/pulls" % repo, "POST", {"title": title, "head": branch, "base": os.environ["BRANCH"], "body": body})
    except urllib.error.HTTPError as e:
        # 「Actions に PR の作成を許可」が切ってあると 403 になる。成果は枝に残す
        url = "https://github.com/%s/compare/%s?expand=1" % (repo, branch)
        record(repo, task, "枝はできたが PR を作れない（HTTP %d）%s" % (e.code, url))
        emit(result="PR を作れない。枝: " + url)
        return
    result = "PR %s" % pr["html_url"]
    if may_merge(evidence, risk, os.environ.get("AUTOMERGE") == "true"):
        api("repos/%s/pulls/%d/merge" % (repo, pr["number"]), "PUT", {"sha": sha, "merge_method": "squash"})
        result += "（自動マージ）"
    record(repo, task, result)
    emit(result=result)


def main(argv):
    command, target, out = argv[1:4]
    Path(out).mkdir(parents=True, exist_ok=True)
    {"plan": plan, "verify": verify, "publish": publish}.get(command, lambda t, o: propose(t, o, argv[4]))(target, out)


if __name__ == "__main__":
    main(sys.argv)

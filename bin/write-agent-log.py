"""対象リポジトリに「このPRで何をしたか」の記録を1件書く。あとで別のAIが読むためのもの。

モデルには書かせない。事実（出典・変更したファイル・試行の記録）はこのスクリプトが決定的に書き、
OpenCode の報告は「本人の申告（未検証）」として別の節に入れる。
  write-agent-log.py <対象リポジトリのディレクトリ> <結果ディレクトリ>
  環境変数: REPO, RUN_ID, RUN_URL, ISSUE_URL, PR_TITLE, LOG_JSON（任意。夜間スカウトの選定情報）
出力: 書いたファイルの相対パス（標準出力）
"""
import datetime
import json
import os
import re
import sys

LOG_DIR = "agent-log"
README = """# agent-log

このフォルダは、AI（agent-runner）がこのリポジトリに入れた変更の記録です。1件1ファイルで、新しいものほど日付が新しいです。

別の AI がこのリポジトリを理解するときに読むことを想定しています。各ファイルは次の形です。

- 先頭の `---` で囲まれた部分は機械向けの要約です（date, repo, kind, source_url, files, model, run_url, pr_status）
- 「やったこと」「なぜ」「出典」は、選んだ時点の計画です
- 「変更したファイル」は実際の差分から機械的に書いたもので、正確です
- 「OpenCode の報告」は作業したモデル本人の申告で、人や CI が確かめたものではありません
- pr_status は書いた時点のものです。マージされたかどうかは git の履歴で確かめてください

人が PR を見て main に入れるかどうかを決めます。自動ではマージしません。
"""


def read(path, limit=None):
    try:
        s = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""
    return s[:limit] if limit else s


def one_line(s):
    return re.sub(r"\s+", " ", s or "").strip()


def yaml_str(s):
    return json.dumps(one_line(s), ensure_ascii=False)


def main():
    target, result = sys.argv[1], sys.argv[2]
    env = os.environ
    meta = {}
    try:
        meta = json.loads(env.get("LOG_JSON") or "{}") or {}
    except ValueError:
        meta = {}
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    date = now.strftime("%Y-%m-%d")
    files = [l.strip() for l in read(os.path.join(result, "files.txt")).splitlines() if l.strip()]
    model = one_line(read(os.path.join(result, "model"))) or "-"
    answer = read(os.path.join(result, "answer.md"), 4000).strip()
    attempts = read(os.path.join(result, "attempts.txt"), 2000).strip()
    kind = "nightly-scout" if meta else "request"
    title = meta.get("title") or env.get("PR_TITLE") or "agent-runner run %s" % env.get("RUN_ID")

    os.makedirs(os.path.join(target, LOG_DIR), exist_ok=True)
    readme = os.path.join(target, LOG_DIR, "README.md")
    if not os.path.exists(readme):
        open(readme, "w", encoding="utf-8").write(README)

    rel = "%s/%s-run%s.md" % (LOG_DIR, date, env.get("RUN_ID", "0"))
    out = []
    out.append("---")
    out.append("date: %s" % now.strftime("%Y-%m-%dT%H:%M:%S+08:00"))
    out.append("repo: %s" % env.get("REPO", ""))
    out.append("kind: %s" % kind)
    out.append("title: %s" % yaml_str(title))
    if meta.get("url"):
        out.append("source_url: %s" % yaml_str(meta["url"]))
    if meta.get("source"):
        out.append("source_type: %s" % meta["source"])
    out.append("files: [%s]" % ", ".join(yaml_str(f) for f in files))
    out.append("model: %s" % model)
    out.append("run_url: %s" % env.get("RUN_URL", ""))
    if env.get("ISSUE_URL"):
        out.append("record_issue: %s" % env["ISSUE_URL"])
    out.append("pr_status: open（人の確認待ち。マージは自動ではしない）")
    out.append("---")
    out.append("")
    out.append("# %s" % one_line(title))
    out.append("")
    out.append("## やったこと")
    out.append("")
    out.append(one_line(meta.get("task")) or "（依頼文から作業。依頼の記録は record_issue を参照）")
    if meta.get("why"):
        out += ["", "## なぜ", "", one_line(meta["why"])]
    if meta.get("url"):
        out += ["", "## 出典", "", "- %s（%s）" % (one_line(meta["url"]), meta.get("source", "-"))]
    out += ["", "## 変更したファイル（実際の差分から）", ""]
    out += ["- `%s`" % f for f in files] or ["- なし"]
    out += ["", "## OpenCode の報告（本人の申告。未検証）", "", answer or "（報告なし）"]
    if attempts:
        out += ["", "## 試行の記録", "", "```", attempts, "```"]
    out.append("")
    open(os.path.join(target, rel), "w", encoding="utf-8").write("\n".join(out))
    print(rel)


if __name__ == "__main__":
    main()

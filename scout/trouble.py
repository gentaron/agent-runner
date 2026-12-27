"""困りごと係。持ち主が `trouble` ラベルを付けた Issue を、世界の新着より先に片づける。

  trouble.py issues.json owner_id   → {"picks": [...], "held": [...]} を標準出力へ

どのリポジトリの話か、危なくないかは slm/route.sh（小型モデルと言葉の決まり）が判定する。
判定が「go」のものだけを picks に入れ、残りは理由を付けて held に入れる。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAX = int(os.environ.get("SCOUT_MAX", "3"))
WHY = {"no_repo": "どのリポジトリの話か分かりませんでした。リポジトリ名を書き足してください",
       "blocked": "危ない依頼と判断しました（消す・鍵・権限・公開範囲などに触れる内容）。必要なら /run で明示してください",
       "error": "判定に失敗しました"}
PROMPT = """持ち主が実際に困っていることです。これを解決してください。

困りごと: %s

守ること:
- 最初に AGENTS.md（あれば）と README を読み、そのリポジトリの決まりと既存の作りに合わせる
- 困りごとが実際に消えるところまでやる。使われない試作や、つながっていない部品だけを足さない
- 変更は最小限にする。関係のない整理や書き換えはしない
- 完全に無料で動く形にする。有料 API、API キーの追加、GPU 前提は入れない
- .github 以下、秘密情報、既存ファイルの削除には触らない
- 困りごとを再現するテストを先に足し、直ったことをそのテストで確かめる
- 解決できないと判断したら、ファイルを一切変更せず、その理由だけを答える
- 最後に、何を変えたか・どう確かめたか・残る点を日本語で短く報告する
"""


def route(text):
    try:
        out = subprocess.run(["bash", os.path.join(HERE, "..", "slm", "route.sh")], env={**os.environ, "REQ": text},
                             capture_output=True, text=True, timeout=400, check=True).stdout
        return json.loads(out)
    except Exception:
        return {"decision": "error"}


def select(issues, owner_id, route=route, limit=MAX):
    picks, held, repos = [], [], set()
    for i in sorted(issues, key=lambda i: i["number"]):
        # ラベルは他の人も付けられることがあるので、書いた人の ID で確かめる
        if "pull_request" in i or i["user"]["id"] != owner_id:
            continue
        if len(picks) >= limit:
            break
        text = (i["title"].strip() + "\n" + (i.get("body") or "").strip()).strip()[:3000]
        r = route(text)
        if r.get("decision") != "go":
            held.append({"issue": i["number"], "reason": WHY.get(r.get("decision"), WHY["error"])})
            continue
        repo = "gentaron/" + r["repo"]
        if repo in repos:  # 同じリポジトリへの2件目は、変更がぶつかるので次の夜に回す
            continue
        repos.add(repo)
        picks.append({"issue": i["number"], "url": i["html_url"], "repo": repo,
                      "title": i["title"].strip()[:100], "prompt": PROMPT % text})
    return {"picks": picks, "held": held}


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        json.dump(select(json.load(f), int(sys.argv[2])), sys.stdout, ensure_ascii=False)

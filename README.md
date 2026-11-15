# agent-runner

OpenCode を GitHub Actions の使い捨て環境で動かすための場所。
スマホやPCの中では動かさない。毎回まっさらな環境で起動して、終わったら消える。

## 使い方

- Issue を立てて、コメントに `/oc ○○して` と書く（gentaron のコメントだけ反応する）
- または Actions タブ → opencode → Run workflow で、指示とモデルを入れて実行する
- 結果は Issue への返信か、プルリクエストで返ってくる。main への反映は人が承認してから

## 守っていること

- 非公開リポジトリ
- API キーは Actions の Secrets（`OPENCODE_API_KEY`）にだけ置く。ファイルには書かない
- 権限はこのリポジトリの中だけ（contents / pull-requests / issues）
- OpenCode のアクションはコミットを固定して使う
- 会話の共有（share）はオフ
- `opencode.json` で Web 取得と作業フォルダ外へのアクセスを禁止
- 同時に動くのは1つ、1回15分まで

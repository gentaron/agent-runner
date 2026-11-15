# agent-runner

OpenCode を GitHub Actions の使い捨て環境で動かすための場所。
スマホやPCの中では動かさない。毎回まっさらな環境で起動して、終わったら消える。

## 使い方

- Issue を立てて、コメントに `/oc ○○して` と書く（gentaron のコメントだけ反応する）
- または Actions タブ → opencode → Run workflow で、指示とモデルを入れて実行する
- 結果は Issue への返信か、プルリクエストで返ってくる。main への反映は人が承認してから

## ほかのリポジトリを動かす（ハブとして使う）

Issue に次の形でコメントする。

```
/run gentaron/VAIZ
README の誤字を直して
```

- 1行目は `/run <リポジトリ> [モデル]`。モデルを省くと opencode/big-pickle
- 2行目以降が OpenCode への指示
- 対象にできるのは `allowed-repos.txt` に書いたリポジトリだけ
- 変更があれば対象リポジトリにプルリクエストができて、この Issue に結果が返ってくる
- 対象リポジトリへの書き込みには Secrets の `TARGET_TOKEN`（細かい権限のトークン）を使う。OpenCode 本体にはこのトークンを渡さない

## 守っていること

- 非公開リポジトリ
- API キーは Actions の Secrets（`OPENCODE_API_KEY`）にだけ置く。ファイルには書かない
- 権限はこのリポジトリの中だけ（contents / pull-requests / issues）
- OpenCode のアクションはコミットを固定して使う
- 会話の共有（share）はオフ
- `opencode.json` で Web 取得と作業フォルダ外へのアクセスを禁止
- 同時に動くのは1つ、1回15分まで

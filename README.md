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

## 自由な文章で頼む（/ask）

```
/ask VAIZ のテストが落ちてるから直して
```

- 小型モデル LFM2.5-1.2B が「どのリポジトリで何をするか」を決める
- 判断専用モデル d1-2B と禁止語リストが「危ない依頼か」を判定する（危険度50%以上か禁止語ありなら止める）
- 判定結果はまずこの Issue に返ってくる。通ったものだけ OpenCode が作業して PR を作る
- モデルは公式 llama.cpp（b12393 に固定）で GitHub Actions の中だけで動く。外部の API は使わない
- 判定の精度は `slm-lab` ブランチの slm-test で確かめる（slm/testset.txt）

## 守っていること

- 非公開リポジトリ
- API キーは Actions の Secrets（`OPENCODE_API_KEY`）にだけ置く。ファイルには書かない
- 権限はこのリポジトリの中だけ（contents / pull-requests / issues）
- OpenCode のアクションはコミットを固定して使う
- 会話の共有（share）はオフ
- `opencode.json` で Web 取得と作業フォルダ外へのアクセスを禁止
- 同時に動くのは1つ、1回15分まで

## AI Hyperfleet：実測データ・厳密数学・物理QPUの研究ラボ

[research/README.md](research/README.md) に実行方法、制約、出典、スマホからの `/lab geometry` と `/lab bio` コマンドを記載。既存の `/oc` `/run` `/ask` は変更しない。実QPUの利用はActionsから明示的に承認する方式。

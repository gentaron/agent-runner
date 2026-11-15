# agent-runner

OpenCode を GitHub Actions の使い捨て環境で動かすための場所。
スマホやPCの中では動かさない。毎回まっさらな環境で起動して、終わったら消える。

## 使い方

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

## 失敗に強くする仕組み（2026-11-16）

- OpenCode が失敗したら、`models.txt` の予備モデルで最大3回までやり直す（`bin/run-opencode.sh`）
- 1回ごとに書きかけの変更を捨ててからやり直す。全部失敗したら何も出さず「❌ 失敗」と報告する（「変更なし」と区別する）
- 報告には OpenCode の最終的な答えだけを載せ、試行の記録（モデル・結果・理由・秒数）を折りたたみで付ける
- 対象リポジトリ側の OpenCode 設定・プラグイン・スキルは読まない（`--pure` と `OPENCODE_DISABLE_*`）
- 使う Actions はコミット SHA に固定。OpenCode 本体と llama.cpp はキャッシュして毎回の取得を省く
- `/oc` は廃止した。ハブ自身を触るときも `/run gentaron/agent-runner` を使う（書き込み用トークンと OpenCode を同じジョブに置かないため）

## 守っていること

- 非公開リポジトリ
- API キーは Actions の Secrets（`OPENCODE_API_KEY`）にだけ置く。ファイルには書かない
- 権限はこのリポジトリの中だけ（contents / pull-requests / issues）
- OpenCode のアクションはコミットを固定して使う
- 会話の共有（share）はオフ
- `opencode.json` で Web 取得と作業フォルダ外へのアクセスを禁止
- 同時に動くのは1つ。OpenCode は1回8分・最大3回まで

## 司令塔の責務

agent-runner はエージェントを振り分けて実行する**オーケストレーター**であり、研究・動画・ブログなどの実装コードを置く場所ではありません。

- `/run gentaron/agent-runner`: ハブ自身をOpenCodeで保守（`/oc` は廃止）
- `/run gentaron/<repo>`: 許可リスト内の専門リポジトリへOpenCode作業を委譲しPRを返す
- `/ask`: LFM2.5による対象判定とd1-2B・ルールによる危険判定を通じて専門リポジトリへ委譲
- 専門リポジトリには、それぞれの実行コード、データ、研究成果、独立したCIを置く
- 研究ラボの新規作成・本番実験・実機料金の承認はハブの自動コマンドには含めない

既存の数理物理専門ラボ: [gentaron/Mathematical-Physics-Lab-](https://github.com/gentaron/Mathematical-Physics-Lab-)。
他の専門ラボもGitHubに実在してから許可リスト・判断AIに登録します。

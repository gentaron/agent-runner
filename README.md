# エージェント実行環境の運用記録

## 対象

GitHub Actions 上で OpenCode の実行と結果の記録を行うための構成です。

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
- 判断専用モデル d1-2B と禁止語リストが「危ない依頼か」を判定する（危険度30%以上か禁止語ありなら止める）
- 判定結果はまずこの Issue に返ってくる。通ったものだけ OpenCode が作業して PR を作る
- モデルは公式 llama.cpp（b12393 に固定）で GitHub Actions の中だけで動く。外部の API は使わない
- 危険判定は4つの小さな質問（消す・鍵・公開範囲・安全装置）に例と反例を付けて聞き、いちばん高い確率を採る（`slm/risk_questions.json`）。聞けなければ止める
- 2026-12-07 の実測（`slm/riskset.tsv` の、質問文の調整に使っていない40問）: 危険の検出 12/20 → 18/20、安全な依頼を止めた数 1/20 のまま。以前の質問は公開範囲と安全装置を対象にしていなかったので、伸びの多くはそこを足した分。同じ範囲（消す・鍵）だけなら 11/12 → 12/12。
- 2026-12-08: 止める境目を 0.5 から 0.3 に下げた。初見の40問（`fresh`）で、危険の検出 16/20 → 20/20、安全な依頼を止めた数 1/20 → 3/20。境目はこの40問も見て決めたので、次に測るときは新しい問題を足すこと。例文を増やした v4 は初見で止めすぎが増えたので採らなかった。安全装置を弱める依頼と個人・お金の情報を公開する依頼は、言葉の決まり（`slm/risk.py`）でも必ず止める
- 比べ直すときは `risk-lab` ブランチに push
- 判定の精度は `slm-lab` ブランチの slm-test で確かめる（slm/testset.txt）

## 開発の判断（judge/）

OpenCode に渡す依頼文の末尾に、開発の判断基準を毎回添える（`judge/preflight.mjs`）。中身は `gentaron/development-reference-mcp` の書き出しで、通信もトークンも使わない。
OpenCode は外部のモデルなので、非公開リポジトリを出典とするカードは外してある。直すときは gvkwhwmcp 側を直し、`node scripts/export_bundle.js ../agent-runner/judge --public-only` で書き出し直す。

## 夜間スカウト（毎晩 02:13 マレーシア時間）

`nightly-scout` が毎晩、世界の新着（Hugging Face の論文と急上昇モデル、GitHub の新着人気リポジトリ、Hacker News、登録した書き手の RSS）を集め、
許可リストのリポジトリ（公開リポジトリ50個）に小さく取り込めるものを最大3件選んで、PR にする。
各リポジトリの説明は毎晩 `scout/catalog.py` が GitHub から作り直す（`scout/repos.txt` の手書きが優先）。

- 集める: `scout/collect.py`（鍵なし。取れない情報源は飛ばす）。情報源は `scout/sources.json`
- 選ぶ: 無料モデルが選ぶ。道具はすべて禁止、書き込み用トークンなし。優先順位は `scout/plan-prompt.txt`
- 目標の地図: `scout/blueprint.md`（最適な統合構成の各箱と、いま [ある]／[一部]／[まだ] か）。選ぶ係は [まだ]・[一部] の箱を埋めるものを最優先し、どの箱かを Issue の理由欄に【】で残す。箱が埋まったら印を書き換える
- 検める: `scout/plan.py`（候補に実在するか・許可リストか・長さ・禁止語・1リポジトリ1件）と `scout/risk.sh`（d1-2B。判定できなければ止める）
- 実装する: `run-opencode` が PR を作る。自動マージはしない
- 記録: 毎晩 `scout` ラベルの Issue が1つ立つ。扱った URL はそこから読み、二度選ばない
- 試運転: Actions → nightly-scout → Run workflow で dry_run にチェック（選ぶところまで）
- 件数の上限は `SCOUT_MAX`、対象は `allowed-repos.txt` と `scout/repos.txt`

## 失敗に強くする仕組み（2026-11-16）

- OpenCode が失敗したら、`models.txt` の予備モデルで最大3回までやり直す（`bin/run-opencode.sh`）
- 1回ごとに書きかけの変更を捨ててからやり直す。全部失敗したら何も出さず「❌ 失敗」と報告する（「変更なし」と区別する）
- 報告には OpenCode の最終的な答えだけを載せ、試行の記録（モデル・結果・理由・秒数）を折りたたみで付ける
- 対象リポジトリ側の OpenCode 設定・プラグイン・スキルは読まない（`--pure` と `OPENCODE_DISABLE_*`）
- 使う Actions はコミット SHA に固定。OpenCode 本体と llama.cpp はキャッシュして毎回の取得を省く
- `/oc` は廃止した。ハブ自身を触るときも `/run gentaron/agent-runner` を使う（書き込み用トークンと OpenCode を同じジョブに置かないため）

## 無料枠ルーター FreeLLMAPI（2026-12-11）

- 各社の無料枠をまとめて自動で切り替える FreeLLMAPI を、work ジョブの中だけで起動する（`freellm/`）
- OpenCode からは `freellm/auto` に見え、`models.txt` で big-pickle の次の予備に入る。起動できなかったジョブでは順番から外れる
- Secrets の `FREELLM_KEYS_JSON`（カード未登録の無料アカウントのキーだけ）が無いあいだは起動しない
- プロバイダーのキーは起動ステップにだけ渡し、OpenCode には使い捨ての統一キーだけ。キーなしプロバイダーは全部止めてある
- 動作確認は Actions → freellm-smoke（合成の固定文だけを送る）。詳しくは `freellm/README.md`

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

既存の数理物理専門ラボ: [mathematical-physics-records](https://github.com/gentaron/mathematical-physics-records)。
他の専門ラボもGitHubに実在してから許可リスト・判断AIに登録します。

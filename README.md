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
- 対象にできるのは `allowed-repos.txt` に書いたリポジトリだけ。2026-12-30 に、フォークを除く公開リポジトリ48個を全部、今の名前で入れた。改名した場合は新しい名前で頼む
- 新しく作った・改名した公開リポジトリは、夜間スカウトの記録に「まだつながっていない」と出る（`bin/unlisted.py`）。足すのは人が決める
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

## 仕事の行き先（クラウドハイブリッド）

3本の道に分ける。すべて無料枠と GitHub Actions の中で動く。

- **公開コードを直す・作る**: 無料モデル。`bin/lane.py` が GitHub に「公開」と確かめられたリポジトリだけを扱う
- **非公開・個人情報**: このハブでは動かさない。このハブは公開で、ログも成果物も誰でも読めるため。そのリポジトリの中に autopilot を入れ、CPU の小型モデルで直す（[autopilot/README.md](autopilot/README.md)）
- **仕上げと統合**: 毎月1日に `integrate` が、たまった小さな変更を1つに組み直す依頼文を Issue に立てる。Claude か ChatGPT に人が渡す

無料モデルの選び方（`bin/model_chain.py`、順番は `models.txt`）:

- 無料と分かるモデルだけを使う。有料モデルを `/run` で指定しても使わない
- 在庫が無くなったモデルは、実行のたびに公開の一覧と照らして外す
- 回数の上限は窓口ごとにまとめてかかる（2026-11-17 は `opencode/` の4モデルが同時に 429）。当たったら同じ窓口の残りを飛ばし、別の窓口（OpenRouter の無料枠）へ移る
- OpenRouter は上限価格 0 と「学習に使わせない」を付けて呼ぶ。使うには Secrets に `OPENROUTER_API_KEY` が要る。無ければ飛ばす。1日50回までなので、あくまで予備

## 困りごとを先に片づける（trouble ラベル）

Issue に「何が面倒か」をリポジトリ名入りで書いて `trouble` ラベルを付けると、その夜はそれだけを片づける。無い夜だけ、世界の新着を取り込む。

- 受け付けるのは持ち主が書いた Issue だけ。1晩に最大3件、同じリポジトリは1件
- 着手したら `trouble-doing`、止めたら理由を書いて `trouble-held` に付け替わる。もう一度頼むときは `trouble` を付け直す
- このリポジトリは公開なので、Issue に個人的なことは書かない

## 開発の判断（judge/）

OpenCode に渡す依頼文の末尾に、開発の判断基準を毎回添える（`judge/preflight.mjs`）。中身は `gentaron/development-reference-mcp` の書き出しで、通信もトークンも使わない。
OpenCode は外部のモデルなので、非公開リポジトリを出典とするカードは外してある。直すときは gvkwhwmcp 側を直し、`node scripts/export_bundle.js ../agent-runner/judge --public-only` で書き出し直す。

## 自走アップデート（autopilot/）

落ちた CI、`autopilot` ラベルの Issue、ファイルの点検から毎晩1つ選び、無料 API か CPU のモデルが直して、テストで確かめた変更だけを PR にする。ほかのリポジトリからも呼べる。詳しくは [autopilot/README.md](autopilot/README.md)。

## 夜間スカウト（毎晩 02:13 マレーシア時間）

`nightly-scout` が毎晩、世界の新着（Hugging Face の論文と急上昇モデル、GitHub の新着人気リポジトリ、Hacker News、登録した書き手の RSS）を集め、
許可リストのうち公開のリポジトリに小さく取り込めるものを最大3件選んで、PR にする。
各リポジトリの説明は毎晩 `scout/catalog.py` が GitHub から作り直す（`scout/repos.txt` の手書きが優先）。

- 集める: `scout/collect.py`（鍵なし。取れない情報源は飛ばす）。情報源は `scout/sources.json`
- 選ぶ: 無料モデルが選ぶ。道具はすべて禁止、書き込み用トークンなし。優先順位は `scout/plan-prompt.txt`
- 目標の地図: `scout/blueprint.md`（最適な統合構成の各箱と、いま [ある]／[一部]／[まだ] か）。選ぶ係は [まだ]・[一部] の箱を埋めるものを最優先し、どの箱かを Issue の理由欄に【】で残す。箱が埋まったら印を書き換える
- 検める: `scout/plan.py`（候補に実在するか・許可リストか・長さ・禁止語・1リポジトリ1件）と `scout/risk.sh`（d1-2B。判定できなければ止める）
- 実装する: `run-opencode` が PR を作る。自動マージはしない
- 記録: 毎晩 `scout` ラベルの Issue が1つ立つ。扱った URL はそこから読み、二度選ばない
- 試運転: Actions → nightly-scout → Run workflow で dry_run にチェック（選ぶところまで）
- 確認待ちの PR が2件（`SCOUT_PENDING_MAX`）たまったリポジトリと、非公開のリポジトリは選ばない。読まれない試作を増やさないため
- 件数の上限は `SCOUT_MAX`、対象は `allowed-repos.txt` と `scout/repos.txt`

## AT Protocol への写し（atproto/）

Genesis Vault の静的なページを [wisp.place](https://wisp.place) へ写す。本家は Netlify のまま。

- 行き先: `https://sites.wisp.place/<ハンドル>/genesis-vault`。中身は本人の AT Protocol アカウントに入る
- 設定: Tangled と同じ `TANGLED_HANDLE` と `TANGLED_APP_PASSWORD` を使う。追加の登録は要らない
- 毎日 04:10（マレーシア時間）に更新する。止めるときは Variable `ATPROTO_SITE` を `off` にする
- 動くのは表示だけ。閲覧数・合言葉・決済などの関数は動かない。API の宛先は本家に向け、合言葉を写しの置き場へ送らない
- 検索では本家を正とする（canonical は本家のまま）
- 上限は 1,000 個・300 MB

## Tangled への写し（tangled/）

公開リポジトリを [Tangled](https://tangled.org) へ写す。GitHub が原本で、こちらは読むだけ。

- 設定: Variable `TANGLED_HANDLE`（例 `name.bsky.social`）と Secret `TANGLED_APP_PASSWORD`（アプリパスワード。本体のパスワードは入れない）
- 使い方: Actions の `tangled-mirror` で `plan` → `one` → `all`。毎日 03:40（マレーシア時間）に自動で更新する。止めるときは Variable `TANGLED_SYNC` を `off` にする
- 流れは GitHub → Tangled の一方通行。Tangled のコードを取り込んで実行しない（書き換えられたコードに GitHub の鍵を渡さないため）
- 写さないもの: 非公開、フォーク、`tangled/hold.txt` に書いたもの
- Issue・PR・Actions・Secrets は移らない。Tangled 側を強制上書きしない
- 送信用の SSH 鍵は毎回作り、終わったら登録ごと消す。途中で落ちて残ったら Tangled の Settings → Keys から消す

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

既存の数理物理専門ラボ: [mathematical-physics-records](https://github.com/gentaron/mathematical-physics-records)。
他の専門ラボもGitHubに実在してから許可リスト・判断AIに登録します。

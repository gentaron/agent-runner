# セキュリティ運用の方針

agent-runner は GitHub Actions の使い捨てランナーで動く。モデル実行経路と権限のある公開経路を分け、その外側で検査する。

## 権限分離

- `run-opencode.yml` の `work` ジョブは読み取り専用（`contents: read`）で、`TARGET_TOKEN` を持たない。対象リポジトリも `persist-credentials: false` で取得する。
- `publish` ジョブは OpenCode を動かさず、検証済みパッチを扱う時点で書き込み用トークンを使う。権限は `contents: read` と `issues: write` に限定し、トークンは引数や URL に埋め込まない。
- `.github/` 以下を変更するパッチは PR にしない。`main` への反映は人が PR を確認してから行う。
- 外部 Action はコミット SHA に固定する。`security_policy.py` が高権限トリガー、包括的な書き込み権限、Secrets の継承、固定でない Action を検出したら失敗させる。

## AI生成パッチの検証

- `work` は変更をバイナリパッチとして成果物に出し、`security_gate.py` で検証する。ゲートは依存なし・ネットワークなし・診断出力に秘密値を出さない。
- ゲートはパス（`.git` / `.github` / `.ssh` / `.env` / 秘密ファイル）、成果物とパッチのサイズ、ファイル数、パッチの構文、ファイルモードを確認する。宣言されたファイル名は Git のパッチパーサーで再取得して照合し、作業ツリーの差分と提出パッチも一致させる。
- `publish` は成果物をダウンロードした後、トークンを使ってPRを公開する処理の前に同じゲートを再実行し、`git apply --check` でクリーンな対象に当たることを確認する。対象のチェックアウトには権限付きトークンが必要な場合がある。
- 通常のコード変更と拒否ケースは `bin/test_security_gate.py` で回帰テストする。

## 別CIによる秘密情報検査

- `security-ci.yml` はモデル実行経路の外で動き、`pull_request`、`main` への push、手動実行を対象にする。権限は `contents: read` だけで、Secrets は渡さない。
- 制御プレーンのポリシー監査、シェル構文検査、各ゲートの単体テストに加え、全 Git 履歴を固定版の gitleaks で走査し、検出値はマスクする。
- ワークフローの脅威検査は固定版の zizmor で行い、高危険度（High）以上の指摘があれば失敗させる。

## 性能維持の方針

- OpenCode、llama.cpp、判定モデルは版を固定してキャッシュし、毎回の取得を省く。
- `work` は最大3回・1回あたり480秒、各ジョブと CI にはタイムアウトを設定する。`/run` と `/ask` は共通の実行制御を持ち、夜間スカウトの実装は並列1件、1回の採用は最大3件に抑える。夜間スカウトと手動依頼は別々に実行される場合がある。
- 検証は軽量なローカル処理に留め、成果物とパッチに上限を設ける。検査に失敗した場合は停止し、通過した変更だけを公開経路に渡す。

## PRをマージする前の確認事項

- diffと依存追加を確認し、意図しない変更や不要な依存がないこと。
- `security-ci` を含む必須CIが成功していること。
- 性能の退行がないこと。
- Secretsとトークンの権限分離が保たれ、不要な権限や Secrets の継承がないこと。

## 無料でできる追加の守り（2026-11-17）

GitHub Free・非公開リポジトリという条件のまま、お金をかけずに足せるものを入れた。止められるもの（予防）と、気づけるもの（検知）を分けて書く。

### 書き込みトークンを「1リポジトリ・1時間」にする（SEC-003・予防）

`run-opencode.yml` の publish は、GitHub App が設定されていれば、その場で対象リポジトリ1個だけ・Contents と Pull requests だけ・1時間で失効するトークンを作って使う（`actions/create-github-app-token`、SHA 固定）。ジョブが終わると自動で取り消される。設定がなければ従来の `TARGET_TOKEN` に戻る。GitHub App は無料。

設定手順（1回だけ、スマホのブラウザでもできる）:

1. GitHub → Settings → Developer settings → GitHub Apps → New GitHub App。Webhook はオフ。
2. Repository permissions は Contents: Read and write、Pull requests: Read and write だけ（Metadata: Read は自動）。ほかは No access。
3. 「Only on this account」で作成し、Client ID を控え、Private key を生成してダウンロードする。
4. Install App → 許可リストのリポジトリだけを選んでインストール。
5. agent-runner の Settings → Secrets and variables → Actions で、変数 `AGENT_APP_CLIENT_ID`、Secret `AGENT_APP_PRIVATE_KEY`（pem の中身）を登録。
6. `/run` で1回動かして PR ができたら、変数 `REQUIRE_APP_TOKEN=1` を足す（長期トークンへの後戻りを禁止）。そのあと `TARGET_TOKEN` を失効させて Secret から消す。

### TARGET_TOKEN の実権限を毎週調べる（SEC-003・検知）

`token-audit.yml` が毎週、書き込みなしの API だけで、トークンの種類・有効期限・届くリポジトリ・不要な権限（secrets／webhooks／administration）の兆候・許可リスト外まで見えていないか・既定ブランチに PR を通らずに入ったコミットを調べ、Summary に出す。問題があれば失敗で知らせる。

### 自動マージは決まったルールのゲートを通す（SEC-002・SEC-009・予防）

`bin/merge_gate.py` は、モデルではなく決まったルールで「自動マージしてよいか」を決める。下書き・衝突・フォーク・CI なし・CI 失敗／未完了・高リスクのファイル（ワークフロー、認証、依存、デプロイ、課金、DB 移行、ハブの安全装置など）・危ない追加コード（新しい通信、任意コード実行、環境変数の読み出し、innerHTML）・大きすぎる変更は、すべて人に回す。可のときだけ、確認した head SHA を指定して squash マージする。マージ直前に head が動いていたら GitHub 自身が拒否する。

毎朝の自動タスクは、マージを自分で判断せず、次だけを使う。

```
GH_TOKEN=... python3 bin/merge_gate.py gentaron/<repo> <PR番号> --merge
# 終了コード 0 = マージ済み、2 = 人の確認が必要（理由は JSON の reasons）
```

### 公開リポジトリには本物のブランチ保護をかける（SEC-002・予防）

GitHub Free でも公開リポジトリのルールセットは無料。`bin/apply_rulesets.py` は許可リストの公開リポジトリに「削除禁止・強制 push 禁止・PR 経由のみ」をかける（回避できる人なし）。非公開は GitHub が拒否するので一覧に出すだけ。main に直接書く自動処理があるリポジトリは `--skip` で外す。

### 非公開の agent-runner は「検知」で補う（SEC-002・検知）

`main-guard.yml` が main への push のたびに、新しいコミットがすべてマージ済み PR に結びついているかと、強制 push でないかを確かめ、外れていれば Issue を立てる。止めることはできないので、本物の保護がほしければ次のどちらかになる（どちらもお金はかからないか、月4ドル）。

- agent-runner を公開リポジトリにする（Secrets は公開されない。許可リストとワークフローは見える）→ ルールセットが無料で使える
- GitHub Pro にする

### おとりの秘密値（SEC-014・検知）

work ジョブは毎回ちがう偽のトークン（`DEPLOY_TOKEN`）をモデル側の環境に置く。モデルが騙されて環境変数を回答やファイルに書き出したら、`security_gate.py` がその値を見つけて止める。

### 429 と認証エラーを分ける（OPS-001）

`run-opencode.sh` は失敗を auth／rate_limit／transient／timeout に分ける。認証エラーは同じ鍵なのでほかのモデルを試さずに止める。429 は指数バックオフ（15秒から倍々、上限120秒）とゆらぎを入れてから次のモデルへ。Issue の報告にも種類が出る。

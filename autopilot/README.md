# 自走アップデート（autopilot）

有料の AI を使わずに、リポジトリが自分で不具合を見つけて直し、PR を出す仕組みです。GitHub のクラウド上だけで動きます。

## 流れ

| 段階 | すること | AI |
|---|---|---|
| plan | 作業を1つ選ぶ。落ちている CI → `autopilot` ラベルの Issue → 決めておいた目標 → 1ファイルずつの点検、の順 | 使わない |
| propose | 変更案と新しいテストを書く。Groq → OpenRouter の無料枠 → CPU の Qwen3.5（公開リポジトリは 9B、非公開は機械が小さいので 4B）の順に試す | 無料 API か CPU |
| verify | 新しいテストが変更前のコードで失敗し、変更後は通ることを確かめる。既存のテストも全部通す | 使わない |
| judge | 変更の説明を読んで危険度を出す。0.3 以上、または判定できないときは止める | CPU の d1-2B |
| publish | もう一度検査して PR を作り、記録用の Issue に結果を残す | 使わない |

verify で落ちたら、理由を渡して別のモデルにやり直させます（最大3回）。同じ作業は2晩まで、点検は1回だけです。確認待ちの PR が3件たまったら休みます。

## 頼みごとをする

Issue に書いて `autopilot` ラベルを付けると、すぐに動きます。リポジトリの持ち主が書いた Issue だけを受け付けます。

## 設定

| 名前 | 種類 | 内容 |
|---|---|---|
| `GROQ_API_KEY` | Secret | なくても動く（CPU だけになる） |
| `OPENROUTER_API_KEY` | Secret | なくても動く |
| `AUTOPILOT_AUTOMERGE` | Variable | `true` にすると、80行以下で証拠がそろった変更を自動でマージする。既定は PR まで |

リポジトリの Settings → Actions → General で「Allow GitHub Actions to create and approve pull requests」を有効にしてください。無効のままでも変更は `autopilot/…` の枝に残り、記録用の Issue から PR を開けます。

Groq の鍵は、支払い方法を登録していない Free プランの組織のものを使ってください。プランの種類は、こちらの仕組みからは確認できません。OpenRouter には上限価格 0 を付けて頼み、費用が返ってきたら止まります。

## 別のリポジトリに入れる

1. `.autopilot.json` を置く。

   ```json
   {
     "image": "python:3.13",
     "setup": "pip install -r requirements.txt",
     "test": "python -m unittest discover -s tests",
     "new_test": "tests/test_auto_{slug}.py",
     "paths": ["src/*.py"],
     "deny": ["src/billing.py"],
     "explore": ["src/*.py"],
     "goals": [{"id": "retry", "text": "取得が失敗したら1回だけやり直す", "files": ["src/fetch.py"]}]
   }
   ```

   `setup` は変更前のコードだけで動き、通信できます。`test` は通信も鍵もないコンテナで動きます。`new_test` の `{dir}` は直すファイルのある場所です。
2. `.github/workflows/autopilot-self.yml` を写し、`uses` を `gentaron/agent-runner/.github/workflows/autopilot.yml@<コミットSHA>` に、`engine_ref` を同じ SHA にする。

## 守っていること

- 非公開リポジトリのコードは外部の API に送らない。`external: true` と書いても、plan が公開と確かめたときだけ有効になる
- 既存のテスト、CI、依存の定義、安全装置、`.autopilot.json` は変えられない。案を受け取ったとき、verify、publish の3か所で確かめる
- AI が書いたコードが動くのは verify のコンテナの中だけ。書き込み権限を持つ publish では動かさない
- この境界が崩れると `bin/security_policy.py` が CI を落とす

証拠が示すのは「新しいテストの範囲で直った」ことまでです。変更の狙いが正しいかは、PR で人が確かめてください。

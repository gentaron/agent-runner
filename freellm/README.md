# FreeLLMAPI（無料枠ルーター）

## これは何か

[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi)（MIT）を、run-opencode の work ジョブの中だけで動かす仕組み。
各社の無料枠をひとつの窓口（OpenAI 形式・Anthropic 形式）にまとめ、
上限に当たった会社から次の会社へ自動で切り替える。

OpenCode からは `freellm/auto` という1つのモデルに見える。
`models.txt` では `opencode/big-pickle` の次の予備に入っていて、FreeLLMAPI の中でさらに何社も順に試す。

CircleCI や InstaBox とは役割が違う。あちらは「どこで動かすか」（実行の場所）、こちらは「どのAIが答えるか」（推論の窓口）。

## 有効にする方法

Secrets に `FREELLM_KEYS_JSON` を作る。中身はキーの一覧（JSON）。

```json
[
  {"platform": "groq", "key": "gsk_..."},
  {"platform": "google", "key": "AIza..."},
  {"platform": "cerebras", "key": "csk-..."},
  {"platform": "cloudflare", "key": "アカウントID:Workers AI のトークン"}
]
```

- `platform` は FreeLLMAPI の名前（例: `groq` `google` `cerebras` `mistral` `nvidia` `openrouter` `cloudflare` `zhipu` `sealion`）。一覧は上流の `docs/en/providers/01-supported-platforms.md`
- **カード（支払い方法）を登録していない無料アカウントのキーだけ入れる。** 登録の途中でカードを求められたら、そのプロバイダーはやめる
- Secret が無いあいだは何も起動しない。今までとまったく同じ動きになる
- 入れたら Actions → freellm-smoke → Run workflow で確かめる（合成の固定文だけを送る）

## 守っていること

- 127.0.0.1 だけで待ち受け、DB はメモリ上。ジョブが終われば鍵ごと消える
- プロバイダーのキーは「Start FreeLLMAPI router」ステップにだけ渡る。OpenCode に渡るのは、そのジョブ限りの統一キーだけ（`bin/security_policy.py` で強制）
- 統一キーが成果物に混ざったら `bin/security_gate.py` が止める
- イメージはダイジェストで固定。コンテナは一般ユーザー・読み取り専用・全権限剥奪・メモリ上限つき
- 管理画面アカウントは起動時の設定で毎回ランダムなパスワードで作り、どこにも残さない（初期設定の窓を閉じるため）
- キーなしで使えるプロバイダー（kilo, ovh, aihorde, hfspaces など11個）は全部止めてある。kilo は入出力を学習に使うと明記、aihorde・hfspaces は個人の計算機に中身が渡る。キーなしを使うのは freellm-smoke の合成の固定文だけ（kilo と ovh）
- 有料機能（Premium のライセンス）と任意の URL への転送（custom）は `build_config.py` が受け付けない

## 守り切れないところ（正直に）

OpenCode と FreeLLMAPI は同じ使い捨ての仮想マシンで動く。OpenCode が依頼文に騙されてコマンドを打てば、
コンテナの中身（暗号化されたキーと暗号化キー）に届きうる。だから「漏れても失うのは無料枠だけ」のキーしか入れない。
漏れた疑いがあれば、そのプロバイダーの画面でキーを作り直し、Secret を差し替える。

上流は1人で保守している趣味のプロジェクトで、保証はない（上流の SECURITY.md）。

## イメージを更新するとき

1. https://github.com/tashfeenahmed/freellmapi/pkgs/container/freellmapi で新しい版の `sha256:` を確かめる
2. `run-opencode.yml` と `freellm-smoke.yml` の `FREELLM_IMAGE` を `ghcr.io/tashfeenahmed/freellmapi:vX.Y.Z@sha256:...` に差し替える
3. キーなしプロバイダーの一覧（`build_config.py` の `KEYLESS`）が増えていないか、上流の `server/src/providers` を見る
4. freellm-smoke で確かめてからマージ

## ファイル

- `build_config.py` — Secret を検めて起動設定を作る（依存なし）。テストは `test_build_config.py`
- `start.sh` — コンテナを起動し、統一キーを受け取り、使えるモデルがそろうまで待つ
- `smoke.py` — 合成の固定文で OpenAI 形式・Anthropic 形式・ツール呼び出しを確かめる

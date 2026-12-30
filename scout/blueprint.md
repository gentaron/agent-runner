目標の地図「最適な統合構成」— AI・開発・クリエイティブを一つの環境に。
どの入口から触っても、同じAI基盤・同じ知識・同じ自動化につながる状態を目指す。
すべて無料、クラウドだけ（GitHub Actions と無料モデル）で組む。自分のPCやGPUは前提にしない。
[ある]=もう形がある [一部]=始まっているが足りない [まだ]=担当がない・ほぼ手つかず

1. 入口（Claude Code、OpenCode、Issue の /run と /ask、自作Webアプリ）
   [ある] agent-runner の /run・/ask・夜間スカウト ／ [一部] webportal など自作の入口
2. エージェント管理・自動化（エージェントの割り振り、予定実行、やり直し）
   [ある] agent-runner（振り分け、判定、予備モデルでのやり直し）
3. 共通AI基盤（どのリポジトリも同じ形で無料モデルを呼ぶ）
   [まだ] 各リポジトリがばらばらに呼んでいる。モデルの順番・予備・失敗時の扱いを1つの小さな呼び出し口と設定にそろえる一歩がほしい
   [一部] agent-runner の小型モデル（llama.cpp を Actions の中でCPU実行）
4. AI連携・拡張（各リポジトリの機能を MCP のツールやスキルとして外から呼べる）
   [一部] technical-source-index の知識検索 ／ [まだ] スライド・画像・動画・記事の機能を、ツールとして呼べる形で公開する
5. ナレッジ・情報・ファイル（収集、ノート、検索）
   [ある] technical-source-index（毎日の収集と知識ベース） ／ [一部] recordlog・project-procedures・hennanotes などのノート ／ [まだ] リポジトリをまたいだ横断検索
6. 業務・制作アプリ（スライド、画像の編集と変換、マーケティング）
   [ある] presentation-editor・SAIZ（スライド）、genimage・image・image-catalogue-manager・illustration-prompt-reference（画像）、seo、mina-diary-publication
7. 動画・ゲーム制作
   [ある] VAIZ（無料の動画生成ループ） ／ [一部] threejs-browser-game-study・symphony-of-stars-game・mina-character-study・browser-fps-study
8. 音楽制作（BGM、効果音、歌）
   [まだ] 担当リポジトリがない。まず VAIZ の動画に付ける BGM や効果音を、無料で手元生成する小さな一歩から
9. 記事・発信
   [ある] genesisvault・Gentarog（記事パイプラインと品質ゲート）、IDEAZ（お題）
10. セキュリティ（隔離、秘密の扱い、監査）
   [ある] agent-runner の安全ゲートと危険判定、genesisvault の品質ゲート ／ [一部] 依存の脆弱性検査、各リポジトリ共通の監査項目
11. 実行環境・開発基盤（Linux、Bun、Git、GitHub、CI）
   [ある] GitHub Actions ／ [一部] リポジトリごとにテストや検証コマンドがそろっていない
12. 運用の見える化（開発・自動化・制作・知識・安全の状態を1枚で見る）
   [まだ] 結果が Issue や通知に散らばっている。毎晩の結果や各リポジトリの状態を集める小さな集計から

## 2026-12-17: priority architecture decision

- CELINT: conditional backcasting at 1h and 24h, observation timestamps, falsifiers, independent checks, held-out calibration. Never convert a desired future into a fact. No private data sent to external AI without approval.
- VAIZ: target one 90-minute cinematic feature per hour, zero incremental cost. Measure shot throughput, continuity, rights, capacity and assembly before declaring it feasible. CPU-first Blender/FFmpeg, approved local speech, existing image backend; GPU video only if workload permitted and hard stop verified.
- Model policy: keep LFM2.5-1.2B and d1-2B with llama.cpp for existing CPU routing and safety; evaluate Qwen4-35B-A3B and DeepSeek-V4.1-Flash-1214 for complex tasks only with verified capacity or a currently zero-priced permitted endpoint. OpenCode remains engineering harness; compare Pi/Hermes only in isolated evaluation. Ray/Covalent coordinate approved workers, not a means to bypass quotas. No automatic promotion, paid fallback, external QPU job or provider enrollment.

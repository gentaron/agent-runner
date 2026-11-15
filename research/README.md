# AI Hyperfleet: 実データ・厳密計算・物理量子デバイスの研究ラボ

既存のエージェントハブを壊さず、**実測データと厳密な数学計算を扱う、実行可能な研究トラック**を追加する。AIに研究内容を作文させるだけではなく、外部の実データ・数学的対象・物理ハードウェアを扱う。

- **正の幾何学:** Cosmohedraの実際のファセットラベルを非交差対角線の集合として厳密列挙。論文の4〜9点の値と照合。さらに5点の組合せ型をもつ**有理数座標の凸十角形**と10本の厳密な支持半空間を構成。これは論文に固有の座標実現ではない。**全次元の面束やcanonical formは未実装**。
- **計算生物学:** 10x Genomicsが実測したPBMC3kの単一細胞カウントをScanpyで品質管理・クラスタリング・マーカー検定。合成データは使わない。
- **量子:** IBMの**物理QPU限定**でCHSH相関を測定。シミュレータへの自動切り替えはしない。ユーザーの明示的承認と本人のAPI認証が必要。

## スマホから実行する

GitHubのこの非公開リポジトリのIssueに、所有者アカウントから次のどちらかを1行でコメントする。

```text
/lab geometry
```

```text
/lab bio
```

`Hyperfleet mobile laboratory` が動き、IssueにGitHub Actions実行ページのリンクを返す。成果物はArtifactsに14日間保存する。スマホにOpenCodeサーバーやSSH接続は不要。**物理QPUはIssueコメントからは実行できない。**

## Actionsの手動実験

`Actions` → `Hyperfleet research (measured data and physical hardware)` → `Run workflow` → `track`を指定。

- `geometry`: Python標準ライブラリのみで4〜9点のCosmohedra facetを実計算。`summary.json` と `cosmohedron_N_facet_labels.json`、`cosmohedron_5_exact_decagon.json`。
- `bio`: 公開PBMC3k実測データをScanpyから取得。`provenance.json`、`processed_pbmc3k.h5ad`、`cluster_counts.csv`、`all_ranked_markers.csv`、`top15_markers_by_cluster.csv`、`umap_clusters.png`。
- `quantum`: GitHub Secretsに `QISKIT_IBM_TOKEN` と `QISKIT_IBM_INSTANCE` を登録し、`ibm_backend` に利用可能な実機名を指定。`qpu_confirmation` に **RUN_REAL_QPU** と書くときだけIBM量子ハードウェアへ送信する。**実機利用は課金・使用枠消費の可能性がある**。送信後 `job_submission.json` にジョブID、取得完了後 `observed_chsh.json` に実測カウントとCHSH値が出力される。待ち行列が長い場合は `quantum_job_id` にジョブIDを入力して取得する。

IBM CloudのQuantum Computeインスタンスと利用可能なQPUが必要。課金や利用枠を調べ、本人が手動で承認すること。認証情報をファイル・issueコメント・端末のコマンドに貼らない。

## 検証境界

- `Hyperfleet research validation` はPRで実行可能。秘密鍵、外部量子デバイス、臨床データにアクセスせず、コードの構文・数学的合致・測定結果の計算規則を確認する。
- 正の幾何学は**厳密な組合せ計算**であり乱数シミュレーションではない。ただし実装するのはCosmohedraのfacetラベルと個数。**facet inequalities、完全なface lattice、canonical form、体積などは未実装**。新数学の発見だと主張しない。
- バイオは10x Genomicsによる**実測データ**。1ドナーの計算クラスタであり細胞の独立な同定、因果推論、診断を意味しない。被験者に触る実験や遺伝子編集を行わない。
- 量子はIBMの**本物の物理QPU**に明示的にジョブを送る。ユニットテストやクラウド実行環境上の成功は、実機実験が成功した証拠ではない。雑音でCHSH不等式の違反が観測されないこともある。
- Actionsは使い捨て。Artifactsは保存期限がある。長期保存と研究引用には適切な別保管先が必要。

## 数学ソフトウェアの選択

「MathematicsなんとかLab」はMATLAB（Matrix Laboratory）やWolfram Mathematicaの可能性があるが、両者にはライセンスの条件がある。現在の計算は厳密な整数・組合せ演算なのでPythonで完全に実行できる。高度な多面体演算・canonical formを進めるなら、オープンソースの**SageMath**と**polymake**が第一候補。SageMathを利用した完全なCosmohedronの幾何学的実現はまだ実装していない。

## 公的研究出典

1. Arkani-Hamed, Figueiredo & Vazão (2025), *Cosmohedra*, JHEP11(2025)029: https://doi.org/10.1007/JHEP11(2025)029
2. Ardila-Mantilla et al. (2026), *Combinatorics of the Cosmohedron*: https://arxiv.org/abs/2603.03425
3. Scanpy公式の10x実測PBMC3k: https://scanpy.readthedocs.io/en/stable/api/generated/scanpy.datasets.pbmc3k.html
4. IBM Quantum Sampler公式: https://quantum.cloud.ibm.com/docs/en/guides/get-started-with-sampler

## 次の研究マイルストーン

1. PR CIで数学データの完全な列挙と既知値との一致を検証。
2. 実測PBMC3kをGitHub Actionsで解析し、出典・データハッシュ・マーカーを取得。
3. 契約・予算・実機を確認した後、本人が明示承認して物理QPUの実測ジョブを起動。
4. SageMathに基づくCosmohedraのfacet inequalities・canonical form・完全なface latticeへ拡張する。
5. 複数ドナーへのバイオ解析の外部検証や、実QPUの校正実験を追加する。

**この研究ラボの実装だけで新しい科学的発見や優位性が保証されるわけではない。** 検証可能な仕事を積み重ねるための土台である。

#!/usr/bin/env python3
"""Analyze REAL 10x Genomics PBMC3k raw observed gene counts through Scanpy.

No synthetic measurements; no genetic editing, patient data upload, or wet-lab operations.
Source: https://scanpy.readthedocs.io/en/stable/api/generated/scanpy.datasets.pbmc3k.html
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import scanpy as sc

DATASET = "https://scanpy.readthedocs.io/en/stable/api/generated/scanpy.datasets.pbmc3k.html"


def digest_counts(adata) -> str:
    """A content hash over the sparse CSR count matrix and gene labels."""
    from scipy.sparse import csr_matrix

    matrix = csr_matrix(adata.X)
    h = hashlib.sha256()
    for data in (matrix.data, matrix.indices, matrix.indptr):
        h.update(np.asarray(data).tobytes())
    for name in adata.var_names:
        h.update(str(name).encode("utf-8") + b"\0")
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("out/research/bio"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sc.settings.verbosity = 1

    # Scanpy downloads an h5ad conversion of REAL 10x Genomics PBMC3k on first use.
    adata = sc.datasets.pbmc3k()
    if adata.n_obs != 2700 or adata.n_vars != 32738:
        raise RuntimeError(f"Unexpected input shape: {adata.shape}; refusing to claim PBMC3k")
    if adata.X.min() < 0:
        raise RuntimeError("Raw counts should never be negative")
    data_hash = digest_counts(adata)
    input_cells, input_genes = int(adata.n_obs), int(adata.n_vars)

    adata.var["mt"] = adata.var_names.str.upper().str.startswith("MT-")
    sc.pp.calculate_qc_metrics(adata, qc_vars=["mt"], percent_top=None, log1p=False, inplace=True)
    if "pct_counts_mt" not in adata.obs:
        raise RuntimeError("QC metrics were not attached to cells")
    # Prespecified basic filters, not tuned after seeing clusters.
    sc.pp.filter_cells(adata, min_genes=200)
    sc.pp.filter_genes(adata, min_cells=3)
    adata = adata[adata.obs["pct_counts_mt"] < 20].copy()
    if adata.n_obs < 100 or adata.n_vars < 100:
        raise RuntimeError("Unexpectedly few cells/genes after quality control")

    # Retain normalized all-gene matrix for marker testing, HVGs for representation.
    sc.pp.normalize_total(adata, target_sum=1e4)
    sc.pp.log1p(adata)
    sc.pp.highly_variable_genes(adata, flavor="seurat", n_top_genes=2000)
    adata.raw = adata.copy()
    adata = adata[:, adata.var["highly_variable"]].copy()

    sc.pp.pca(adata, n_comps=40, random_state=42)
    sc.pp.neighbors(adata, n_neighbors=15, n_pcs=30, random_state=42)
    sc.tl.leiden(
        adata, resolution=0.5, flavor="igraph", n_iterations=2,
        directed=False, key_added="cluster",
    )
    sc.tl.umap(adata, random_state=42)
    sc.tl.rank_genes_groups(adata, groupby="cluster", method="wilcoxon", use_raw=True)
    markers = sc.get.rank_genes_groups_df(adata, group=None)
    if not set(["group", "names", "pvals_adj", "scores"]).issubset(markers.columns):
        raise RuntimeError("Missing marker evidence in Scanpy output")
    markers.to_csv(args.out / "all_ranked_markers.csv", index=False)
    summary_markers = (
        markers.sort_values(["group", "pvals_adj"])
        .groupby("group", sort=True).head(15)
    )
    summary_markers.to_csv(args.out / "top15_markers_by_cluster.csv", index=False)
    counts = adata.obs["cluster"].value_counts().sort_index()
    counts.rename_axis("cluster").reset_index(name="cells").to_csv(
        args.out / "cluster_counts.csv", index=False
    )
    # These are computational clusters, NOT validated cell identities.
    sc.pl.umap(adata, color="cluster", show=False)
    plt.savefig(args.out / "umap_clusters.png", dpi=160, bbox_inches="tight")
    plt.close("all")
    adata.write_h5ad(args.out / "processed_pbmc3k.h5ad", compression="gzip")

    report = {
        "dataset": "10x Genomics PBMC3k (healthy donor, measured UMI counts)",
        "source": DATASET, "read_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_shape": [input_cells, input_genes],
        "raw_counts_genehash_sha256": data_hash,
        "qc": {"min_genes_per_cell": 200, "min_cells_per_gene": 3,
               "max_mitochondrial_percent_exclusive": 20},
        "cells_after_qc": int(adata.n_obs),
        "variable_genes_for_embedding": int(adata.n_vars),
        "clusters": {str(k): int(v) for k, v in counts.items()},
        "method": "Scanpy QC → normalize/log → HVGs → PCA/kNN → Leiden → Wilcoxon markers",
        "scanpy_version": sc.__version__, "python": platform.python_version(),
        "limitations": [
            "One donor only; clusters are not independently validated cell types",
            "No causal, clinical, or diagnostic claims",
            "Exploratory marker ranking; multiple-testing correction included",
        ],
    }
    (args.out / "provenance.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Exact cosmohedron facet labels via polygon dissections (no random simulation).

Arkani-Hamed, Figueiredo & Vazao, JHEP 11 (2025) 029, section 6:
cosmohedron facets correspond to all nonempty partial triangulations
of the n-gon. This enumerates those actual combinatorial objects.
It does NOT claim to construct the full face lattice or canonical form.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PAPER = "https://doi.org/10.1007/JHEP11(2025)029"
# Independent published associahedron f-vectors, ordered by codimension.
ASSOCIAHEDRON = {
    4: [2],
    5: [5, 5],
    6: [9, 21, 14],
    7: [14, 56, 84, 42],
    8: [20, 120, 300, 330, 132],
    9: [27, 225, 825, 1485, 1287, 429],
}
# Published cosmohedron FACET counts (not all-dimensional f-vectors).
COSMOHEDRON_FACETS = {4: 2, 5: 10, 6: 44, 7: 196, 8: 902, 9: 4278}


def chords(n: int) -> list[tuple[int, int]]:
    """Interior diagonals of a labelled cyclic n-gon, 0-based."""
    return [
        (a, b)
        for a in range(n)
        for b in range(a + 1, n)
        if b - a > 1 and not (a == 0 and b == n - 1)
    ]


def crosses(x: tuple[int, int], y: tuple[int, int]) -> bool:
    """Two chords cross strictly inside a convex polygon."""
    a, b = x
    c, d = y
    return (a < c < b < d) or (c < a < d < b)


def enumerate_dissections(n: int) -> list[list[tuple[int, int]]]:
    """All nonempty pairwise noncrossing subsets (cosmohedron facets)."""
    diagonals = chords(n)
    conflicts = [
        sum(1 << j for j, y in enumerate(diagonals) if crosses(x, y))
        for x in diagonals
    ]
    selected: list[int] = []
    result: list[list[tuple[int, int]]] = []

    def walk(i: int, selected_mask: int) -> None:
        if i == len(diagonals):
            if selected:
                result.append([diagonals[j] for j in selected])
            return
        walk(i + 1, selected_mask)
        if not (conflicts[i] & selected_mask):
            selected.append(i)
            walk(i + 1, selected_mask | (1 << i))
            selected.pop()

    walk(0, 0)
    return result


def verify_and_export(n: int, out: Path) -> dict:
    facets = enumerate_dissections(n)
    counts = Counter(len(dissection) for dissection in facets)
    observed = [counts[k] for k in range(1, n - 2)]
    expected = ASSOCIAHEDRON[n]
    assert observed == expected, (n, observed, expected)
    assert len(facets) == COSMOHEDRON_FACETS[n]
    assert len({tuple(x) for f in facets for x in f}) == n * (n - 3) // 2

    # Polygon facets are labelled by their actual chord sets, not dummy IDs.
    rows = [
        {"chords": [list(c) for c in f], "codimension_in_associahedron": len(f)}
        for f in facets
    ]
    rows.sort(key=lambda item: (len(item["chords"]), item["chords"]))
    encoded = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"cosmohedron_{n}_facet_labels.json").write_text(
        json.dumps(
            {"n": n, "source": PAPER, "scope": "facets only",
             "facet_count": len(rows), "facets": rows},
            ensure_ascii=False, indent=2,
        ) + "\n", encoding="utf-8"
    )
    return {
        "n": n,
        "associahedron_faces_by_codimension": observed,
        "cosmohedron_facets": len(facets),
        "published_cosmohedron_facets": COSMOHEDRON_FACETS[n],
        "facet_labels_sha256": hashlib.sha256(encoded.encode()).hexdigest(),
        "pass": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("out/research/geometry"))
    parser.add_argument("--min-points", type=int, default=4)
    parser.add_argument("--max-points", type=int, default=9)
    args = parser.parse_args()
    if not 4 <= args.min_points <= args.max_points <= 9:
        parser.error("supported exact published comparison: 4..9 points")
    reports = [verify_and_export(n, args.out) for n in range(
        args.min_points, args.max_points + 1)]
    report = {
        "method": "exhaustive exact noncrossing diagonal subsets",
        "paper": PAPER,
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope_limit": "facet labels and counts; NOT full face lattice or canonical forms",
        "results": reports,
    }
    (args.out / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

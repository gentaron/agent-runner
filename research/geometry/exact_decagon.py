#!/usr/bin/env python3
"""An exact 5-point cosmohedron combinatorial realization in rational coordinates.

5-point cosmohedron: a decagon obtained by truncating the five vertices of
a pentagonal associahedron. This is an EXPLICIT exact convex realization of
the combinatorial type, not a claim to reproduce the physics paper's
preferred inequality coefficients or cosmological canonical forms.
"""
from __future__ import annotations

import argparse
import json
from fractions import Fraction as Q
from pathlib import Path


def point_toward(p, q, step):
    return (p[0] + step * (q[0] - p[0]),
            p[1] + step * (q[1] - p[1]))


def cross(edge_start, edge_end, point):
    return ((edge_end[0] - edge_start[0]) * (point[1] - edge_start[1])
            - (edge_end[1] - edge_start[1]) * (point[0] - edge_start[0]))


def build():
    # Convex pentagon, CCW, with rational vertices.
    original = [(Q(0), Q(0)), (Q(2), Q(0)), (Q(3), Q(1)),
                (Q(2), Q(2)), (Q(0), Q(2))]
    step = Q(1, 4)
    vertices = []
    for i, p in enumerate(original):
        vertices.append(point_toward(p, original[(i - 1) % 5], step))
        vertices.append(point_toward(p, original[(i + 1) % 5], step))
    assert len(vertices) == len(set(vertices)) == 10

    # Enumerate all actual exact supporting halfspaces; every vertex is
    # tested against every facet inequality in Q, not floating point.
    facet_inequalities = []
    for i, p in enumerate(vertices):
        q = vertices[(i + 1) % len(vertices)]
        dx, dy = q[0] - p[0], q[1] - p[1]
        A, B, C = -dy, dx, dy * p[0] - dx * p[1]
        values = [A * x + B * y + C for x, y in vertices]
        assert all(value >= 0 for value in values), (i, values)
        assert sum(value == 0 for value in values) == 2
        facet_inequalities.append((A, B, C))
    assert len(facet_inequalities) == 10

    # The original pentagon's corners have actually been shaved away.
    assert all(any(A * x + B * y + C < 0 for A, B, C in facet_inequalities)
               for x, y in original)
    twice_area = abs(sum(
        p[0] * vertices[(i + 1) % 10][1]
        - vertices[(i + 1) % 10][0] * p[1]
        for i, p in enumerate(vertices)
    ))
    assert twice_area > 0
    return original, vertices, facet_inequalities, twice_area / 2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path("out/research/geometry"))
    args = parser.parse_args()
    original, vertices, inequalities, area = build()
    args.out.mkdir(parents=True, exist_ok=True)
    result = {
        "object": "5-point cosmohedron combinatorial type",
        "construction": "truncate all 5 vertices of a rational pentagon",
        "scope": "exact convex decagon; NOT physics-paper canonical embedding",
        "number_of_vertices": 10,
        "number_of_facets": 10,
        "rational_area": str(area),
        "original_pentagon_vertices": [[str(x), str(y)] for x, y in original],
        "exact_vertices": [[str(x), str(y)] for x, y in vertices],
        "supporting_halfspaces_Ax_plus_By_plus_C_ge_zero": [
            [str(a), str(b), str(c)] for a, b, c in inequalities
        ],
        "reference": "https://doi.org/10.1007/JHEP11(2025)029",
    }
    (args.out / "cosmohedron_5_exact_decagon.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

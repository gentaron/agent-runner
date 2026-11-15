"""Offline scientific-contract tests. Never submit quantum jobs here."""
import ast
import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(path: str):
    filename = ROOT / path
    spec = importlib.util.spec_from_file_location(filename.stem, filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    return module


class GeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geometry = load("research/geometry/cosmohedron_facets.py")

    def test_crossing_is_symmetric_and_boundary_safe(self):
        cross = self.geometry.crosses
        self.assertTrue(cross((0, 2), (1, 3)))
        self.assertTrue(cross((1, 3), (0, 2)))
        self.assertFalse(cross((0, 2), (2, 4)))
        self.assertFalse(cross((0, 3), (1, 2)))

    def test_complete_published_polygon_dissections(self):
        for n, expected in self.geometry.COSMOHEDRON_FACETS.items():
            with self.subTest(n=n):
                facets = self.geometry.enumerate_dissections(n)
                self.assertEqual(len(facets), expected)
                self.assertTrue(all(len(f) > 0 for f in facets))
                self.assertTrue(all(
                    not self.geometry.crosses(a, b)
                    for f in facets for i, a in enumerate(f) for b in f[i + 1:]
                ))

    def test_real_mathematical_facet_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            row = self.geometry.verify_and_export(6, out)
            self.assertEqual(row["cosmohedron_facets"], 44)
            self.assertTrue((out / "cosmohedron_6_facet_labels.json").exists())


class RationalGeometryTests(unittest.TestCase):
    def test_real_decagon_halfspaces_and_truncation(self):
        decagon = load("research/geometry/exact_decagon.py")
        original, vertices, halfspaces, area = decagon.build()
        self.assertEqual(len(vertices), 10)
        self.assertEqual(len(halfspaces), 10)
        self.assertGreater(area, 0)
        self.assertTrue(all(
            A * x + B * y + C >= 0
            for x, y in vertices for A, B, C in halfspaces
        ))
        self.assertTrue(all(
            any(A * x + B * y + C < 0 for A, B, C in halfspaces)
            for x, y in original
        ))


class QuantumSafetyAndMathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.quantum = load("research/quantum/real_ibm_chsh.py")

    def test_correlation_from_observed_measurement_histogram(self):
        self.assertEqual(self.quantum.correlation({"00": 12, "11": 12}), 1)
        self.assertEqual(self.quantum.correlation({"01": 12, "10": 12}), -1)
        self.assertEqual(self.quantum.correlation({"00": 25, "01": 25}), 0)
        with self.assertRaises(ValueError):
            self.quantum.correlation({"000": 1})

    def test_bio_and_quantum_files_compile_without_network(self):
        for path in ("research/bio/real_pbmc.py", "research/quantum/real_ibm_chsh.py"):
            with self.subTest(path=path):
                source = (ROOT / path).read_text(encoding="utf-8")
                ast.parse(source, filename=path)


if __name__ == "__main__":
    unittest.main()

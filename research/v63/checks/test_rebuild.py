"""The public receipt covers generated, shareable outputs only."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class FreshTraining(unittest.TestCase):
    def test_receipt_detects_different_or_missing_weights(self):
        from scripts.rebuild import compare, signature

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            weights = root / "weights.json"
            weights.write_text("first", encoding="utf-8")
            expected = {"weights.json": signature(weights)}
            self.assertEqual(compare(root, expected), [])
            weights.write_text("second", encoding="utf-8")
            self.assertEqual(compare(root, expected), ["weights.json"])
            weights.unlink()
            self.assertEqual(compare(root, expected), ["weights.json"])

    def test_no_training_needed_to_verify_shipped_aggregates(self):
        from scripts.rebuild import ROOT, TARGETS, compare, recorded

        self.assertEqual(set(recorded()), set(TARGETS))
        self.assertFalse(any("private" in k or "data/" in k for k in TARGETS))
        self.assertEqual(compare(ROOT, recorded()), [])

    def test_scratch_tree_only_gets_verified_inputs_and_explicit_code(self):
        from scripts.rebuild import stage

        with TemporaryDirectory() as td:
            base = Path(td)
            source = base / "source"
            scratch = base / "scratch"
            for filename in [
                "data/raw/dev/abc.csv",
                "data/raw/dev/abc.lfs",
                "data/raw/dev/unused.csv",
                "data/manifest/split.json",
                "data/manifest/files.json",
                "docs/实验约定.md",
                "energy/refine/protocol.json",
                "energy/refine/run.py",
                "campuspause/runtime.py",
                ".env",
                "models/energy/full.json",
                "results/private/checkpoint.pt",
            ]:
                path = source / filename
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text("fake")
            stage(source, scratch, [dict(pid="abc", lfs=True)])
            self.assertEqual(
                sorted(p.name for p in (scratch / "data/raw/dev").iterdir()), ["abc.csv", "abc.lfs"]
            )
            self.assertTrue((scratch / "energy/refine/run.py").is_file())
            self.assertFalse(any((scratch / name).exists() for name in (".env", "models", "results")))

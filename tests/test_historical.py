"""Exercise the six original synthetic study tests outside the application process."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "research/v63"


class HistoricalStudy(unittest.TestCase):
    def test_original_synthetic_protocol(self):
        # A separate import root preserves the original lock file and the shipped
        # predictor. There is no raw dataset, participant result or network input.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("energy", "scripts", "campuspause", "models/energy", "results/v6"):
                (root / folder).mkdir(parents=True)
            for code in (ROOT / "energy").rglob("*.py"):
                dest = root / code.relative_to(ROOT)
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(code, dest)
            for file in (
                "energy/refine/protocol.json",
                "energy/v6/protocol.json",
                "requirements.txt",
                "results/v6/final_protocol.json",
                "models/energy/full.json",
                "campuspause/__init__.py",
                "scripts/__init__.py",
            ):
                shutil.copyfile(ROOT / file, root / file)
            shutil.copyfile(ARCHIVE / "runtime.py", root / "campuspause/runtime.py")
            shutil.copyfile(ARCHIVE / "scripts/check_runtime.py", root / "scripts/check_runtime.py")
            shutil.copytree(ARCHIVE / "models", root / "models/energy", dirs_exist_ok=True)
            shutil.copytree(ARCHIVE / "tests", root / "tests")
            lock = json.loads((root / "results/v6/final_protocol.json").read_bytes())
            for path, expected in lock["files"].items():
                self.assertEqual(
                    hashlib.sha256((root / path).read_bytes()).hexdigest(), expected, path
                )
            result = subprocess.run(
                [sys.executable, "-E", "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=root,
                text=True,
                capture_output=True,
                timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Ran 6 tests", result.stderr)
            self.assertTrue(result.stderr.rstrip().endswith("OK"), result.stderr)

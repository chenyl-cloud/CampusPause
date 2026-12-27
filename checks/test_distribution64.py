"""Check the actual shipped tree, including imports, UI and file access."""

import csv
import hashlib
import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from campuspause.runtime import ROOT

PROBE = """
import json, sys
from pathlib import Path
from tempfile import TemporaryDirectory
accessed = set()
def audit(event, args):
    if event=='open' and isinstance(args[0], str):
        if args[0].endswith('.json'):
            accessed.add(Path(args[0]).name)
sys.addaudithook(audit)
from campuspause.service import Service
from campuspause.protocol import TOOLS
from campuspause.web import STATIC
from campuspause.forms import EXAMPLES
from campuspause import runtime
assert len(TOOLS)==6
assert 'light' not in str(runtime.load_network()[1])
assert set(json.loads((runtime.MODELS/'manifest.json').read_bytes())['models'])=={'full'}
assert set(STATIC)=={'/','/icon.svg','/app.css','/app.js','/components.js','/holdout.json'}
with TemporaryDirectory() as root:
    svc = Service(root)
    state = svc.read("anon","demo")
    assert state['turns']==[] and not state['remote_available']
    for name in EXAMPLES:
        accessed.clear()
        state = svc.change("anon", dict(space="demo",op="example",name=name,revision=state['revision']))
        assert all(t["engine"]=="form" and not t["requests"] for t in state['turns'])
        if name in ('empty','partial'):
            assert not accessed and not state['current']['forecast_used'], (name,accessed)
        else:
            assert accessed=={'full.json','manifest.json'}, (name,accessed)
    assert not any(k.startswith(('energy.', 'research.', 'checks.')) for k in sys.modules)
"""


class Distribution(unittest.TestCase):
    def test_immutable_inputs(self):
        for name, digest in json.loads((ROOT / "checks/pins64.json").read_bytes()).items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)
        with (ROOT / "research/v63/migration.csv").open(encoding="utf-8-sig", newline="") as src:
            rows = list(csv.reader(src))[1:]
        self.assertEqual(len(rows), 491)
        self.assertEqual(len({r[0] for r in rows}), 491)
        for _, why, path in rows:
            if why != "移入历史研究":
                self.assertTrue((ROOT / path).is_file(), path)

    def test_package_runs_without_secrets_dependencies_or_retired_assets(self):
        from scripts.package64 import build

        with TemporaryDirectory() as work:
            destination = Path(work) / "release.zip"
            build(destination)
            with zipfile.ZipFile(destination) as z:
                self.assertFalse(z.testzip())
                for member in z.namelist():
                    self.assertFalse(
                        set(Path(member).parts)
                        & {
                            "energy.py",
                            "tests",
                            "research",
                            "scripts",
                            "checks",
                            "output",
                            "light.json",
                            "study.json",
                            ".env",
                            "scenes.js",
                            "v6.json",
                            "node_modules",
                            "__pycache__",
                        },
                        member,
                    )
                z.extractall(work)
            app = Path(work) / "CampusPause"
            self.assertTrue((app / "web/index.html").is_file())
            for cmd in (["run.py", "--help"], ["-c", PROBE]):
                subprocess.run(
                    [sys.executable, "-S", "-B", "-X", "utf8", *cmd],
                    cwd=app,
                    capture_output=True,
                    check=True,
                    timeout=12,
                )
            proc = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "run.py", "--offline"],
                cwd=app,
                capture_output=True,
                timeout=12,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--offline", proc.stderr.decode())

"""Validate the distributed outputs, or retrain from verified local data in a clean directory."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = (
    "models/energy/light.json",
    "models/energy/full.json",
    "results/refine/scores.csv",
    "results/refine/thresholds.csv",
    "results/refine/横向对照.csv",
    "results/refine/history.csv",
    "results/refine/selection.csv",
    "results/audit/cleaning.csv",
    "results/refine/comparisons.csv",
    "results/refine/sensitivity.csv",
    "models/comparison/three_on_synthetic.json",
    "web/study.json",
)
STAGES = (
    "energy.audit",
    "energy.run",
    "energy.report",
    "energy.diagnostics",
    "energy.verify",
    "energy.refine.run",
    "energy.refine.compare",
    "energy.refine.diagnose",
    "energy.refine.validate",
    "energy.refine.final",
    "scripts.export_control",
    "scripts.study",
    "scripts.check_runtime",
)
PARALLEL = {"energy.run", "energy.refine.run", "energy.refine.diagnose"}


def signature(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def recorded():
    expected = json.loads((ROOT / "examples/rebuild.json").read_bytes())["sha256"]
    if set(expected) != set(TARGETS):
        raise ValueError("Unexpected output list.")
    return expected


def compare(root, expected):
    return [k for k, v in expected.items() if not (root / k).is_file() or signature(root / k) != v]


def copy(src, dst, key):
    target = dst / key
    target.parent.mkdir(parents=True, exist_ok=True)
    with (src / key).open("rb") as incoming, target.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)


def stage(src, dst, receipts):
    for root in ("energy", "energy/refine", "campuspause", "scripts"):
        for p in (src / root).glob("*.py"):
            if p.name != "document.py":
                copy(src, dst, p.relative_to(src))
    for name in (
        "energy/refine/protocol.json",
        "docs/实验约定.md",
        "data/manifest/split.json",
        "data/manifest/files.json",
    ):
        copy(src, dst, name)
    for r in receipts:
        for ext in ["csv", "lfs"] if r["lfs"] else ["csv"]:
            copy(src, dst, "data/raw/dev/" + r["pid"] + "." + ext)
    (dst / "web").mkdir(exist_ok=True)


def train(workers):
    from energy.source import verify_dev

    receipts = verify_dev()
    output = ROOT / "output"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="training-", dir=output) as name:
        scratch = Path(name)
        stage(ROOT, scratch, receipts)
        for module in STAGES:
            args = ["--workers", str(workers)] if module in PARALLEL else []
            print("Running", module, *args, flush=True)
            subprocess.run([sys.executable, "-X", "utf8", "-m", module, *args], cwd=scratch, check=True)
        bundle = Path(tempfile.mkdtemp(prefix="rebuild-", dir=output))
        for key in (
            *TARGETS,
            "models/energy/manifest.json",
            "results/refine/selection.json",
            "results/refine/verification.json",
        ):
            copy(scratch, bundle, key)
        print("Output:", bundle.relative_to(ROOT), flush=True)
        return bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--train",
        action="store_true",
        help="Requires verified local development files and training dependencies",
    )
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 9))
    args = parser.parse_args()
    expected = recorded()
    root = train(args.workers) if args.train else ROOT
    differences = compare(root, expected)
    if differences:
        print(
            "Check the training environment and compare the numeric results. Files with different bytes:"
        )
        raise SystemExit("\n".join(differences))
    print(len(expected), "files match the recorded SHA-256 digests.")


if __name__ == "__main__":
    main()

"""Replay the released V6.1 scenarios on the local arm. No paid/network mode."""

import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.v61 import blind61

ROOT = Path(__file__).resolve().parents[1]


def replay():
    recorded = json.loads((ROOT / "results/v61/recheck.json").read_text(encoding="utf-8"))
    group = "v61-local"
    # The frozen assessor writes beside its fixtures. Isolate its output and
    # leave those fixtures unchanged, including on read-only source checkouts.
    with TemporaryDirectory() as scratch:
        folder = Path(scratch)
        for filename in ("blind61.py", "blind61.sha256", "sealed.json"):
            shutil.copyfile(blind61.HERE / filename, folder / filename)
        original_input = blind61._input

        def versioned(view, step):
            # V6.3 requires the version visible on the card, including for
            # archived clients. Do not change the frozen questions or scoring.
            request = original_input(view, step)
            if request["op"] == "entry":
                request["draft_version"] = view.get("draft_versions", {}).get(
                    request["row"]["day"]
                )
            return request

        with (
            patch.object(blind61, "_input", versioned),
            patch.object(blind61, "HERE", folder),
            patch.object(sys, "path", sys.path.copy()),
            patch.object(sys, "dont_write_bytecode", True),
        ):
            result = blind61.run(ROOT, group, stage=4, attempt="recheck-1")

    # The original path digest uses the host path separator. Source versions
    # and execution times may vary across hosts, so compare observable outcomes.
    expected = {**recorded["versions"][group], **recorded["groups"][group]}
    ignored = {"python", "source_sha256", "latency_ms"}
    differences = sorted(k for k in expected.keys() - ignored if expected[k] != result.get(k))
    if differences:
        raise ValueError(
            "Replay differs from the archived local result in " + ", ".join(differences)
        )
    return result


if __name__ == "__main__":
    report = replay()
    print(
        f"V6.1 local regression | {report['passed']}/{report['tasks']} tasks | "
        f"{report['tool_choice_ok']}/{report['steps']} tool choices | "
        f"{report['fields']['correct']}/{report['fields']['reference']} fields | "
        f"{report['requests']} remote requests"
    )

"""Offline checks on public, fictional cases only."""

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "results" / "v61"


def read(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


class SyntheticReplay(unittest.TestCase):
    def test_local_replay_in_a_fresh_process(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "scripts.replay61"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("12/12 tasks", proc.stdout)
        self.assertIn("0 remote requests", proc.stdout)

    def test_paired_evidence(self):
        seal = hashlib.sha256((ROOT / "scripts/v61/sealed.json").read_bytes()).hexdigest()
        for name, readers in [("first", "ab"), ("recheck", "cd")]:
            data = read(name + ".json")
            self.assertEqual(data["seal"], seal)
            self.assertIs(data["unseen"], name == "first")
            versions = data["versions"]
            for arm in ["v6", "v61"]:
                self.assertEqual(
                    versions[arm + "-local"]["source_sha256"],
                    versions[arm + "-online"]["source_sha256"],
                )
            for arm, result in data["groups"].items():
                self.assertEqual(versions[arm]["seal"], seal)
                self.assertEqual(result["requests"], sum(result["requests_by_stage"].values()))
                self.assertEqual(
                    result["requests"] + result["blocked_before_transport"], result["reservations"]
                )
                self.assertEqual(result["tasks"], result["passed"] + result["incomplete"])
                fields = result["fields"]
                self.assertEqual(fields["extracted"], fields["correct"] + fields["extra"])
                self.assertEqual(fields["reference"], fields["correct"] + fields["missing"])
            for axis, paired in data["paired"].items():
                left, right = axis.split("_to_")
                tasks = paired["tasks"]
                self.assertEqual(
                    tasks["both_succeeded"] + tasks["worsened"], data["groups"][left]["passed"]
                )
                self.assertEqual(
                    tasks["both_succeeded"] + tasks["corrected"], data["groups"][right]["passed"]
                )
            pairs = read("pairs-" + name + ".json")
            self.assertEqual(len(pairs), len({p["id"] for p in pairs}))
            self.assertEqual(len(pairs), data["blinded"]["pairs"])
            self.assertEqual(len(pairs) + data["blinded"]["absent_both"], 4 * 22)
            for item in pairs:
                self.assertEqual(set(readers), set(item["votes"]))
                self.assertLessEqual(set(item["votes"].values()), {"A", "B", "tie"})
                self.assertNotEqual(item["labels"]["A"], item["labels"]["B"])
                for label in ("A", "B"):
                    self.assertIn(item["labels"][label], versions)

"""Only synthetic fixtures. Do not acquire the held-out survey data in tests."""

import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from energy import final_score as final
from energy.diary import QUESTIONS
from energy.v6.rehearsal import synthetic


def fixture():
    table = synthetic()
    record = {}
    for i, (_, rows) in enumerate(table.groupby("pid")):
        who = f"f{i:02d}"
        raw = rows.copy()
        raw["pid"] = who
        raw.insert(1, "response", "not-for-export")
        raw.columns = [
            "PID",
            "ResponseID",
            "StartDate",
            "EndDate",
            *[q.upper() + ": q" for q in QUESTIONS],
        ]
        record[who] = raw.to_csv(index=False).encode()
    return record


class SingleEvaluation(unittest.TestCase):
    def test_aggregates_only_and_correct_paired_support(self):
        data = fixture()
        first = next(iter(data))
        with patch("energy.source._request", side_effect=AssertionError("network")):
            payload = final.assess(data)
        txt = json.dumps(payload, allow_nan=False)
        self.assertNotIn("not-for-export", txt)
        self.assertNotIn(first, txt)
        self.assertEqual(payload["inputs"], 4)
        self.assertEqual(payload["complete_pairs"], 136)
        self.assertEqual(payload["models"]["light"]["new_days"], 32)
        self.assertEqual(payload["models"]["full"]["pairs"], 136)
        self.assertEqual(payload["models"]["constant"]["within_auc"], 0.5)
        self.assertEqual(len(payload["deltas"]), 4)
        self.assertIsNone(payload["models"]["constant"]["precision"])
        self.assertFalse(any("budget" in s for s in payload["models"]["full"]))

    def test_reject_wrong_person_and_columns(self):
        for a, b in [(b"f00", b"xxx"), (b"Q2:", b"Q99:")]:
            data = fixture()
            data["f00"] = data["f00"].replace(a, b)
            with self.assertRaises(ValueError):
                final.assess(data)

    def test_lock_blocks_second_assessment_and_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            lock = final.protocol()
            with (
                patch("energy.source._request", side_effect=AssertionError("network")),
                patch.object(final, "PRIVATE", root),
            ):
                with self.assertRaises(ValueError):
                    final.run_once("0" * 64)
                data = fixture()
                raw = data["f00"].splitlines(keepends=True)
                for i in range(4, 33):
                    who = f"f{i:02d}"
                    data[who] = b"".join(raw[:5]).replace(b"f00", who.encode())
                with patch.object(final, "stage", return_value=data) as stage:
                    result = final.run_once(final.digest(lock))
                    self.assertEqual(result["complete_pairs"], 136 + 29 * 3)
                    with self.assertRaises(FileExistsError):
                        final.run_once(final.digest(lock))
                    self.assertEqual(stage.call_count, 1)
                self.assertEqual(result, json.loads((root / "metrics.json").read_text()))
                self.assertEqual(final.verify(result), True)
                for obj, key in (
                    (result, "inputs"),
                    (result["deltas"]["full_vs_light"], "n_brier"),
                ):
                    original = obj[key]
                    obj[key] = 4
                    result["sha256"] = final.digest(
                        {k: v for k, v in result.items() if k != "sha256"}
                    )
                    with self.assertRaises(ValueError):
                        final.verify(result)
                    obj[key] = original
                result["models"]["light"]["hits"] += 1
                with self.assertRaises(ValueError):
                    final.verify(result)

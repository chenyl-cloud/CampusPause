"""Frozen, synthetic wording contrasts. This is a diagnostic set, not a blind trial."""

from pathlib import Path
import hashlib
import json
import unittest

from campuspause.agent import Assistant, workspace
from campuspause.planning import family

FIXTURE = "5fcd50660d9898cd8ec750cd21578601c3780e22870664322c94a6d58a462d77"


class Wording(unittest.TestCase):
    def test_thirty_six_cases_per_mode(self):
        raw = Path(__file__).with_name("wording.json").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FIXTURE)
        cases = json.loads(raw)
        self.assertEqual(len({r["id"] for r in cases}), 36)
        for mode in ("off", "light", "full"):
            for item in cases:
                with self.subTest(case=item["id"], mode=mode):
                    self.run_case(item, mode)

    def run_case(self, row, mode):
        ctx = workspace("low")
        ctx["settings"].update(mode=mode, source=row["source"])
        bot = Assistant()
        if row.get("prior"):
            start = bot.send(ctx, row["prior"], now="14:30")
            self.assertEqual(family(start["plan"]["first"]["kind"]), "walk")
        previous = ctx["current"]
        t = bot.send(ctx, row["question"], now="16:30")
        self.assertFalse(ctx["feedback"])
        self.assertNotIn("record_feedback", [s["tool"] for s in t["trace"]])
        expected = row["expected"]
        if expected in ("confirm", "clarify"):
            self.assertEqual(t["kind"], expected)
            self.assertFalse(t["trace"])
            if expected == "confirm":
                self.assertEqual(t["reason"], row["reason"])
                self.assertEqual(t["for_plan"], previous)
            return
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(family(t["plan"]["first"]["kind"]), expected)
        banned = set(row.get("deny", []))
        self.assertTrue(banned.issubset(ctx["facts"].get("avoid", [])))
        self.assertFalse(banned & {family(o["kind"]) for o in t["plan"]["options"]})
        if row.get("weather"):
            self.assertIsNotNone(t["weather"], "Weather was required but not queried")
            self.assertTrue(t["weather"]["ok"])
            self.assertEqual(t["weather"]["wet"], row["source"] == "rain")
        self.assertEqual(bool(t["energy"]), mode != "off")

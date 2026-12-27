"""Separate structural regression from historical, independent review."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from scripts import challenges as ch


class Challenges(unittest.TestCase):
    def test_no_network_and_no_implicit_pass(self):
        with patch("socket.socket", side_effect=AssertionError("network")):
            data = ch.replay()
        self.assertEqual({k: len(v) for k, v in data.items()}, {"blind": 24, "fresh": 18})
        self.assertEqual(
            sum(sum(r["options"] for rows in v.values() for r in rows) for v in data.values()), 261
        )
        self.assertTrue(all(not t["contract"]["backup"] for t in data["fresh"]["F04"]))
        self.assertEqual(data["fresh"]["F09"][-1]["contract"]["latest"], ["latest_depart", "17:20"])
        self.assertIn("16:51", data["fresh"]["F01"][0]["reply"])
        self.assertEqual(data["blind"]["B10"][0]["contract"]["kind"], "clarify")
        with self.assertRaises(ValueError):
            ch.replay("F50")

    def test_changed_time_option_or_tool_is_flagged(self):
        case = ch.frozen("fresh_inputs")[0]
        original = json.loads((ch.CASES / "expected.json").read_text(encoding="utf-8"))["turns"]
        for key, value in (
            ("tools", []),
            ("first", None),
            ("active", False),
            ("latest", ["latest_leave", "16:50"]),
        ):
            expected = deepcopy(original)
            expected["F01.1"][key] = value
            with self.assertRaisesRegex(ValueError, "F01.1"):
                ch.run_case(case, expected)

    def test_recount_archived_judgments(self):
        history = json.loads(ch.REVIEW.read_text(encoding="utf-8"))
        expected = json.loads((ch.CASES / "expected.json").read_text(encoding="utf-8"))["turns"]
        self.assertEqual(set(expected), set(history["observations"]))
        for suite, prefix, length, multi, initial in (
            ("blind", "B", 24, 15, 10),
            ("fresh", "F", 18, 13, 1),
        ):
            spec = ch.frozen(suite + "_criteria")
            self.assertEqual(len(spec), length)
            self.assertEqual(sum(len(c["turns"]) > 1 for c in spec), multi)
            for stage, field, score in (
                ("first", "first_ok", initial),
                ("revisit", "revisit_ok", length),
            ):
                turns = [
                    [
                        history["observations"][c["id"] + "." + str(u["turn"])][field]
                        for u in c["turns"]
                    ]
                    for c in spec
                ]
                summary = dict(
                    tasks=sum(all(r) for r in turns),
                    turns=sum(map(sum, turns)),
                    multi=sum(all(r) and len(r) > 1 for r in turns),
                )
                self.assertEqual(summary["tasks"], score)
                self.assertEqual(history["summary"][prefix][stage], summary)
        screen = history["B_revisit_screen"]
        self.assertEqual(screen["script"]["tool_turns"], "32/40")
        self.assertEqual(sum(len(a["turns"]) for a in screen["alerts"]), 8)
        self.assertEqual(screen["reviewed"]["tool_turns"], "40/40")

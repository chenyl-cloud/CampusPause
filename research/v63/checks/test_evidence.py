import unittest
import json
from campuspause.runtime import ROOT


class Receipts(unittest.TestCase):
    def test_evidence_is_verifiable_and_retest_never_replaces_initial_results(self):
        from scripts.review_examples import inspect

        d = inspect()
        self.assertEqual(d["online"]["original"]["tools_ok"], 23)
        self.assertEqual(d["online"]["original"]["proposals_expected"], 12)
        self.assertEqual(d["online"]["original"]["proposals_executed"], 11)
        self.assertEqual(d["online"]["original"]["proposals_total"], 20)
        self.assertEqual(d["online"]["original"]["plan_checks"], 15)
        self.assertEqual(d["online"]["original"]["task_success"], 15)
        self.assertEqual(d["online"]["repeats"]["task_success"], 10)
        self.assertEqual(d["online"]["calls"], 83)
        self.assertEqual(d["retest"]["original"]["tasks"], 1)
        self.assertEqual(d["retest"]["repeats"]["task_success"], 2)
        self.assertEqual(d["offline"]["original"]["task_success"], 16)
        self.assertEqual(d["offline"]["repeats"]["task_success"], 12)
        self.assertEqual(d["offline"]["calls"], 0)
        for name in ("offline_v2", "online_v2"):
            self.assertEqual(d[name]["original"]["task_success"], 28)
            self.assertEqual(d[name]["original"]["tools_ok"], 43)
            self.assertEqual(d[name]["repeats"]["task_success"], 26)
            self.assertEqual(d[name]["model_effect"]["plans"], 30)
            self.assertEqual(d[name]["model_effect"]["with_prediction"], 26)
            self.assertEqual(d[name]["model_effect"]["first_changed"], 6)
            self.assertEqual(d[name]["model_effect"]["only_backup_changed"], 0)
            self.assertEqual(
                d[name]["model_effect"]["changed_cases"], ["06", "09", "10", "23", "24", "25"]
            )
        self.assertEqual(d["offline_v2"]["calls"], 0)
        self.assertEqual(d["online_v2"]["calls"], 162)
        self.assertEqual(d["browser"]["turns"], 48)
        self.assertEqual(d["browser_v6"], {"turns": 48, "median_ms": 23.1, "p95_ms": 37.6})

    def test_synthetic_receipts_keep_each_layer_separate(self):
        pack = json.loads((ROOT / "examples/online_v2.json").read_bytes())
        before = pack["quality"]["original"]
        self.assertEqual(before["raw_sequence_ok"], 19)
        self.assertEqual(before["remote_turns"], 20)
        combined = pack["quality"]["combined"]
        self.assertEqual(combined["raw_sequence_ok"], 36)
        self.assertEqual(combined["intent_and_tools_ok"], 38)
        self.assertEqual(combined["remote_turns"], 38)
        self.assertEqual(combined["accepted_fields"], {"mood": 2})
        self.assertEqual(combined["rejected_fields"], 47)
        first = {r["case"]: r["turns"] for r in pack["runs"] if not r["repeat"]}
        for key in ("13", "14", "15"):
            self.assertNotIn("remote", first[key][0])
        for key in ("16", "26", "27", "28"):
            self.assertIn("remote", first[key][-1])
        self.assertNotIn("venue_note", json.dumps(first["16"]))
        self.assertEqual(first["26"][-1]["feedback_count"], 0)
        self.assertEqual(first["27"][0]["weather"]["hours"][0]["rain"], 85)

    def test_model_influence_is_computed_against_a_no_score_control(self):
        from scripts.review_examples import model_effect

        runs = json.loads((ROOT / "examples/online_v2.json").read_bytes())["runs"]
        runs[23]["turns"][0]["plan"]["changed_by_model"] = False
        with self.assertRaises(ValueError):
            model_effect(runs)

    def test_ui_times_have_all_repetitions_and_statistics(self):
        from scripts.review_examples import inspect_browser

        data = json.loads((ROOT / "examples/browser_timing.json").read_bytes())
        actual = inspect_browser(data)
        self.assertAlmostEqual(actual["median_ms"], 28.15)
        data["samples"].pop()
        with self.assertRaises(ValueError):
            inspect_browser(data)

    def test_independent_fact_checker_rejects_changed_evidence(self):
        from scripts.review_examples import inspect_turn

        t = json.loads((ROOT / "examples/online.json").read_bytes())["runs"][1]["turns"][0]
        inspect_turn(t)
        t["plan"]["first"]["return_at"] = "22:00"
        with self.assertRaises(ValueError):
            inspect_turn(t)

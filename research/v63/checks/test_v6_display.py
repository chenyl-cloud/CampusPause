"""The read-only app should show the exact frozen V6 comparisons offline."""

import json
import unittest

from campuspause.web import ASSETS, STATIC


class V6Display(unittest.TestCase):
    def test_public_snapshot_rebuilds_from_aggregate_results(self):
        from scripts.v6_summary import build

        filename, mime = STATIC["/v6.json"]
        self.assertEqual(mime, "application/json")
        public = json.loads((ASSETS / filename).read_bytes())
        self.assertEqual(public, build())
        self.assertEqual(set(public), {"time", "group"})
        self.assertEqual(public["time"]["F6"]["trials"], 1322)
        self.assertEqual([r["hits"] for r in public["time"]["F6"]["rows"]], [485, 469, 453])
        self.assertEqual(public["time"]["F6"]["crossings"], {"gained": 15, "lost": 31})
        self.assertEqual(public["group"]["Q1"]["pairs"], 13857)
        self.assertEqual(public["time"]["09"]["pairs"], 3347)
        self.assertEqual(public["time"]["12"]["pairs"], 7464)
        self.assertAlmostEqual(public["time"]["12"]["rows"][2]["auc"], 0.562153, places=6)
        self.assertEqual(public["group"]["09"]["pairs"], 4972)
        for schemes in public.values():
            for panel in schemes.values():
                self.assertFalse(panel["replace"])
                self.assertEqual(len(panel["rows"]), 3)
                for row in panel["rows"]:
                    self.assertEqual(set(row), {"auc", "brier", "hits", "fp"})

    def test_v6_replay_is_offline_and_not_the_historical_receipt(self):
        from scripts.review_examples import inspect_pack

        source, mime = STATIC["/examples/offline_v6.json"]
        self.assertEqual(mime, "application/json")
        saved = json.loads(source.read_bytes())
        audit = inspect_pack(saved, "offline_v6")
        self.assertEqual(audit["calls"], 0)
        self.assertEqual(audit["original"]["tasks"], 28)
        self.assertEqual(audit["model_effect"]["first_changed"], 6)
        self.assertEqual(saved["quality"]["combined"]["slots_ok"], 121)
        self.assertEqual(saved["quality"]["combined"]["slots_total"], 121)

    def test_holdout_panel_uses_only_the_locked_aggregate(self):
        import hashlib
        from campuspause.runtime import ROOT

        file, mime = STATIC["/holdout.json"]
        self.assertEqual(mime, "application/json")
        self.assertEqual(file, ROOT / "results" / "v6" / "holdout.json")
        result = json.loads(file.read_bytes())
        self.assertEqual(
            set(result),
            {
                "all_pairs",
                "complete_pairs",
                "valid_people",
                "inputs",
                "cleaning",
                "deltas",
                "models",
                "protocol_sha256",
                "sha256",
            },
        )
        self.assertEqual(
            result.pop("sha256"), "7d0e67a8794fb1fc5737873804080abd9855a9934643a86f33a4e2c90f01d8b7"
        )
        body = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
        self.assertEqual(
            hashlib.sha256(body).hexdigest(),
            "7d0e67a8794fb1fc5737873804080abd9855a9934643a86f33a4e2c90f01d8b7",
        )
        protocol = file.with_name("final_protocol.json").read_bytes()
        self.assertEqual(hashlib.sha256(protocol).hexdigest(), result["protocol_sha256"])
        locked = json.loads(protocol)
        self.assertEqual(locked["threshold"], 0.40)
        self.assertEqual(len(locked["files"]), 11)
        for name, digest in locked["files"].items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest, name)
        self.assertEqual((result["valid_people"], result["complete_pairs"]), (33, 3163))
        for row in result["models"].values():
            self.assertEqual((row["auc_students"], row["new_days"]), (32, 516))
            self.assertAlmostEqual((row["tp"] + row["tn"]) / row["pairs"], row["accuracy_day"])
            self.assertAlmostEqual(row["hits"] / row["new_days"], row["new_recall"])

    def test_online_v6_receipt_is_one_single_pass_with_all_calls(self):
        from scripts.review_examples import inspect_pack

        file, mime = STATIC["/examples/online_v6.json"]
        self.assertEqual(mime, "application/json")
        saved = json.loads(file.read_bytes())
        audit = inspect_pack(saved, "online_v6")
        self.assertEqual(audit["calls"], 68)
        self.assertEqual(audit["original"]["tasks"], 28)
        self.assertEqual(audit["original"]["turns"], 43)
        self.assertEqual(audit["repeats"]["turns"], 0)
        self.assertEqual(audit["original"]["tools_ok"], 43)
        q = saved["quality"]["combined"]
        self.assertEqual(
            (q["remote_turns"], q["raw_sequence_ok"], q["intent_and_tools_ok"]), (38, 36, 38)
        )
        self.assertEqual((q["slots_ok"], q["slots_total"]), (121, 121))
        self.assertEqual(
            (q["accepted_turns"], q["confirmed_fields"], q["rejected_fields"]), (0, 110, 55)
        )
        self.assertEqual(audit["model_effect"]["first_changed"], 6)
        saved["runs"].pop()
        with self.assertRaises(ValueError):
            inspect_pack(saved, "online_v6")

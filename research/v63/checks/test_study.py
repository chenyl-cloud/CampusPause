import json
import unittest


class Study(unittest.TestCase):
    def test_comparisons_really_use_the_models_and_policy(self):
        from scripts.study import build
        from campuspause.runtime import ROOT

        data = build()
        self.assertEqual(data, json.loads((ROOT / "web/study.json").read_text(encoding="utf-8")))
        self.assertEqual(data["group"]["people"], 132)
        self.assertEqual(data["group"]["pairs"], 13857)
        self.assertEqual(data["time"]["pairs"], 9053)
        self.assertEqual(len(data["time"]["scores"]), 106)
        self.assertAlmostEqual(data["group"]["scores"]["residual_Q1_28_day"]["brier"], 0.17502727)
        replay = data["replay"]["low"][1]
        self.assertEqual(replay["off"]["first"], "long_walk")
        self.assertEqual(replay["light"]["first"], "short_walk")
        self.assertAlmostEqual(replay["full"]["p"], 0.49162261)
        self.assertEqual(replay["light"]["override"], "long_walk")
        self.assertEqual(replay["full"]["wet"], "stretch")

    def test_calibration_shows_support_and_does_not_smooth_sparse_tail(self):
        from scripts.study import build

        study = build()
        for key in ("group", "time"):
            for name in ("residual_Q1_28_day", "residual_F6_28_day"):
                info = study[key]
                bins = info["reliability"][name]
                self.assertEqual(len(bins), 10)
                self.assertEqual(sum(r["n"] for r in bins), info["pairs"])
                self.assertAlmostEqual(sum(r["mass"] for r in bins), 1, places=6)
                gap = sum(abs(r["predicted"] - r["observed"]) * r["mass"] for r in bins if r["n"])
                self.assertAlmostEqual(gap, info["scores"][name]["ece"], places=6)
        tail = study["group"]["reliability"]["residual_Q1_28_day"][-1]
        self.assertEqual((tail["n"], tail["people"]), (90, 3))

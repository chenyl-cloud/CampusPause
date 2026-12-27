"""Offline comparisons use identical inputs and never manufacture participant judgements."""

import json
import unittest

from campuspause.runtime import ROOT


class PlanningEvaluation(unittest.TestCase):
    def test_diagnostic_grid_is_separate_from_scored_tasks(self):
        from scripts.v6_evaluate import reading_grid

        data = reading_grid()
        self.assertEqual(data["examples"], 50)
        self.assertEqual([e["q5"] for e in data["case25"]], list(range(1, 6)))
        self.assertEqual([e["full_minutes"] for e in data["case25"]], [10, 10, 10, 20, 20])
        self.assertEqual({e["light_minutes"] for e in data["case25"]}, {20})
        self.assertEqual({e["rule_minutes"] for e in data["case25"]}, {10})

    def test_fixed_tasks_and_real_role_of_the_network(self):
        from scripts.v6_evaluate import evaluate

        data = evaluate()
        self.assertEqual(data["fixed"]["success"], 28)
        self.assertEqual(data["fixed"]["slots_ok"], 121)
        self.assertEqual(data["fixed"]["repeat_success"], 26)
        for mode in ("off", "light", "full"):
            self.assertEqual(data["wording"][mode], dict(A=12, B=12, C=12))
        role = data["role"]
        self.assertEqual(role["plans"], 30)
        self.assertEqual(role["scored"], 26)
        self.assertEqual(
            role["network_vs_off"]["first"], ["06.1", "09.1", "10.1", "23.1", "24.1", "25.1"]
        )
        self.assertEqual(role["network_vs_off"]["backup_only"], [])
        self.assertGreaterEqual(role["can_change_first"], 6)
        self.assertLess(role["can_change_first"], 26)
        self.assertEqual(data, json.loads((ROOT / "results/v6/agent.json").read_bytes()))

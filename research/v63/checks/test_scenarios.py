import unittest


class ScenarioTests(unittest.TestCase):
    def test_frozen_cases_measure_whole_tasks_and_dependency_order(self):
        from scripts.assess import evaluate, scenario_list, judge

        result = evaluate()
        self.assertEqual(result["summary"]["unique"], 16)
        self.assertEqual(result["summary"]["multi"], 6)
        self.assertEqual(len(result["runs"]), 28)
        failures = [
            (run["case"], t["errors"]) for run in result["runs"] for t in run["turns"] if t["errors"]
        ]
        self.assertEqual(failures, [])
        first = result["runs"][0]["turns"][-1]
        step = scenario_list()[0]["steps"][-1]
        self.assertIn("tool_sequence", judge(step, dict(first, trace=first["trace"][::-1]))[0])
        self.assertIn(
            "energy_id", judge(step, dict(first, plan=dict(first["plan"], energy_id="old")))[0]
        )

"""The time a diary entry became available matters for forward planning."""

import unittest

from campuspause.agent import Assistant, workspace


class ForecastScope(unittest.TestCase):
    def test_late_yesterday_can_be_replayed_but_never_sorts_an_actual_plan(self):
        c = workspace("low")
        c["entered"][c["diary"][0]["day"]] = c["day"]
        bot = Assistant()
        t = bot.send(c, "17:00 到 18:00 想散步。")
        self.assertIsNone(t["energy"])
        self.assertIsNone(t["plan"]["energy_id"])
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        self.assertFalse(t["plan"]["changed_by_model"])
        self.assertEqual([v["tool"] for v in t["trace"]], ["get_weather", "plan_activity"])
        self.assertIn("补记", t["reply"])
        replay = bot.send(c, "看一下今天的精力预测")
        self.assertTrue(replay["energy"]["retrospective"])
        self.assertGreater(replay["energy"]["probability"], 0.4)
        self.assertIn("仅供回放", replay["reply"])
        self.assertEqual(c["current"], t["plan"]["id"])

    def test_reference_window_drops_only_records_not_known_before_the_target(self):
        bot = Assistant()
        c = workspace("low")
        c["entered"][c["diary"][2]["day"]] = c["day"]
        c["entered"][c["diary"][3]["day"]] = c["diary"][0]["day"]
        expected = workspace("low")
        expected["diary"].pop(2)
        prompt = "17:00 到 18:00 想散步"
        a = bot.send(c, prompt)
        b = bot.send(expected, prompt)
        self.assertEqual(a["energy"]["probability"], b["energy"]["probability"])
        self.assertEqual(a["energy"]["observations"], 13)
        self.assertEqual(a["energy"]["excluded_late"], 1)
        self.assertFalse(a["energy"]["retrospective"])
        self.assertEqual(len(c["diary"]), 15)
        self.assertEqual(bot.send(c, "看看今天精力怎么样")["energy"]["observations"], 13)

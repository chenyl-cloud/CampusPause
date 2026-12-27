"""Compare the same goals with the frozen network enabled and disabled."""

import unittest

from campuspause.agent import Assistant, workspace


class Decision(unittest.TestCase):
    def test_indoor_alternatives_use_a_score_without_shortening_a_fixed_request(self):
        for goal, standard, short, expected in [
            ("自习", "study", "short_study", "17:25"),
            ("阅读", "read", "short_read", "17:20"),
        ]:
            with self.subTest(goal=goal):
                a = Assistant()
                c = workspace("low")
                c["settings"]["mode"] = "full"
                q = "17:00 到 18:00，想" + goal
                t = a.send(c, q)
                p = t["plan"]
                self.assertTrue(p["changed_by_model"])
                self.assertEqual(p["first"]["kind"], short)
                self.assertEqual(p["first"]["return_at"], "17:10")
                self.assertEqual(p["backup"]["kind"], standard)
                self.assertEqual(p["backup"]["return_at"], expected)
                self.assertIsNone(t["weather"])
                self.assertNotIn("小圈", t["reply"])
                self.assertIn("精力", t["reply"])
                self.assertEqual(a.send(c, "现在精神很好")["plan"]["first"]["kind"], standard)
                c = workspace("low")
                c["settings"]["mode"] = "off"
                self.assertEqual(a.send(c, q)["plan"]["first"]["kind"], standard)
                c = workspace("low")
                fixed = a.send(c, q + "30分钟")["plan"]
                self.assertEqual(fixed["first"]["duration"], 30)
                self.assertNotIn(short, [o["kind"] for o in fixed["options"]])
                self.assertFalse(fixed["changed_by_model"])

    def test_trace_distinguishes_swapping_a_backup_from_a_user_override_and_fixed_duration(self):
        bot = Assistant()
        c = workspace("low")
        t = bot.send(c, "17:00 到 19:00 想游泳，备选散步")
        self.assertEqual(t["plan"]["model_changes"], ["backup"])
        self.assertEqual(t["plan"]["comparable"], ["walk"])
        t = bot.send(c, "我现在精神很好")
        self.assertFalse(t["plan"]["model_changes"])
        self.assertEqual(t["plan"]["reason"], "feeling")
        t = bot.send(workspace("low"), "17:00 到 18:00，自习30分钟")
        self.assertEqual(t["plan"]["comparable"], [])
        self.assertFalse(t["plan"]["model_changes"])
        self.assertNotEqual(t["plan"]["reason"], "forecast")
        t = bot.send(workspace("low"), "17:00 到 18:00，想在图书馆阅读")
        self.assertEqual(t["plan"]["model_changes"], ["first", "backup"])

    def test_single_field_sensitivity_uses_adjacent_real_bins_and_never_mutates_a_diary(self):
        c = workspace("low")
        c["settings"]["mode"] = "full"
        c["diary"][0].update(q4=3, q5=2)
        saved = [row.copy() for row in c["diary"]]
        a = Assistant()
        t = a.send(c, "17:00 到 18:00 想去阅读")
        e = t["energy"]
        self.assertAlmostEqual(e["probability"], 0.438484, places=5)
        changes = e["sensitivity"]
        self.assertEqual(set(changes), {"q4", "q2", "q3", "q5", "q6_6", "q6_7"})
        self.assertAlmostEqual(changes["q5"]["higher"], 0.4105, places=4)
        self.assertEqual(c["diary"], saved)
        c["diary"][0].update(q5=4)
        t = a.send(c, "再安排一下")
        self.assertEqual(t["energy"]["sensitivity"]["q5"]["lower"], changes["q5"]["higher"])
        self.assertEqual(t["plan"]["first"]["kind"], "read")
        c["diary"][0].update(q6_6=1, q6_7=6)
        changed = a.send(c, "再安排一下")["energy"]["sensitivity"]
        self.assertNotIn("lower", changed["q6_6"])
        self.assertNotIn("higher", changed["q6_7"])
        c["settings"]["mode"] = "light"
        self.assertEqual(set(a.send(c, "改为散步")["energy"]["sensitivity"]), {"q4"})

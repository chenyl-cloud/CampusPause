import unittest

from campuspause.agent import Assistant, workspace


class Constraints(unittest.TestCase):
    def setUp(self):
        self.ctx = workspace("steady")
        self.bot = Assistant()

    def send(self, text):
        return self.bot.send(self.ctx, text)

    def test_a_later_refusal_wins_even_in_the_same_message(self):
        for text in ("别安排大圈", "别推荐大圈", "别给我推荐走大圈"):
            with self.subTest(text=text):
                t = self.bot.send(workspace("steady"), "17:00 到 18:00 想散步，不过" + text)
                self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        t = self.send("17:00 到 18:00 我想散步，但是又不想散步了")
        self.assertFalse(any("walk" in o["kind"] for o in t["plan"]["options"]))
        self.assertIsNone(t["weather"])
        t = self.send("本来不想散步，改主意了，还是散步")
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")

    def test_outdoor_only_never_invents_an_indoor_fallback(self):
        for text in ("不想在室内，想在外面散步", "不去室内，想去操场散步", "只考虑室外"):
            with self.subTest(text=text):
                c = workspace("steady")
                t = self.bot.send(c, "17:00 到 18:00 今天" + text)
                self.assertEqual(c["facts"]["place"], "outside_only")
                self.assertTrue(t["plan"]["first"]["outside"])
                self.assertTrue(all(o["outside"] for o in t["plan"]["options"]))
                c["settings"]["source"] = "rain"
                wet = self.bot.send(c, "帮我重排")
                self.assertFalse(wet["plan"]["options"])
                self.assertNotIn("推迟返回时间", wet["reply"])
                self.assertNotIn("先选室内", wet["reply"])
                self.assertIsNone(c["current"])
                indoor = self.bot.send(c, "现在改成只在室内看看书")
                self.assertFalse(indoor["plan"]["first"]["outside"])
        t = self.send("17:00 到 18:00 不去室内，改主意了，还是只在室内看书")
        self.assertEqual(t["plan"]["first"]["kind"], "read")

    def test_a_hypothetical_closure_is_not_venue_evidence(self):
        for text in ("我先去泳池，如果不开就散步", "想游泳，万一泳池没开就去散步"):
            with self.subTest(text=text):
                c = workspace("steady")
                t = self.bot.send(c, "17:00 到 19:00 " + text)
                self.assertEqual(c["facts"].get("pool"), "unknown")
                self.assertEqual(t["plan"]["first"]["kind"], "swim")
                self.assertIn("确认泳池开放", t["reply"])
                self.assertIn("walk", t["plan"]["backup"]["kind"])
                t = self.bot.send(c, "确认泳池关门了，帮我重排")
                self.assertIn("walk", t["plan"]["first"]["kind"])

    def test_present_dizziness_halts_activity_without_a_tool_call(self):
        t = self.send("17:00 到 19:00 现在头很晕，能去游泳吗？")
        self.assertEqual(t["kind"], "safety")
        self.assertFalse(t["trace"])
        self.assertIsNone(t["plan"])
        t = self.send("17:00 到 19:00 没有头晕，想看书")
        self.assertEqual(t["plan"]["first"]["kind"], "read")

    def test_mentions_of_the_outdoors_do_not_override_a_refusal(self):
        for refusal in ["外面太晒不想去露天", "不想在室外", "别安排户外活动", "今天不出门"]:
            with self.subTest(refusal=refusal):
                t = self.bot.send(workspace(), "17:00 到 18:00 想散步，" + refusal)
                self.assertFalse(any(o["outside"] for o in t["plan"]["options"]))
                self.assertIsNone(t["weather"])
        self.send("17:00 到 18:00 我不想出门")
        self.assertFalse(self.send("外面天晴了")["plan"]["first"]["outside"])
        self.assertTrue(self.send("现在想出去散步了")["plan"]["first"]["outside"])

    def test_declining_one_route_does_not_ban_all_walking_or_select_the_declined_one(self):
        self.send("17:00 到 18:00，想在学校散步，先走大圈")
        t = self.send("不想走大圈，帮我安排一下")
        self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        self.assertNotIn("long_walk", [o["kind"] for o in t["plan"]["options"]])
        self.assertNotIn("按你刚才的选择排序", t["reply"])
        self.assertEqual(self.send("改主意了，还是走大圈")["plan"]["first"]["kind"], "long_walk")
        t = self.send("不走小圈了，想走大圈")
        self.assertNotIn("short_walk", [o["kind"] for o in t["plan"]["options"]])
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")

    def test_conversational_fatigue_and_company_are_carried_across_a_clarification(self):
        solo = self.bot.send(workspace(), "15:00 到 16:00，想找点一个人能做的室内活动。")
        self.assertEqual(solo["trace"][-1]["params"].get("company"), "solo")
        self.assertEqual(self.send("我待会儿精疲力竭了，想找个搭子")["kind"], "clarify")
        t = self.send("17:00 到 18:00")
        self.assertEqual(t["plan"]["first"]["kind"], "chat")
        self.assertIn("同伴", t["reply"])
        self.assertEqual(t["trace"][-1]["params"]["feeling"], "tired")
        t = self.send("还是不想找搭子，想自己走走")
        self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        self.assertFalse(any(o["group"] for o in t["plan"]["options"]))

    def test_weather_covers_a_viable_outdoor_backup_even_for_an_indoor_primary(self):
        for venue in ("", "在图书馆"):
            c = workspace("steady")
            t = self.bot.send(c, f"17:00 到 17:35 想{venue}自习45分钟，不行就去散步")
            self.assertEqual(
                [v["tool"] for v in t["trace"]], ["forecast_energy", "get_weather", "plan_activity"]
            )
            self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
            self.assertEqual(t["plan"]["first"]["return_at"], "17:30")
            c["settings"]["source"] = "rain"
            p = self.bot.send(c, "重新查天气再安排")
            self.assertTrue(p["weather"]["wet"])
            self.assertFalse(any(o["outside"] for o in p["plan"]["options"]))
        t = self.send("17:00 到 17:35 只考虑室内，自习45分钟，不行就散步")
        self.assertIsNone(t["weather"])
        self.assertFalse(t["plan"]["first"]["outside"])

    def test_backup_has_its_own_time_budget_and_the_first_request_stays_first(self):
        t = self.send("17:00 到 17:35 自习45分钟，来不及就散步12分钟，往返6分钟")
        first = t["plan"]["first"]
        self.assertEqual((first["kind"], first["duration"], first["travel"]), ("walk_fixed", 12, 6))
        self.assertEqual(first["return_at"], "17:18")
        self.assertEqual(t["plan"]["excluded"][0]["shortage"], 10)
        other = self.bot.send(workspace("steady"), "17:00 到 18:00 散步，不行就读书")
        self.assertEqual(other["plan"]["first"]["kind"], "long_walk")
        self.assertEqual(other["plan"]["backup"]["kind"], "read")

    def test_no_weather_request_when_even_the_shortest_outdoor_candidate_cannot_fit(self):
        t = self.send("17:00 到 17:10 想散步")
        self.assertIsNone(t["weather"])
        self.assertEqual(t["plan"]["excluded"][0].get("shortage"), 20)
        self.assertIn("还差", t["reply"])
        self.assertNotIn("天气未确认", t["reply"])

    def test_form_retains_independent_backup_costs_and_network_refusals(self):
        self.send("17:00 到 17:35 自习45分钟，来不及就散步12分钟，往返6分钟")
        f = dict(start="17:00", end="17:30", activity="study", duration=45, alternative="walk")
        self.assertEqual(self.bot.arrange(self.ctx, f)["plan"]["first"]["return_at"], "17:18")
        self.send("这次不要查天气")
        self.assertIsNone(self.bot.arrange(self.ctx, f)["weather"])
        self.bot.arrange(self.ctx, dict(f, alternative="read"))
        self.assertNotIn("alternative_costs", self.ctx["facts"])

    def test_venue_is_scoped_to_its_goal_across_turns_but_a_global_refusal_survives(self):
        self.send("17:00 到 17:35，在图书馆自习45分钟")
        t = self.send("排不下的话，不行就散步")
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        self.assertTrue(t["weather"]["ok"])
        self.send("还是只考虑室内")
        t = self.send("不行就去散步")
        self.assertIsNone(t["weather"])
        self.assertFalse(t["plan"]["first"]["outside"])

    def test_another_person_or_yesterday_is_not_a_current_self_report(self):
        for subject in ("我室友最近挺累", "昨天很累", "如果很累"):
            t = self.bot.send(workspace(), f"17:00到18:00，{subject}，我想散步")
            self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
            self.assertNotIn("feeling", t["trace"][-1]["params"])
        t = self.send("17:00 到 18:00 不想一个人，心情不太好，别再推荐运动了")
        self.assertEqual(t["plan"]["first"]["kind"], "chat")
        self.assertEqual(t["trace"][-1]["params"]["mood"], "down")
        self.assertIsNone(t["weather"])

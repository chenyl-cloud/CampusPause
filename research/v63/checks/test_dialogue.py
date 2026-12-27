import unittest
from campuspause.agent import Assistant, workspace
from campuspause.intent import understand


class Dialogue(unittest.TestCase):
    def test_colloquial_duration_is_not_a_new_departure(self):
        b = Assistant()
        c = workspace("steady")
        b.send(c, "放学后 17:10 到 18:30 散个步")
        for s in ["我想走短一点", "太累了，轻松一点", "走远一点点", "我想安静一点，别出门"]:
            p = b.send(c, s)
            self.assertEqual(p["plan"]["start"], "17:10")
        self.assertFalse(p["plan"]["first"]["outside"])
        u = understand("明天下午三点一刻到五点半，打篮球", {}, "10:00")["updates"]
        self.assertEqual((u["start"], u["end"]), ("15:15", "17:30"))
        u = understand("1小时后再出发，我现在在宿舍。", {}, "11:00")["updates"]
        self.assertEqual(u["start"], "12:00")
        u = understand("下课推迟到五点半，组会依然六点半", {}, "09:00")["updates"]
        self.assertEqual((u["start"], u["end"]), ("17:30", "18:30"))

    def test_immediate_local_observation_and_future_weather_must_be_distinct(self):
        b = Assistant()
        c = workspace("personal")
        t = b.send(c, "现在有一小时，想出去走走。", now="15:00")
        self.assertFalse(t["plan"]["first"]["outside"])
        t = b.send(c, "现在没下雨，路面也干了，想散步。", now="15:00")
        self.assertTrue(t["plan"]["first"]["outside"])
        self.assertIn("现场", t["reply"])
        self.assertIsNone(t["weather"])
        t = b.send(c, "明天 15:00 到 16:00，再去散步。", now="15:00")
        self.assertFalse(t["plan"]["first"]["outside"])
        self.assertNotIn("wet_now", c["facts"])

    def test_confirmation_prompts_and_questions_do_not_discard_the_schedule(self):
        b = Assistant()
        c = workspace("low")
        t = b.send(c, "我 17:00 下课，18:40 要回宿舍，想去游泳，泳池确认开放，来不及就散步。")
        self.assertEqual(t["plan"]["backup"]["kind"], "short_walk")
        current = c["current"]
        for text, term in [("刚才的备选是什么？", "走校园小圈"), ("为什么这么安排？", "分钟")]:
            info = b.send(c, text)
            self.assertEqual(info["kind"], "review")
            self.assertEqual(info["trace"], [])
            self.assertIn(term, info["reply"])
            self.assertEqual(c["current"], current)
        t = b.send(c, "临时加课没去")
        self.assertEqual(t["reason"], "conflict")
        self.assertFalse(c["feedback"])

    def test_target_day_record_suppresses_prediction_and_current_feeling_wins(self):
        c = workspace("steady")
        c["diary"].append(dict(day=c["day"], q4=1))
        a = Assistant()
        p = a.send(c, "今天17:00到18:00，想散步")
        self.assertIsNone(p["energy"])
        self.assertEqual(p["plan"]["first"]["kind"], "short_walk")
        self.assertEqual(p["plan"]["reason"], "diary")
        self.assertIn("今天的回顾", p["reply"])
        p = a.send(c, "现在我精神挺好")
        self.assertEqual(p["plan"]["first"]["kind"], "long_walk")
        c["settings"]["mode"] = "off"
        c["facts"] = {}
        p = a.send(c, "今天17:00到18:00，想散步")
        self.assertNotEqual(p["plan"]["reason"], "diary")

    def test_city_change_and_grade_of_indoor_constraint(self):
        b = Assistant()
        c = workspace()
        p = b.send(c, "在上海，下午三点到五点，想散步")
        self.assertEqual(p["weather"]["city"], "上海")
        p = b.send(c, "我其实在杭州，重新安排")
        self.assertEqual(p["weather"]["city"], "杭州")
        p = b.send(c, "不想运动了，最好只在宿舍。")
        self.assertIn(p["plan"]["first"]["kind"], ("read", "rest", "music", "pause"))
        p = b.send(c, "我还是想和朋友一起打球，去操场。")
        self.assertEqual(p["plan"]["first"]["kind"], "basketball")

    def test_weather_includes_numeric_temperature_when_asked(self):
        t = Assistant().send(workspace(), "上海下午五点到六点多少度？天气怎么样？")
        self.assertIn("℃", t["reply"])
        self.assertIn(str(t["weather"]["hours"][0]["temp"]), t["reply"])

    def test_planned_length_and_adjusting_remaining_time(self):
        b = Assistant()
        c = workspace("steady")
        p = b.send(c, "17:00 到 18:40 去游泳。来回各10分钟，换洗30分钟。")
        self.assertEqual(p["plan"]["first"]["travel"], 20)
        p = b.send(c, "现在是17:30，组会时间不变。")
        self.assertEqual(p["plan"]["start"], "17:30")
        self.assertEqual(p["plan"]["end"], "18:40")
        p = b.send(c, "我还剩 35 分钟")
        self.assertEqual(p["plan"]["end"], "18:05")

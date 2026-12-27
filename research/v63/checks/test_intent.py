import unittest


class Turns(unittest.TestCase):
    def read(self, text, facts=None, now="10:00"):
        from campuspause.intent import understand

        return understand(text, facts or {}, now)

    def test_colloquial_times_duration_and_later_corrections(self):
        r = self.read("我五点下课，六点四十前要回来，想游泳放松，实在来不及就自己走走。")
        self.assertEqual(r["action"], "plan_activity")
        a = r["updates"]
        self.assertEqual((a["start"], a["end"], a["activity"]), ("17:00", "18:40", "swim"))
        change = self.read("组会提前二十分钟。", a)
        self.assertEqual(change["updates"]["end"], "18:20")
        m = self.read("往返 20 分钟，换洗 30 分钟，至少游 40 分钟。", a)
        self.assertEqual([m["updates"][k] for k in ["travel", "prep", "duration"]], [20, 30, 40])
        self.assertEqual(self.read("上午九点半到十一点想去看书")["updates"]["end"], "11:00")
        self.assertEqual(self.read("现在有1小时，想走走", now="15:35")["updates"]["end"], "16:35")
        self.assertEqual(self.read("改成18:20前回来", a)["updates"], {"end": "18:20"})

    def test_routes_and_explicit_negative_preferences(self):
        self.assertEqual(self.read("上海下午五点到六点天气怎么样")["action"], "get_weather")
        self.assertEqual(self.read("我今天精力怎么样？")["action"], "forecast_energy")
        self.assertEqual(self.read("和室友闹别扭了，先听我说就好")["action"], "listen")
        self.assertEqual(self.read("太累了，没做完，换一个吧", {"activity": "swim"})["reason"], "tired")
        a = self.read("下午五点到七点不想游泳，想一个人慢跑，不想淋雨。")["updates"]
        self.assertEqual(a["activity"], "run")
        self.assertIn("swim", a["avoid"])
        self.assertEqual(a["company"], "solo")
        self.assertTrue(a["avoid_rain"])
        self.assertEqual(self.read("现在精神很好，想走大圈")["updates"]["preference"], "long")
        self.assertEqual(self.read("今天很累，想在宿舍听音乐。")["updates"]["place"], "inside")
        self.assertEqual(self.read("刚才临时加课，最终没去。")["reason"], "conflict")
        self.assertEqual(self.read("我想换一个，去图书馆复习。")["updates"]["activity"], "study")
        self.assertEqual(self.read("晚上七点我得去开会，想安排下课后的时间")["updates"]["end"], "19:00")

"""End-to-end fictional prompts. Time and place phrases must not change consent."""

from unittest import TestCase

from campuspause.agent import Assistant, workspace
from campuspause.guard import redact


class Conversation(TestCase):
    def setUp(self):
        self.ctx = workspace("low")
        self.ctx["settings"].update(source="clear", mode="full")
        self.bot = Assistant()

    def say(self, text):
        return self.bot.send(self.ctx, text, now="10:00")

    def test_journey_verbs_are_not_extra_activities(self):
        from campuspause.guard import private_context

        for out in (
            "去泳池走八分钟",
            "到泳池得走8分钟",
            "我得走8分钟才能到泳池",
            "骑车去泳池8分钟",
            "从教室走8分钟到泳池",
        ):
            with self.subTest(out=out):
                self.setUp()
                base = "16点到18点想游泳20分钟，泳池已开放，"
                self.assertTrue(private_context(out, out))
                q = self.say(base + out)
                self.assertEqual(q["kind"], "clarify")
                self.assertEqual(self.ctx["facts"]["legs"]["outbound"], 8)
                item = self.say("回来走5分钟")["plan"]["first"]
                self.assertEqual((item["kind"], item["duration"], item["travel"]), ("swim", 20, 13))
        for phrase, total in [("单程走八分钟", 16), ("往返走8分钟", 8), ("路上总共走8分钟", 8)]:
            self.setUp()
            chosen = self.say(base + phrase)["plan"]["first"]
            self.assertEqual(
                (chosen["kind"], chosen["duration"], chosen["travel"]), ("swim", 20, total)
            )

    def test_cycling_records_and_requests(self):
        from campuspause.guard import mentions_measurement

        for phrase in (
            "我骑完车了",
            "我刚骑完单车",
            "我骑了三百米",
            "今天骑车半小时",
            "我已骑完自行车",
            "我骑了半个钟头",
            "我刚骑完自行车回来了",
            "我刚骑完一趟车",
            "我骑了有两公里",
            "我骑完单车回来啦",
            "昨晚从家出发骑车半小时",
            "昨天去程我骑车三公里",
            "昨天出发后步行两公里",
        ):
            self.assertTrue(mentions_measurement(phrase), phrase)
        chosen = self.say("16点到17点有空，我想骑自行车半小时")["plan"]["first"]
        self.assertEqual((chosen["kind"], chosen["duration"]), ("cycle", 30))

    def test_commuting_is_not_the_goal(self):
        for phrase in (
            "骑车去泳池游泳20分钟，去程7分钟，回程7分钟",
            "骑自行车去泳池，单程7分钟，游泳20分钟",
            "骑单车到泳池游泳20分钟，来回各7分钟",
            "去泳池游泳20分钟，来回步行各7分钟",
            "游泳20分钟，去程骑车7分钟，回来骑车7分钟",
        ):
            with self.subTest(phrase=phrase):
                self.setUp()
                chosen = self.say("16点到18点，泳池已开放，我想" + phrase)["plan"]["first"]
                self.assertEqual(
                    (chosen["kind"], chosen["duration"], chosen["travel"], chosen["return_at"]),
                    ("swim", 20, 14, "17:04"),
                )

    def test_degree_then_deadline(self):
        self.say("16点到17点想看书")
        for phrase in ("我想省心一点", "我想舒坦一点"):
            self.say(phrase)
            self.assertEqual(self.ctx["facts"]["start"], "16:00")
        self.say("16:35我就必须出发去上课")
        self.assertEqual((self.ctx["facts"]["start"], self.ctx["facts"]["end"]), ("16:00", "16:35"))

    def test_only_requested_indoor(self):
        for verb in (
            "读17分钟小说",
            "看17分钟书",
            "排17分钟阅读",
            "看课外书17分钟",
            "看小说17分钟",
            "读足17分钟才读",
        ):
            with self.subTest(verb=verb):
                self.setUp()
                t = self.say("在自习室，15点到16点，我只想" + verb + "，不用给别的选项。")
                self.assertIsNone(t["weather"])
                self.assertIsNone(t["plan"]["backup"])
                self.assertEqual(t["plan"]["first"]["kind"], "read")
                self.assertEqual(t["plan"]["first"]["duration"], 17)
                self.assertIn("15:00", t["reply"])
                self.assertIn("15:17", t["reply"])

    def test_partial_walk_and_private_duration(self):
        t = self.say("16:30到17:20，散步，小圈要17分钟。最晚几点从教室出发？")
        self.assertEqual((t["kind"], t["trace"]), ("clarify", []))
        self.assertIn("返程", t["reply"])
        t = self.say("教室去操场8分钟，操场回宿舍11分钟。")
        self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        self.assertIn("16:44", t["reply"])
        self.assertIn("11分钟", redact("操场回宿舍11分钟"))
        self.assertNotIn("513", redact("我在宿舍513，走到篮球馆12分钟。"))

    def test_inbound_needed_no_location(self):
        t = self.say("16:00到17:20想去阅览室读书20分钟，从教室走过去要8分钟。最晚何时离开阅览室？")
        self.assertIn("返程", t["reply"])
        self.assertIsNone(t["plan"])
        t = self.say("从阅览室到校门口要17分钟。")
        self.assertEqual(t["plan"]["first"]["return_at"], "16:45")
        self.assertIn("17:03", t["reply"])
        self.assertIsNone(t["weather"])
        t = self.say("改为返程9分钟。")
        self.assertIn("17:11", t["reply"])
        self.assertEqual(t["plan"]["first"]["travel"], 17)

    def test_pool_budget_not_venue_or_availability(self):
        first = self.say("16:15到17:25，想去游泳30分钟，来得及吗？")
        self.assertEqual(first["kind"], "clarify")
        self.assertIn("泳池", first["reply"])
        t = self.say(
            "泳池开放时间是16点到18点。过去7分钟，回程12分钟，下水前准备4分钟，游完换衣8分钟。"
        )
        o = t["plan"]["first"]
        self.assertEqual((o["total"], o["activity_start"], o["return_at"]), (61, "16:26", "17:16"))
        self.assertEqual((t["plan"]["start"], t["plan"]["end"]), ("16:15", "17:25"))
        t = self.say("17:05前要回去。要是游不了就留在这里看书20分钟。")
        self.assertEqual((t["plan"]["first"]["kind"], t["plan"]["first"]["duration"]), ("read", 20))
        self.assertIn("61", t["reply"])
        self.assertEqual(t["plan"]["first"]["travel"], 0)

    def test_conditional_and_closed(self):
        t = self.say(
            "12点到13点，想去室内泳池游22分钟，过去和回来各8分钟，换衣服下水要3分钟，出来再花7分钟换好。泳池开不开我还没查。"
        )
        self.assertEqual(t["plan"]["first"]["total"], 48)
        self.assertIn("确认泳池开放", t["reply"])
        t = self.say("泳池临时闭馆。我在教学楼自习半小时。")
        self.assertEqual(t["plan"]["first"]["kind"], "study")
        self.assertEqual(t["plan"]["first"]["total"], 30)

    def test_no_silent_shortening(self):
        base = "15点到15:48，已到操场，跑前热身7分钟，跑后拉伸9分钟，想慢跑35分钟"
        t = self.say(base + "，放不下就跑21分钟")
        self.assertEqual(t["plan"]["first"]["duration"], 21)
        for word in ("51", "15:07", "15:28"):
            self.assertIn(word, t["reply"])
        self.setUp()
        t = self.say(base)
        self.assertNotEqual((t["plan"]["first"] or {}).get("kind"), "run")
        t = self.say("不跑了，想原地休息35分钟，不够就歇20分钟。")
        self.assertEqual(t["plan"]["first"]["duration"], 35)
        t = self.say("改成15:30前回来")
        self.assertEqual(t["plan"]["first"]["duration"], 20)

    def test_two_personal_lengths_and_backup(self):
        t = self.say(
            "14:15到15点，走到操场6分钟，从操场去下一间教室8分钟，小圈15分钟，大圈32分钟。想走大圈，来不及就走小圈。最晚几点要从操场去上课？"
        )
        p = t["plan"]
        self.assertEqual((p["first"]["kind"], p["first"]["duration"]), ("short_walk", 15))
        self.assertIn("14:52", t["reply"])
        self.assertIn("大圈", t["reply"])
        self.assertFalse(p["changed_by_model"])

    def test_memory_of_sizes(self):
        t = self.say(
            "14点到15:00都在体育场，不用换衣也不用赶路，慢跑25分钟和散步走18分钟的小圈都行，我更想慢跑，另一个留着备选。"
        )
        self.assertEqual(t["plan"]["backup"]["duration"], 18)
        t = self.say("不跑了，改成走大圈吧，今天大圈我打算走40分钟，只给我这一个。")
        self.assertIsNone(t["plan"]["backup"])
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        t = self.say("现在14:10到14:35有空，走不完大圈就按前面说的小圈来。")
        self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        self.assertEqual(t["plan"]["first"]["total"], 18)

    def test_separate_costs_weather_and_buffer(self):
        self.ctx["settings"]["source"] = "rain"
        t = self.say(
            "16:15到17:30我在教室，想散步25分钟，过去和回来各7分钟。下雨就留在教室读30分钟书。"
        )
        self.assertEqual(t["plan"]["first"]["total"], 30)
        t = self.say("教室17点就得还钥匙，我得提前8分钟收拾，阅读还够吗？")
        self.assertEqual((t["plan"]["first"]["total"], t["plan"]["available"]), (30, 37))
        t = self.say("还钥匙改成16:45，能读足30分钟才读，不够我就坐着歇15分钟。")
        self.assertEqual((t["plan"]["first"]["kind"], t["plan"]["first"]["duration"]), ("rest", 15))

    def test_declines_keep_active_plans_offline(self):
        from copy import deepcopy
        from unittest.mock import Mock

        for phrase in (
            "我今天的精力3分，不要记录。",
            "今天不想写日记，跳过评分。",
            "今天跳过日记和评分。",
            "不想评分也不想被预测。",
            "我今天的精力3分，不要记录到日记里。",
            "这次不打分，先跳过。",
        ):
            self.setUp()
            self.say("16点到17点在阅览室看书25分钟")
            self.bot.provider = Mock()
            self.ctx["settings"]["online"] = True
            before = deepcopy(self.ctx)
            t = self.say(phrase)
            self.assertEqual(t["trace"], [], phrase)
            self.assertEqual(t["kind"], "listen", phrase)
            for key in ("current", "feedback", "diary"):
                self.assertEqual(before[key], self.ctx[key], phrase)
            self.assertFalse(self.bot.provider.mock_calls)
            if "预测" in phrase:
                self.assertTrue(self.ctx["facts"]["skip_forecast"])

    def test_missing_one_pair_and_pool_reference(self):
        t = self.say(
            "15点到16点，我只想去游泳25分钟，泳池确认开放，去程5分钟、返程8分钟，来得及吗？"
        )
        self.assertEqual(t["kind"], "clarify")
        self.assertIn("更衣", t["reply"])
        t = self.say("下水前准备7分钟，收尾6分钟。")
        self.assertEqual(t["plan"]["first"]["total"], 51)
        t = self.say("最晚几点离开泳池？")
        self.assertIn("15:52", t["reply"])
        self.assertNotIn("请先确认泳池", t["reply"])

    def test_pending_leg_is_bound_to_backup(self):
        for answer in ("返程9分钟。", "备选返程9分钟。"):
            self.setUp()
            t = self.say("15点到16点，想自习21分钟，备选看书18分钟，去程4分钟。")
            self.assertIn("备选", t["reply"])
            t = self.say(answer)
            self.assertEqual(t["plan"]["first"]["travel"], 0)
            self.assertEqual(t["plan"]["backup"]["travel"], 13)
            t = self.say("备选返程改成12分钟")
            self.assertEqual(t["plan"]["backup"]["travel"], 16)
            self.assertEqual(t["plan"]["first"]["travel"], 0)

    def test_shared_trip_for_two_lengths(self):
        t = self.say(
            "15点到15:40，想慢跑25分钟，不够就跑15分钟。去程7分钟，返程11分钟，跑前热身4分钟，跑后拉伸3分钟。"
        )
        self.assertEqual(t["plan"]["first"]["total"], 40)
        self.assertEqual(t["plan"]["first"]["duration"], 15)
        self.setUp()
        t = self.say("15点到15:40，已到操场，想散步50分钟，不够就散步26分钟。")
        self.assertEqual(t["plan"]["first"]["duration"], 26)

    def test_budget_errors_and_loop_edits(self):
        t = self.say("16点到17点，想散步15分钟，去程400分钟，返程400分钟。")
        self.assertEqual(t["kind"], "clarify")
        self.assertNotIn("travel", self.ctx["facts"])
        t = self.say("16点到17点，想散步21分钟，宿舍去操场8分钟，操场回宿舍11分钟。最晚几点出发？")
        self.assertIn("16:20", t["reply"])
        self.setUp()
        self.say("15点到16点，已到操场，想走大圈31分钟，不够就走小圈19分钟。")
        t = self.say("改用备选。")
        self.assertEqual(t["plan"]["first"]["duration"], 19)
        self.assertEqual(t["plan"]["first"]["kind"], "short_walk")
        self.assertNotIn("513", redact("宿舍513，去操场8分钟"))

    def test_no_implicit_prediction_on_declining_rating(self):
        self.say("16点到17点在阅览室看书25分钟")
        active = self.ctx["current"]
        t = self.say("我不想写日记，也不想评分，跳过。")
        self.assertEqual((t["trace"], t["kind"], self.ctx["current"]), ([], "listen", active))

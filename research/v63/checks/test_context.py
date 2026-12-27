"""Free-form edits at the public turn boundary. These are development cases."""

import unittest
from campuspause.agent import Assistant, workspace


class Conversation(unittest.TestCase):
    def setUp(self):
        self.ctx = workspace("low")
        self.bot = Assistant()

    def say(self, text):
        return self.bot.send(self.ctx, text, now="10:00")

    def test_clarifying_answers_complete_a_slot_instead_of_replacing_it(self):
        for request, reply, start, end in [
            ("我想读书，五点下课", "六点", "17:00", "18:00"),
            ("今晚八点下课，想自习", "九点半", "20:00", "21:30"),
            ("明天上午七点出发，去散步", "七点四十", "07:00", "07:40"),
            ("明天早上八点前要回来，想自习", "七点一刻", "07:15", "08:00"),
            ("明天晚上有一个半小时，想散步", "八点", "20:00", "21:30"),
            ("明天上午有45分钟，想自习", "七点一刻", "07:15", "08:00"),
            ("明天有空想读书", "八点到九点", "08:00", "09:00"),
        ]:
            with self.subTest(request=request):
                self.ctx = workspace("low")
                self.assertEqual(self.say(request)["kind"], "clarify")
                t = self.say(reply)
                self.assertEqual(t["kind"], "plan")
                self.assertEqual((t["plan"]["start"], t["plan"]["end"]), (start, end))

    def test_protect_explicit_no_and_keep_consent_when_cancelling(self):
        self.say("17:00至18:00想散步，不要查天气，别用我的日记")
        t = self.say("算了，取消这次计划")
        self.assertIsNone(self.ctx["current"])
        self.assertFalse(t["trace"])
        self.assertNotIn("start", self.ctx["facts"])
        self.assertTrue(self.ctx["facts"]["skip_weather"])
        t = self.say("现在有一个半小时，想去走走")
        self.assertEqual(t["plan"]["end"], "11:30")
        self.assertEqual([x["tool"] for x in t["trace"]], ["plan_activity"])
        self.assertIsNone(t["plan"]["replaces"])

    def test_denial_of_a_record_does_not_offer_write_or_replace_plan(self):
        self.say("17:00-18:00看书")
        before = self.ctx["current"]
        for text in (
            "刚才是备选我没去，不要写入",
            "不要记录反馈",
            "不用登记，我没去",
            "我没去，别记下来",
        ):
            with self.subTest(text=text):
                t = self.say(text)
                self.assertNotEqual(t["kind"], "confirm")
                self.assertFalse(t["trace"])
                self.assertEqual(self.ctx["current"], before)
                self.assertIn("未记录", t["reply"])
        t = self.say("上次没去，不要记录，改到17:30到18:10散步")
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(t["plan"]["start"], "17:30")
        self.assertFalse(self.ctx["feedback"])

    def test_negated_activities_and_revised_company(self):
        self.say("现在有1小时，想慢跑")
        t = self.say("今天不跑了，不太想去户外，改去图书馆看书")
        self.assertIn("run", self.ctx["facts"].get("avoid", []))
        self.assertFalse(any(x["outside"] for x in t["plan"]["options"]))
        self.say("还是只想一个人")
        t = self.say("改主意了，想找人聊聊天")
        self.assertEqual(t["plan"]["first"]["kind"], "chat")
        self.assertEqual(self.ctx["facts"]["company"], "together")
        t = self.say("不想找人聊天了，想自己静一静")
        self.assertNotIn("chat", [o["kind"] for o in t["plan"]["options"]])
        self.assertEqual(self.ctx["facts"]["company"], "solo")

    def test_refusal_survives_an_unclear_request(self):
        self.say("17点到18点想散步")
        t = self.say("今天17点到明早9点想走走，别再查天气，也不用精力预测")
        self.assertEqual(t["kind"], "clarify")
        self.assertFalse(t["trace"])
        t = self.say("今天下午3点到4点就好，想散步")
        self.assertEqual([x["tool"] for x in t["trace"]], ["plan_activity"])

    def test_only_named_candidates_and_conditional_abstention(self):
        t = self.say("17点到18点只想游泳，来不及就不安排")
        self.assertIsNone(t["plan"]["first"])
        self.assertIn("30 分钟", t["reply"])
        self.assertIsNone(t["weather"])
        self.assertFalse(self.ctx["current"])
        self.assertEqual(self.say("那就改成听歌吧")["plan"]["first"]["kind"], "music")
        for source, ok in (("clear", True), ("rain", False), ("off", False)):
            self.ctx = workspace()
            self.ctx["settings"]["source"] = source
            t = self.say("现在有40分钟，想散步，如果下雨就不出门了")
            self.assertEqual(bool(t["plan"]["first"]), ok)
            self.assertEqual(bool(t["weather"]), source != "off")
            self.assertTrue(all(x["outside"] for x in t["plan"]["options"]))

    def test_slot_and_costs_do_not_replace_each_other(self):
        for request, start, end, goal, dur in [
            ("17到18点想散步20分钟", "17:00", "18:00", "walk_fixed", 20),
            (
                "晚上7点到八点，打羽毛球20分钟，往返各5分钟，换衣服10分钟",
                "19:00",
                "20:00",
                "badminton",
                20,
            ),
            ("四点到五点，想睡个午觉20分钟", "16:00", "17:00", "rest", 20),
            ("我有90分钟，18:00前要回来，想自习", "16:30", "18:00", "short_study", 10),
            ("17点到18点，室友叫我一起跑步，但我只想在室内听歌", "17:00", "18:00", "music", 10),
            ("今天17:00到18:15，跑步半小时，准备10分钟", "17:00", "18:15", "run", 30),
        ]:
            with self.subTest(request=request):
                self.ctx = workspace("low")
                p = self.say(request)["plan"]
                self.assertIsNotNone(p)
                first = p["first"]
                self.assertEqual(
                    (p["start"], p["end"], first["kind"], first["duration"]),
                    (start, end, goal, dur),
                )

    def test_overflow_is_a_repair_request_not_a_crash_or_replacement(self):
        self.say("17点到18点散步")
        for request in [
            "步行往返800分钟",
            "改为跑步0分钟",
            "现在有30分钟，读书13小时",
            "想自习，预留800分钟",
            "17点到25点想看书",
        ]:
            with self.subTest(request=request):
                t = self.say(request)
                self.assertEqual(t["kind"], "clarify")
                self.assertFalse(t["trace"])

    def test_calendar_updates_do_not_turn_classes_into_free_time(self):
        self.say("今天14:00-16:00想散步")
        for text in ("14点到15点有课", "14:00-15:00要上课", "14到15点我有一节课"):
            with self.subTest(text=text):
                t = self.say(text)
                self.assertEqual(t["plan"]["first"]["timeline"][0]["start"], "15:00")
                self.assertEqual(t["plan"]["end"], "16:00")
        self.ctx = workspace("low")
        t = self.say("我今天14:00-15:00有课，帮我安排散步")
        self.assertEqual(t["kind"], "clarify")
        self.assertFalse(t["trace"])
        self.assertEqual(self.say("14:00到16:00")["plan"]["agenda"]["available"], 60)

    def test_exclusive_is_not_inverted_and_removes_old_fallback(self):
        self.say("17:00到18:00散步，备选听歌")
        for text, kinds in (
            ("除了散步都不要", {"short_walk", "long_walk"}),
            ("只能走小圈", {"short_walk"}),
            ("只允许看书", {"short_read", "read"}),
            ("除了听歌，其他都不想要", {"music"}),
        ):
            with self.subTest(text=text):
                plan = self.say(text)["plan"]
                self.assertEqual({o["kind"] for o in plan["options"]}, kinds)

    def test_added_class_and_negative_edit_preserve_meeting(self):
        for message in (
            "不要取消组会",
            "不取消组会，时间不变",
            "组会不要提前10分钟",
            "先别把组会取消",
        ):
            with self.subTest(message=message):
                self.ctx = workspace()
                self.say("今天下午两点到五点散步，中间两点到三点组会")
                self.say(message)
                self.assertEqual(
                    self.ctx["facts"]["agenda"]["blocks"],
                    [{"name": "组会", "start": "14:00", "end": "15:00"}],
                )
                p = self.say("另外三点到四点上课")["plan"]
                self.assertEqual(len(p["agenda"]["blocks"]), 2)
                self.assertEqual(p["agenda"]["slot_start"], "16:00")
                self.assertEqual(p["end"], "17:00")

    def test_cancel_empty_plan_closes_undo_and_feedback(self):
        self.say("现在有40分钟，想散步，不行就看书")
        self.say("改为只想散步，来不及就不安排")
        self.assertFalse(self.say("那我现在只有十分钟")["plan"]["first"])
        self.say("取消这个计划")
        self.assertEqual(self.say("撤销上次修改")["kind"], "clarify")
        self.assertIsNone(self.ctx["current"])
        self.assertFalse(self.ctx["facts"])

    def test_consent_denials_take_precedence(self):
        for text in (
            "我不允许查天气，不允许读取日记",
            "不需要查天气，也不需要用日记",
            "请勿查询天气或读取我的日记",
            "别查天气和日记",
            "日记和天气都不许用",
        ):
            with self.subTest(text=text):
                self.ctx = workspace("low")
                for t in (self.say("现在有40分钟想散步，" + text), self.say("再帮我重排")):
                    self.assertEqual([a["tool"] for a in t["trace"]], ["plan_activity"])
        self.say("不允许查天气")
        self.assertTrue(self.ctx["facts"]["skip_weather"])
        self.say("现在允许查天气")
        self.assertFalse(self.ctx["facts"]["skip_weather"])

    def test_cancel_is_independent_of_declining_feedback(self):
        for text in (
            "取消这次计划，别记录反馈",
            "不要记录反馈，取消当前计划",
            "这次计划取消",
            "请撤销刚才的计划",
        ):
            with self.subTest(text=text):
                self.ctx = workspace("low")
                self.say("现在有40分钟想散步")
                t = self.say(text)
                self.assertIsNone(self.ctx["current"])
                self.assertFalse(t["trace"])
        self.say("现在有40分钟想散步")
        for text in ("今天没去，不需要记录反馈", "请别把这次记为完成了"):
            t = self.say(text)
            self.assertFalse(t["trace"])
            self.assertNotEqual(t["kind"], "confirm")

    def test_period_and_denial_survive_follow_up(self):
        for first, next_text, start, end in [
            ("明天上午七点出发，想散步", "七点半吧", "07:00", "07:30"),
            ("明天早上六点半，想散步", "七点一刻前回来", "06:30", "07:15"),
            ("今晚八点半下课，想看书", "九点半前回来", "20:30", "21:30"),
            ("明天晚上想散步", "八点到九点", "20:00", "21:00"),
            ("明天上午有45分钟，想看书", "七点半左右", "07:30", "08:15"),
            ("明晚八点到九点想散步", "改为晚上七点半出发", "19:30", "21:00"),
            ("明天晚上想散步", "八点半", "20:30", "21:00"),
        ]:
            with self.subTest(first=first, next_text=next_text):
                self.ctx = workspace()
                self.say(first)
                t = self.say(next_text)
                if t["kind"] == "clarify" and next_text == "八点半":
                    t = self.say("九点")
                p = t["plan"]
                self.assertIsNotNone(p)
                self.assertEqual((p["start"], p["end"]), (start, end))
        self.say("不要用日记，别查天气")
        t = self.say("现在有40分钟想散步，不可以查天气，不可以使用模型")
        self.assertFalse(t["weather"] or t["energy"])

    def test_preserve_period_outside_immediate_pair_and_correct_explicit_opt_in(self):
        for clock, first, end in (("上午", "07:00", "07:30"), ("晚上", "19:00", "19:30")):
            self.ctx = workspace()
            self.say("明天" + clock + "想散步")
            self.say("七点")
            p = self.say("七点半")["plan"]
            self.assertEqual((p["start"], p["end"]), (first, end))
        self.ctx = workspace()
        self.say("明天晚上八点到十点安排散步")
        p = self.say("八点到九点上课")["plan"]
        self.assertEqual(p["agenda"]["slot_start"], "21:00")
        self.assertEqual(p["agenda"]["blocks"][0]["start"], "20:00")
        for variant in ("改为只允许看书", "只能看书", "只要看书"):
            self.ctx = workspace()
            self.say("现在有40分钟，不想看书")
            self.assertEqual(
                {o["kind"] for o in self.say(variant)["plan"]["options"]}, {"read", "short_read"}
            )

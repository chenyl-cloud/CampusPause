"""V6 timeline, constraints and a single live plan across chat, form and feedback."""

import json
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory

from campuspause.agent import Assistant, workspace
from campuspause.remote import DeepSeek
from campuspause.service import Service, change_settings, read_form
from checks.test_remote import intent, response

DEMO = "17 点下课，先写 30 分钟报告。17:40 到 18:00 组会，散会后想走走，下雨就看书。18:40 前回来，留 10 分钟。"


class DailyPlanning(unittest.TestCase):
    def setUp(self):
        self.ctx = workspace("low")
        self.ctx["settings"].update(mode="off", source="clear")
        self.bot = Assistant()

    def chat(self, text):
        return self.bot.send(self.ctx, text, now="16:30")

    def check(self, t, title, back, available):
        p = t["plan"]
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(p["id"], t["trace"][-1]["id"])
        self.assertEqual(p["id"] if title else None, self.ctx["current"])
        self.assertEqual(p["available"], available)
        a = p["agenda"]
        self.assertEqual((a["start"], a["end"], a["buffer"]), ("17:00", "18:40", 10))
        self.assertEqual(sum(r["minutes"] for r in a["segments"]), 100)
        self.assertEqual(sum(r["minutes"] for r in a["segments"] if r["type"] == "buffer"), 10)
        self.assertEqual(a["segments"][0]["label"], "写报告")
        self.assertEqual(a["segments"][1]["minutes"], 10)
        for x, y in zip(a["segments"], a["segments"][1:]):
            self.assertEqual(x["end"], y["start"])
        if title:
            self.assertEqual((p["first"]["kind"], p["first"]["return_at"]), (title, back))
            self.assertIn(back, t["reply"])
            self.assertTrue(all(o["return_at"] <= a["slot_end"] for o in p["options"]))
            self.assertTrue(all(o["timeline"][0]["start"] == a["slot_start"] for o in p["options"]))
            self.assertEqual(
                p["first"]["return_at"],
                next(r["end"] for r in a["segments"] if r["type"] == "activity"),
            )
        else:
            self.assertIsNone(p["first"])
            self.assertIsNone(p["backup"])
            self.assertIn("活动", t["reply"])
        return p

    def test_six_changes_in_one_conversation_and_form(self):
        t = self.chat(DEMO)
        p = self.check(t, "long_walk", "18:30", 30)
        self.assertEqual((t["weather"]["start"], t["weather"]["end"]), ("18:00", "18:30"))
        self.assertEqual(p["backup"]["kind"], "read")
        self.assertIn("组会", t["reply"])
        change_settings(self.ctx, {"mode": "full"}, False)
        t = self.chat("用刚才的条件重新安排")
        second = self.check(t, "short_walk", "18:20", 30)
        self.assertTrue(second["changed_by_model"])
        self.assertEqual(second["energy_id"], t["energy"]["id"])
        self.assertGreater(t["energy"]["probability"], 0.4)
        t = self.chat("我现在精神很好")
        third = self.check(t, "long_walk", "18:30", 30)
        self.assertEqual(third["replaces"], second["id"])
        self.assertEqual(third["reason"], "feeling")
        change_settings(self.ctx, {"source": "rain"}, False)
        t = self.chat("不指定长短，恢复自动排序，重新安排")
        self.assertTrue(t["weather"]["wet"])
        fourth = self.check(t, "short_read", "18:10", 30)
        self.assertIn("降水", t["reply"])
        t = self.chat("组会延长十五分钟")
        fifth = self.check(t, "short_read", "18:25", 15)
        self.assertIsNone(t["weather"])
        self.assertNotIn("降水", t["reply"])
        self.assertIn("15 分钟", t["reply"])
        self.assertEqual(fifth["replaces"], fourth["id"])
        with self.assertRaises(ValueError):
            self.bot.confirm(self.ctx, fourth["id"], "done", confirmed=True)
        facts = deepcopy(self.ctx["facts"])
        facts["agenda"]["blocks"][0]["end"] = "18:30"
        t = self.bot.arrange(self.ctx, read_form(facts))
        self.check(t, None, None, 0)
        self.assertEqual([x["tool"] for x in t["trace"]], ["plan_activity"])
        self.assertEqual(fifth["agenda"]["slot_start"], "18:15")
        self.assertFalse(self.ctx["feedback"])
        with self.assertRaises(ValueError):
            self.bot.confirm(self.ctx, fifth["id"], "done", confirmed=True)

    def test_crossing_or_adjacent_meetings_do_not_create_fake_time(self):
        t = self.chat(
            "17:00下课，先写报告30分钟，组会17:40-18:00，18:00至18:10班会，17:55到18:05例会，最后想看书。18:40之前回来，留10分钟"
        )
        p = t["plan"]
        self.assertEqual(p["available"], 20)
        a = p["agenda"]
        self.assertEqual(len(a["blocks"]), 3)
        self.assertEqual(a["slot_start"], "18:10")
        self.assertEqual(p["first"]["return_at"], "18:30")
        self.assertTrue(a["clashes"])
        self.assertIn("重叠", t["reply"])
        self.assertEqual(sum(x["minutes"] for x in a["segments"] if x["type"] == "fixed"), 30)

    def test_no_silent_loss_of_task_or_join_across_blocks(self):
        t = self.chat(DEMO.replace("30 分钟报告", "45 分钟报告"))
        self.assertIsNone(t["plan"]["first"])
        self.assertIn("写报告", t["reply"])
        self.assertIn("还差 5 分钟", t["reply"])
        self.assertFalse(self.ctx["current"])
        self.assertIsNone(t["weather"])
        t = self.chat("报告改成40分钟")
        self.assertEqual(t["plan"]["first"]["return_at"], "18:30")
        self.assertEqual(t["plan"]["available"], 30)
        t = self.chat("组会延长到18:30")
        self.assertIsNone(t["plan"]["first"])
        t = self.chat("组会再延长5分钟")
        self.assertIsNone(t["plan"]["first"])
        self.assertIn("预留", t["reply"])

    def test_calendar_ambiguity_and_multiple_required_tasks_need_clarification(self):
        for text in (
            DEMO.replace("报告。", "报告，还要做20分钟作业。"),
            DEMO.replace("17:40 到 18:00", "17:40 到 01:00"),
            "17:00 到 17:40，18:00 到 18:40 想散步",
            "17点下课，先写报告，17:40到18点组会，18:40前想散步",
        ):
            with self.subTest(text):
                t = self.chat(text)
                self.assertEqual(t["kind"], "clarify")
                self.assertFalse(t["trace"])
                self.assertFalse(self.ctx["current"])
        self.assertIn("分钟", t["reply"])

    def test_adjust_change_date_and_cancel_meeting_without_leaking_costs(self):
        self.chat(DEMO.replace("下雨就看书", "下雨就看书12分钟，往返6分钟"))
        t = self.chat("组会延长10分钟")
        self.assertEqual(t["plan"]["first"]["return_at"], "18:30")
        self.assertEqual(t["plan"]["backup"]["return_at"], "18:28")
        t = self.chat("撤销刚才的改约")
        self.assertEqual(t["plan"]["agenda"]["slot_start"], "18:00")
        t = self.chat("组会取消了，重新安排")
        self.assertFalse(t["plan"]["agenda"]["blocks"])
        self.assertEqual(t["plan"]["available"], 60)
        t = self.chat("明天16点到17点想散步")
        self.assertNotIn("agenda", self.ctx["facts"])
        self.assertNotIn("agenda", t["plan"])

    def test_no_provider_access_to_task_and_no_override_of_host_costs(self):
        calls = []

        def fake(req):
            info = json.loads(req["messages"][-1]["content"])
            calls.append(info)
            if "tools" in req:
                return intent(
                    "plan_activity",
                    activity="walk",
                    duration=30,
                    start="17:40",
                    use=[],
                    evidence={"duration": "写30分钟报告", "start": "17:40"},
                )
            return response(
                {
                    "id": info["id"],
                    "text": "先{主选}，用{时长}，{返回}回来。{依据}。也可{备选}，{备返}回来。",
                }
            )

        self.bot = Assistant(provider=DeepSeek(transport=fake))
        self.ctx["settings"].update(mode="full", online=True)
        t = self.chat(DEMO)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("报告", str(calls))
        self.assertNotIn("17:40", str(calls))
        self.assertEqual(t["engine"], "deepseek")
        self.assertNotIn("duration", self.ctx["facts"])
        self.check(t, "short_walk", "18:20", 30)

    def test_form_constraints_and_independent_copies(self):
        for agenda in (
            {"blocks": "now"},
            {"blocks": [{"name": "<x>", "start": "12:00", "end": "14:00"}]},
            {"blocks": [], "task": {"name": "写报告", "duration": True}},
            {"blocks": [], "after": 1},
        ):
            with self.subTest(agenda):
                with self.assertRaises(ValueError):
                    read_form(dict(start="17:00", end="18:30", activity="read", agenda=agenda))
        with TemporaryDirectory() as home:
            service = Service(home, offline=True)
            ctx = service.read("student", "demo")
            ctx = service.change(
                "student", dict(op="example", name="agenda", space="demo", revision=ctx["revision"])
            )
            old = ctx["current"]
            self.assertEqual(ctx["facts"]["agenda"]["task"]["duration"], 30)
            f = dict(start="17:00", end="18:40", activity="walk", alternative="read", buffer=10)
            ctx = service.change(
                "student", dict(op="arrange", facts=f, space="demo", revision=ctx["revision"])
            )
            self.assertNotEqual(ctx["current"], old)
            self.assertEqual(ctx["turns"][-1]["plan"]["available"], 30)
            self.assertEqual(ctx["turns"][-1]["plan"]["replaces"], old)
            ctx = service.change(
                "student",
                dict(
                    op="arrange", facts=dict(f, agenda=None), space="demo", revision=ctx["revision"]
                ),
            )
            self.assertNotIn("agenda", ctx["turns"][-1]["plan"])

    def test_time_spelling_and_partial_requests_keep_requirements(self):
        for text in (
            "下午5点下课，先写半小时报告。5:40到6:00开组会，6:40前回来，散会后散步，下雨就看书，留10分钟。",
            "下午五点下课，先写报告半小时。五点四十到六点组会，散会后散步，下雨就看书，六点四十前回来，留十分钟。",
            "17点下课，组会从17点40开到18点。会前要写报告30分钟，散会后散步，18:40前回来。留10分钟。",
            "17点下课，先写报告30分钟。17:40有组会，18:00散会，之后去散步，18:40前回来，留10分钟。",
        ):
            with self.subTest(text):
                self.setUp()
                p = self.check(self.chat(text), "long_walk", "18:30", 30)
                self.assertEqual(p["agenda"]["blocks"][0]["start"], "17:40")
        self.setUp()
        t = self.chat("17点下课，先写报告，18:40前回来，想散步")
        self.assertEqual(t["kind"], "clarify")
        self.assertFalse(t["trace"])
        t = self.chat("30分钟")
        self.assertEqual(t["plan"]["agenda"]["slot_start"], "17:30")
        self.assertEqual(t["plan"]["first"]["return_at"], "18:00")

    def test_live_conversation_never_schedules_in_the_past(self):
        c = workspace("personal", day="2026-12-26")
        self.bot.send(c, DEMO, now="09:00")
        t = self.bot.send(c, "我现在有点累，重新安排", now="18:04")
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(t["plan"]["agenda"]["slot_start"], "18:04")
        self.assertEqual(t["plan"]["available"], 26)
        self.assertIn("原计划", t["reply"])
        self.assertFalse(c["feedback"])
        t = self.bot.send(c, "再调整一下", now="18:30")
        self.assertIsNone(t["plan"]["first"])
        self.assertIsNone(c["current"])
        late = self.bot.send(workspace("personal"), DEMO, now="18:04")
        self.assertEqual(late["kind"], "clarify")
        self.assertFalse(late["trace"])

    def test_weather_timeout_and_forecast_unavailable_during_a_real_schedule(self):
        self.ctx["settings"].update(source="timeout", mode="full")
        self.ctx["diary"] = []
        t = self.chat(DEMO)
        self.assertEqual(t["weather"]["attempts"], 2)
        self.assertIn("天气未确认", t["reply"])
        self.assertEqual(t["plan"]["first"]["kind"], "read")
        self.assertIsNone(t["energy"])
        self.assertFalse(t["plan"]["changed_by_model"])
        self.assertEqual(t["forecast_status"], "missing")
        old = t["plan"]["id"]
        change_settings(self.ctx, {"source": "clear"}, False)
        t = self.chat("重新安排")
        self.assertEqual(t["plan"]["replaces"], old)
        self.assertNotEqual(t["plan"]["id"], old)

    def test_random_timeline_uses_each_minute_at_most_once(self):
        from campuspause.planning import plan
        from campuspause.clock import clock, minutes
        from random import Random

        rng = Random(42)
        for i in range(1200):
            begin = 600
            end = begin + rng.randrange(45, 210)
            events = []
            for _ in range(rng.randrange(1, 6)):
                start = rng.randrange(begin, end)
                events.append(
                    dict(name="组会", start=clock(start), end=clock(start + rng.randrange(1, 65)))
                )
            facts = dict(
                start=clock(begin),
                end=clock(end),
                activity="walk",
                alternative="read",
                buffer=rng.randrange(0, 20),
                agenda=dict(
                    blocks=events,
                    after=bool(i % 2),
                    task=dict(name="写报告", duration=rng.randrange(1, 45), before=bool(i % 3)),
                ),
            )
            p = plan(facts, None, dict(wet=False))
            a = p["agenda"]
            cursor = begin
            for seg in a["segments"]:
                self.assertEqual(minutes(seg["start"]), cursor)
                cursor += seg["minutes"]
                self.assertEqual(minutes(seg["end"]), cursor)
            self.assertEqual(cursor, end)
            if a["issue"]:
                self.assertFalse(p["options"])
            for o in p["options"]:
                start = minutes(o["timeline"][0]["start"])
                back = minutes(o["return_at"])
                self.assertLessEqual(back + facts["buffer"], end)
                self.assertEqual(back - start, o["total"])
                self.assertGreaterEqual(start, minutes(a["task"]["end"]))
                for b in events:
                    self.assertTrue(back <= minutes(b["start"]) or start >= minutes(b["end"]))

    def test_meeting_before_after_and_largest_gap_remain_separate(self):
        t = self.chat("17点下课，17:50到18:10组会，组会前想散步，18:50前回来，留10分钟")
        p = t["plan"]
        self.assertEqual((p["available"], p["first"]["return_at"]), (50, "17:30"))
        self.assertEqual((t["weather"]["start"], t["weather"]["end"]), ("17:00", "17:50"))
        t = self.chat("改到散会后散步")
        self.assertEqual(t["plan"]["first"]["return_at"], "18:40")
        t = self.chat("不要求会后，任意空档都行")
        self.assertEqual(t["plan"]["first"]["return_at"], "17:30")
        t = self.chat("组会延长10分钟")
        self.assertEqual(t["plan"]["first"]["return_at"], "17:30")
        self.setUp()
        p = self.chat(DEMO.replace("散会后", "组会前"))["plan"]
        self.assertEqual(p["available"], 10)
        self.assertLessEqual(p["first"]["return_at"], "17:40")
        self.assertEqual(p["agenda"]["task"]["end"], "17:30")
        self.assertEqual(p["first"]["kind"], "short_read")
        with self.assertRaises(ValueError):
            read_form(
                dict(
                    start="15:00",
                    end="16:00",
                    activity="rest",
                    agenda={"blocks": [], "before": True, "after": True},
                )
            )

    def test_multiple_tasks_and_withdrawn_tasks_are_not_positive_requests(self):
        for phrase in (
            "先写25分钟报告，再写20分钟作业",
            "先写报告20分钟，然后复习30分钟",
            "先写作业15分钟，再整理10分钟笔记",
        ):
            with self.subTest(phrase):
                self.setUp()
                t = self.chat(DEMO.replace("先写 30 分钟报告", phrase))
                self.assertEqual(t["kind"], "clarify")
                self.assertIn("优先", t["reply"])
                self.assertFalse(t["trace"])
        for phrase in ("报告不用写了", "先别写报告了", "取消写报告", "不用再写报告了"):
            with self.subTest(phrase):
                self.setUp()
                self.chat(DEMO)
                t = self.chat(phrase + "，重新安排")
                self.assertIsNone(t["plan"]["agenda"]["task"])
                self.assertEqual(t["plan"]["available"], 30)
        self.setUp()
        p = self.chat(DEMO.replace("先写", "不要先写"))["plan"]
        self.assertIsNone(p["agenda"]["task"])
        self.setUp()
        t = self.chat(DEMO.replace("先写 30 分钟报告", "得先完成半个小时的报告"))
        self.assertEqual(t["plan"]["agenda"]["task"]["duration"], 30)
        self.assertEqual(t["plan"]["agenda"]["task"]["name"], "写报告")

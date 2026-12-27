"""State-transition tests. All dates, messages and device states are synthetic."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from campuspause.agent import Assistant, workspace
from campuspause.clock import ZONE
from campuspause.service import Conflict, Service

OWNER = "a" * 48
TODAY = datetime(2026, 12, 24, 21, 0, tzinfo=ZONE)
MIXED = "记一下今天体力2分，运动半小时。明天16:00到17:00散步，留10分钟"


class Conversation(unittest.TestCase):
    def setUp(self):
        self.c, self.bot = workspace("empty"), Assistant()

    def send(self, msg):
        return self.bot.send(self.c, msg)

    def test_undated_rows_and_conflicts(self):
        today = self.c["day"]
        self.assertFalse(self.send("睡眠质量4分，体力3分").get("draft"))
        self.assertEqual(self.send("今天的")["draft"], dict(day=today, q2=4, q4=3))
        t = self.send("情绪精力2分，社交一小时")
        self.assertEqual(t["draft"], dict(day=today, q2=4, q4=3, q5=2, q6_6=3))
        self.assertNotIn("q6_7", self.send("运动四十分钟")["draft"])
        self.assertEqual(self.c["segments"][today]["q6_7"]["minutes"], [40])
        self.assertEqual(
            self.send("两项都是全天总数")["draft"],
            dict(day=today, q2=4, q4=3, q5=2, q6_6=3),
        )
        # Only one pending episode. A reference to two cannot consume it.
        self.assertEqual(self.c["segments"][today]["q6_7"]["minutes"], [40])
        self.assertEqual(self.send("全天运动四十分钟")["draft"]["q6_7"], 2)
        t = self.send("专注4分，体力改为2分")
        self.assertEqual(t["draft"]["q4"], 2)
        self.assertEqual(self.c["draft_changes"][today]["q4"], [3, 2])
        self.send("补记昨天，体力4分")
        self.assertFalse(self.send("睡眠3分").get("draft"))
        self.assertEqual(self.c["drafts"][today]["q2"], 4)
        self.assertEqual(self.send("昨天")["draft"]["q2"], 3)
        self.assertFalse(self.c["diary"])

    def test_duration_report_alongside_next_day(self):
        t = self.send("今天运动半小时，社交45分钟。明天17点到18点，想散步")
        self.assertEqual(t["draft"], dict(day=self.c["day"]))
        segments = self.c["segments"][self.c["day"]]
        self.assertEqual(segments["q6_7"]["minutes"], [30])
        self.assertEqual(segments["q6_6"]["minutes"], [45])
        self.assertNotIn("duration", self.c["facts"])
        self.assertEqual(t["plan"]["start"], "17:00")
        t = self.send("今天没运动，心情2分，明天下午四点到五点想看书")
        self.assertNotEqual(t["draft"].get("q6_7"), 1)
        self.assertEqual(t["draft"]["q5"], 2)
        self.assertEqual(self.send("今天没有步行和其他活动")["draft"]["q6_7"], 1)
        self.assertEqual(self.c["facts"]["activity"], "read")

    def test_explicit_fractional_hours_are_converted_before_binning(self):
        t = self.send("今天运动0.5小时，社交了1.5小时。明天16:00到17:00想看书")
        self.assertEqual(t["draft"], dict(day=self.c["day"]))
        segments = self.c["segments"][self.c["day"]]
        self.assertEqual(segments["q6_7"]["minutes"], [30])
        self.assertEqual(segments["q6_6"]["minutes"], [90])
        self.assertEqual(t["plan"]["start"], "16:00")
        self.assertFalse(self.c["diary"])
        self.assertNotIn("q6_6", self.send("今天社交0.75小时")["draft"])
        self.assertEqual(self.send("今天全天社交0.75小时")["draft"]["q6_6"], 2)

    def test_pause_and_discard(self):
        self.send("今天体力4分")
        self.send("跳过日记，直接安排明天16点到17点散步")
        self.assertFalse(self.c["facts"].get("skip_forecast"))
        self.assertTrue(self.c["current"])
        self.assertFalse(self.send("专注2分").get("draft"))
        self.assertNotIn("q3", self.c["drafts"][self.c["day"]])
        self.assertEqual(self.send("继续今天的日记")["draft"]["q4"], 4)
        self.send("放弃今天的草稿")
        self.assertFalse(self.c.get("drafts"))
        self.assertFalse(any(t.get("draft") for t in self.c["turns"]))

    def test_clear_recovery_requires_context(self):
        self.send("我现在很累，只想聊聊")
        self.assertEqual(self.c["facts"]["feeling"], "tired")
        self.send("刚才心情很低落，听我说")
        self.send("好多了")
        self.assertEqual(self.c["facts"]["feeling"], "tired")
        self.assertEqual(self.c["facts"]["mood"], "down")
        self.send("心情好多了")
        self.assertNotEqual(self.c["facts"].get("mood"), "down")
        self.send("好多了")
        self.assertNotIn(self.c["facts"].get("feeling"), ("good", "tired"))
        self.send("16点到17点想散步，有点累，少走点")
        t = self.send("我没那么累了，还是走大圈吧")
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        self.assertNotIn(self.c["facts"].get("feeling"), ("good", "tired"))

    def test_followup_period_in_a_sentence(self):
        for reply, result in [
            ("我是说下午。", "15:00"),
            ("我的意思是上午", "03:00"),
            ("我指下午呀", "15:00"),
            ("刚才说的是凌晨", "03:00"),
        ]:
            self.c = workspace("empty")
            self.send("明天三点到四点，想在室内看小说。")
            for vague in (
                "我是说下午吗？",
                "我可能是说下午",
                "我指的不是下午",
                "我是说下午还是上午？",
            ):
                self.assertFalse(self.send(vague)["plan"])
            plan = self.send(reply)["plan"]
            self.assertEqual(
                (plan["start"], self.c["facts"]["activity"]), (result, "read"), reply
            )

    def test_ambiguous_diary_change_requires_an_explicit_choice(self):
        for reply, value in [("用新值", 2), ("保留原值", 4), ("专注改为2分", 2)]:
            self.c = workspace("empty")
            self.send("今天体力5分，专注4分")
            t = self.send("再补一下，专注2分")
            self.assertEqual(t["draft"]["q3"], 4)
            self.assertRegex(t["reply"], "专注.*4.*2.*[？?]")
            self.assertEqual(self.send(reply)["draft"]["q3"], value)
            self.assertFalse(self.c["diary"])

    def test_mixed_changes_and_multiple_unresolved_values(self):
        self.send("今天体力5分，专注4分，运动两小时")
        t = self.send("专注3分，体力2分，睡眠4分，运动半小时")
        self.assertEqual(t["draft"], dict(q3=4, q4=5, q2=4, day=self.c["day"]))
        self.assertTrue(self.c["segments"][self.c["day"]]["q6_7"]["ambiguous"])
        self.assertIsNone(self.send("用新值").get("draft"))
        t = self.send("专注改为3分，体力4分")
        self.assertEqual(t["draft"]["q3"], 3)
        self.assertEqual(t["draft"]["q4"], 5)
        self.assertFalse(self.c["diary"])

    def test_conflict_after_resuming_choosing_a_date_or_adding_a_plan(self):
        for route in (
            ("昨天专注3分", "专注2分", "今天"),
            ("暂停今天的草稿", "今天专注2分", "继续今天的日记"),
            ("今天专注2分，明天下午三点到四点想看书",),
        ):
            self.c = workspace("empty")
            self.send("今天专注4分")
            for item in route:
                t = self.send(item)
            self.assertEqual(t["draft"]["q3"], 4)
            self.assertRegex(t["reply"], r"专注.*4.*2.*用哪个")
            if len(route) == 1:
                self.assertEqual(t["plan"]["start"], "15:00")
            self.assertEqual(self.send("用新值？")["draft"]["q3"], 4)
            self.assertEqual(self.send("用新值")["draft"]["q3"], 2)
            self.assertFalse(self.c["diary"])

    def test_cross_day_clock_resolution(self):
        for answer, expected in [("下午", "16:00"), ("凌晨", "04:00"), ("上午", "04:00")]:
            self.c = workspace("empty")
            t = self.send("明天四点到五点，想走走")
            self.assertEqual(t["kind"], "clarify")
            self.assertFalse(t["trace"])
            self.assertIsNone(self.send("我没想好")["plan"])
            self.assertEqual(self.send(answer)["plan"]["start"], expected)
        for value in ("明天04:00到05:00散步", "明天上午四点到五点散步", "明天四点到五点睡午觉"):
            self.c = workspace("empty")
            self.assertEqual(self.send(value)["kind"], "plan", value)

    def test_oral_correction_preserves_same_plan(self):
        self.send("今天体力3分。明天13点到15点想散步")
        plan = self.c["current"]
        t = self.send("刚才填错了，今天体力其实是4分")
        self.assertEqual(t["draft"]["q4"], 4)
        self.assertEqual(self.c["draft_changes"][self.c["day"]]["q4"], [3, 4])
        self.assertEqual(self.c["current"], plan)

    def test_preserve_pause_until_explicit_continuation(self):
        day = self.c["day"]
        self.send("今天体力4分")
        self.send("跳过日记")
        self.send("专注2分")
        for answer in ("今天", "今天专注2分"):
            t = self.send(answer)
            self.assertFalse(t.get("draft"))
            self.assertIn("继续", t["reply"])
            self.assertIn(day, self.c["paused"])
            self.assertNotIn("q3", self.c["drafts"][day])
        self.assertEqual(self.send("继续今天的日记")["draft"], dict(day=day, q4=4, q3=2))

    def test_period_needs_unambiguous_choice(self):
        self.send("今天体力3分。明天四点到五点散步")
        for s in ("下午还是上午？", "下午也许吧，没想好", "我没想好", "是下午吗", "不是上午"):
            t = self.send(s)
            self.assertFalse(t["plan"], s)
            self.assertFalse(t["trace"], s)
            self.assertTrue(self.c.get("period_window"))
        t = self.send("下午不行，改上午吧")
        self.assertEqual(t["plan"]["start"], "04:00")
        self.assertTrue(t.get("provisional"))
        self.assertFalse(self.c.get("period_window"))

    def test_completion_and_explicit_no_more_plans(self):
        for refusal in (
            "别给我推荐了",
            "不用再帮我安排",
            "不需要重排",
            "请勿再规划",
            "先不安排了，明天再说",
            "先别推荐了",
            "不再推荐了",
            "不想再安排活动了",
        ):
            self.c = workspace("empty")
            pid = self.send("16点到17点走小圈")["plan"]["id"]
            t = self.send("小圈走完了，还是有点累，" + refusal)
            self.assertEqual(t["reason"], "done", refusal)
            self.assertEqual(t["followup_feeling"], "tired")
            self.assertFalse(t.get("followup"), refusal)
            self.bot.confirm(self.c, pid, "done", confirmed=True, followup_feeling="tired")
            self.assertFalse(self.c["current"])

    def test_an_explicit_replacement_after_refusal_stays_in_scope(self):
        self.send("16点到17点走小圈")
        t = self.send("小圈走完了，还是有点累，别再推荐散步，改为读书")
        self.assertEqual(t["followup"]["updates"]["activity"], "read")
        self.assertIn("walk", t["followup"]["updates"]["avoid"])
        self.assertEqual(t["followup_feeling"], "tired")

    def test_no_new_request_when_describing_completion(self):
        pid = self.send("16点到17点走小圈")["plan"]["id"]
        t = self.send("小圈走完了，还是有点累，别记录")
        self.assertEqual(self.c["current"], pid)
        self.assertNotIn("feeling", self.c["facts"])
        self.assertFalse(t.get("for_plan"))
        self.assertFalse(t["trace"])
        t = self.send("小圈走完了，没那么累了")
        self.assertEqual(t["reason"], "done")
        self.assertFalse(t.get("followup"))
        self.bot.confirm(self.c, pid, "done", confirmed=True)
        self.assertIsNone(self.c["current"])

    def test_feeling_attaches_to_confirmation_not_next_request(self):
        pid = self.send("16点到17点走小圈")["plan"]["id"]
        t = self.send("小圈走完了，还是有点累，接下来安排读书")
        self.assertEqual(t["followup_feeling"], "tired")
        self.assertNotIn("feeling", t["followup"]["updates"])
        self.assertNotIn("feeling", self.c["facts"])
        self.bot.confirm(self.c, pid, "done", confirmed=True, followup_feeling="tired")
        self.assertEqual(self.c["facts"]["feeling"], "tired")
        self.assertEqual(len(self.c["feedback"]), 1)
        self.assertEqual(self.c["turns"][-1]["plan"]["first"]["kind"], "short_read")

    def test_feedback_binds_actual_variant(self):
        first = self.send("16点到17点想走大圈")
        self.assertEqual(first["plan"]["backup"]["kind"], "short_walk")
        t = self.send("小圈走完了，还是有点累")
        self.assertEqual(t["choice"], "backup")
        self.assertNotIn("feeling", self.c["facts"])
        args = dict(choice="backup", followup_feeling="tired")
        with self.assertRaises(ValueError):
            self.bot.confirm(self.c, t["for_plan"], "done", confirmed=False, **args)
        self.bot.confirm(self.c, t["for_plan"], "done", confirmed=True, **args)
        self.assertEqual(self.c["facts"]["feeling"], "tired")
        self.assertEqual(self.c["feedback"][0]["activity"], "short_walk")
        self.assertNotIn("followup_feeling", self.c["feedback"][0])
        with self.assertRaises(ValueError):
            self.bot.confirm(self.c, t["for_plan"], "done", confirmed=True, **args)
        self.assertEqual(len(self.c["feedback"]), 1)
        self.assertFalse(self.c["diary"])


class SaveAndRefresh(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Service(Path(folder.name))
        self.now = TODAY
        for source in ("campuspause.clock", "campuspause.service", "campuspause.agent"):
            p = patch(source + ".local_now", side_effect=lambda: self.now)
            p.start()
            self.addCleanup(p.stop)
        self.c = self.app.read(OWNER, "personal")
        self.do("settings", values=dict(mode="light"))

    def request(self, op, **kwargs):
        if op == "entry":
            kwargs.setdefault(
                "draft_version", self.c.get("draft_versions", {}).get(kwargs["row"]["day"])
            )
        return dict(op=op, space="personal", revision=self.c["revision"], **kwargs)

    def do(self, op, **kwargs):
        self.c = self.app.change(OWNER, self.request(op, **kwargs))
        return self.c["turns"][-1] if self.c["turns"] else {}

    def test_form_and_chat_resume_keep_old_score_until_user_chooses(self):
        day = self.c["day"]
        self.do("chat", text="今天体力4分，专注2分")
        self.do("draft", day=day, action="pause")
        self.do("chat", text="今天专注3分")
        self.assertEqual(self.c["drafts"][day]["q3"], 2)
        self.do("draft", day=day, action="resume")
        self.assertNotIn("resume_note", self.c)
        self.assertEqual(self.c["draft_changes"][day]["q3"], [2, 3])
        self.assertEqual(self.c["drafts"][day]["q3"], 2)
        self.assertFalse(self.c["diary"])
        self.do("entry", row=dict(day=day, q3=3, q4=4))
        self.assertEqual(self.c["diary"][0]["q3"], 3)

    def test_saved_row_runs_once_and_supersedes(self):
        self.do("chat", text=MIXED)
        old = self.c["current"]
        self.assertFalse(self.c["turns"][-1]["energy"])
        self.assertFalse(self.c["diary"])
        row = self.c["drafts"][self.c["day"]]
        post = self.request("entry", row=row)
        t = self.do("entry", row=row)
        self.assertEqual(t["plan"]["replaces"], old)
        self.assertNotEqual(self.c["current"], old)
        self.assertTrue(t["energy"])
        self.assertEqual(self.c["facts"]["buffer"], 10)
        self.assertNotIn(row["day"], self.c["drafts"])
        with self.assertRaises(Conflict):
            self.app.change(OWNER, post)
        self.assertEqual(len(self.c["diary"]), 1)

    def test_suspended_replaced_or_revoked_never_refresh(self):
        for reply in ("跳过日记", "不要预测", "改成看书", "如果明天下雨怎么办", "取消计划"):
            self.do("new")
            row = self.do("chat", text=MIXED)["draft"]
            self.do("chat", text=reply)
            n = len(self.c["turns"])
            if reply == "跳过日记":
                with self.assertRaisesRegex(ValueError, "暂停"):
                    self.do("entry", row=row)
                self.assertFalse(self.c["diary"])
                self.do("draft", day=row["day"], action="resume")
            self.do("entry", row=row)
            self.assertEqual(len(self.c["turns"]), n, reply)

    def test_standalone_query_lifetime(self):
        day = self.c["day"]
        self.do("entry", row={"day": day, "q4": 2})
        for op, changes in (
            ("entry", {"row": {"day": day, "q4": 4}}),
            ("settings", {"values": {"mode": "auto"}}),
            ("delete_entry", {"day": day}),
        ):
            q = self.do("chat", text="看看明天的精力预测")
            self.assertTrue(q["energy"])
            self.assertFalse(q.get("outdated"))
            self.do(op, **changes)
            self.assertTrue(self.c["turns"][-1].get("outdated"))
            self.assertTrue(self.c["turns"][-1]["energy"])  # original trace stays intact

    def test_save_is_durable_before_a_single_refresh(self):
        self.do("remember", enabled=True)
        row = self.do("chat", text=MIXED)["draft"]
        post = self.request("entry", row=row)
        entered, release = Event(), Event()

        def slow(*args, **kwargs):
            entered.set()
            release.wait(3)
            raise RuntimeError("synthetic error")

        with (
            patch.object(self.app.bot, "refresh_saved", side_effect=slow) as refresh,
            ThreadPoolExecutor(2) as pool,
        ):
            future = pool.submit(self.app.change, OWNER, post)
            self.assertTrue(entered.wait(2))
            try:
                self.assertEqual(self.app.records.read(OWNER)["diary"], [row])
                with self.assertRaises(Conflict):
                    self.app.change(OWNER, post)
            finally:
                release.set()
            c = future.result(timeout=3)
            self.assertEqual(refresh.call_count, 1)
        self.assertEqual(c["diary"], [row])
        self.assertIn("未更新", c["turns"][-1]["reply"])
        self.assertFalse(c["current"])

    def test_change_in_flight_wins_and_refresh_is_discarded(self):
        row = self.do("chat", text=MIXED)["draft"]
        post = self.request("entry", row=row)
        entered, release = Event(), Event()
        original = self.app.bot.refresh_saved

        def slow(*args):
            value = original(*args)
            entered.set()
            release.wait(4)
            return value

        with (
            patch.object(self.app.bot, "refresh_saved", side_effect=slow),
            ThreadPoolExecutor(2) as pool,
        ):
            future = pool.submit(self.app.change, OWNER, post)
            self.assertTrue(entered.wait(2))
            try:
                self.c = self.app.read(OWNER, "personal")
                self.do("settings", values={"mode": "off"})
            finally:
                release.set()
            result = future.result(timeout=3)
        self.assertEqual(result["settings"]["mode"], "off")
        self.assertFalse(result["current"])
        self.assertEqual(result["diary"], [row])

    def test_reuse_fresh_weather_only_and_preserve_conditions(self):
        from campuspause.weather import fixture

        calls = []
        self.app.bot.weather_request = lambda url: (
            calls.append(url) or fixture(self.c["tomorrow"], False)
        )
        self.do("settings", values=dict(source="live"))
        t = self.do(
            "chat",
            text="记一下今天体力2分。明天16点到17点想散步，往返8分钟，跑步和游泳不要，预留10分钟",
        )
        self.assertEqual(len(calls), 1)
        before = self.c["facts"].copy()
        after = self.do("entry", row=t["draft"])
        self.assertEqual(len(calls), 1)
        self.assertTrue(after["weather"]["cached"])
        self.assertEqual(before, self.c["facts"])
        self.assertEqual(after["weather"]["attempts"], 0)
        self.assertNotEqual(after["weather"]["id"], t["weather"]["id"])

    def test_resume_cannot_occupy_a_fixed_meeting_or_buffer(self):
        t = self.do(
            "chat",
            text="明天17点下课，先写30分钟报告，17:40到18:00组会，散会后想走一圈，18:50前回来，留10分钟，别查天气",
        )
        self.assertEqual(t["plan"]["first"]["kind"], "stretch")
        self.now = TODAY + timedelta(hours=20, minutes=44)
        self.c = self.app.read(OWNER, "personal")
        self.assertEqual(
            self.c["resume"],
            dict(day="2026-12-25", start="18:00", end="18:40", activity="stretch"),
        )
        t = self.do("resume", confirmed=True)
        self.assertEqual(t["plan"]["start"], "18:00")
        self.assertLessEqual(t["plan"]["first"]["return_at"], "18:40")

    def test_midnight_expires_confirmation_and_restores_only_the_window(self):
        self.do("chat", text="明天16点到17点想散步，有点累，别查天气，别用日记")
        old = self.c["current"]
        self.now = TODAY + timedelta(hours=19, minutes=15)
        self.c = self.app.read(OWNER, "personal")
        self.assertFalse(self.c["current"])
        self.assertEqual(set(self.c["resume"]), {"day", "start", "end", "activity"})
        self.assertNotIn("feeling", self.c["facts"])
        self.assertTrue(self.c["facts"]["skip_weather"])
        with self.assertRaises(ValueError):
            self.do("feedback", plan_id=old, confirmed=True, reason="done")
        t = self.do("resume", confirmed=True)
        self.assertNotEqual(t["plan"]["id"], old)
        self.assertEqual(t["plan"]["start"], "16:15")
        self.assertNotIn("resume", self.c)
        self.assertEqual([r["tool"] for r in t["trace"]], ["plan_activity"])

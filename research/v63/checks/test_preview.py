"""User-facing what-if comparisons are read-only until an explicit reschedule."""

from copy import deepcopy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from campuspause.agent import Assistant, workspace
from campuspause.service import EXAMPLES, Service, Conflict


class Preview(unittest.TestCase):
    def setUp(self):
        self.bot = Assistant()
        self.c = workspace("low")
        self.c["settings"]["mode"] = "full"
        self.plan = self.bot.send(self.c, EXAMPLES["agenda"][3])
        self.assertEqual(self.plan["plan"]["first"]["kind"], "short_walk")

    def test_compare_preserves_original_plan_and_logs_real_evidence(self):
        for text, kind, start, expected in [
            ("如果组会延长 15 分钟会怎么样？", "short_read", "18:15", "meeting"),
            ("要是下雨怎么办？", "short_read", "18:00", "rain"),
            ("假设现在精神很好呢", "long_walk", "18:00", "fresh"),
            ("试算关闭预测的情况", "long_walk", "18:00", "baseline"),
            ("试算提前 28 分钟返回", None, "18:00", "deadline"),
        ]:
            with self.subTest(text=text):
                before = deepcopy(self.c)
                t = self.bot.send(self.c, text)
                self.assertEqual(t["kind"], "preview")
                self.assertIsNone(t["plan"])
                self.assertEqual(t["preview"]["base_id"], self.plan["plan"]["id"])
                self.assertEqual(t["preview"]["change"], expected)
                self.assertEqual(t["preview"]["after"]["kind"], kind)
                self.assertEqual(t["preview"]["after"]["start"], start)
                self.assertEqual([x["tool"] for x in t["trace"]], ["preview_plan"])
                self.assertIn("未改", t["reply"])
                self.assertEqual(
                    {k: v for k, v in before.items() if k != "turns"},
                    {k: v for k, v in self.c.items() if k != "turns"},
                )
                self.assertEqual(before["turns"], self.c["turns"][:-1])

    def test_apply_resolves_reference_against_current_revision(self):
        with TemporaryDirectory() as d:
            service = Service(d, offline=True)
            c = service.read("test", "demo")

            def do(op, **kw):
                nonlocal c
                c = service.change("test", dict(space="demo", revision=c["revision"], op=op, **kw))
                return c["turns"][-1]

            real = do("example", name="agenda")
            old = c["current"]
            before = deepcopy(c["facts"])
            t = do("chat", text="先试算：组会延长15分钟")
            self.assertEqual(c["facts"], before)
            self.assertEqual(c["current"], old)
            for wrong in ({"trial_id": t["id"]}, {"trial_id": "X", "confirmed": True}):
                with self.assertRaises(ValueError):
                    do("apply_preview", **wrong)
            new = do("apply_preview", trial_id=t["id"], confirmed=True)
            self.assertEqual(new["plan"]["replaces"], old)
            self.assertNotEqual(c["current"], old)
            self.assertEqual(c["facts"]["agenda"]["blocks"][0]["end"], "18:15")
            self.assertEqual(new["plan"]["first"]["return_at"], t["preview"]["after"]["return_at"])
            self.assertFalse(c["feedback"])
            self.assertEqual(
                do("chat", text="撤销上次改约")["plan"]["first"]["return_at"],
                real["plan"]["first"]["return_at"],
            )
            with self.assertRaises(ValueError):
                do("apply_preview", trial_id=t["id"], confirmed=True)
            trial = do("chat", text="如果下雨怎么办？")
            with self.assertRaises(ValueError):
                do("apply_preview", trial_id=trial["id"], confirmed=True)
            before = c["revision"]
            trial = do("chat", text="试算提前10分钟返回")
            with self.assertRaises(Conflict):
                service.change(
                    "test",
                    dict(
                        op="apply_preview",
                        space="demo",
                        trial_id=trial["id"],
                        confirmed=True,
                        revision=before,
                    ),
                )
            do("chat", text="为什么这样排")
            with self.assertRaises(ValueError):
                do("apply_preview", trial_id=trial["id"], confirmed=True)
            self.assertEqual(c["facts"]["end"], "18:40")

    def test_no_live_services_and_no_effect_after_cancel(self):
        self.bot.provider = Mock()
        self.c["settings"]["online"] = True
        self.bot.weather_request = Mock()
        current = self.c["current"]
        for text in ("试算明天北京", "试算提前0分钟返回", "假如组会延长五千分钟呢"):
            self.assertEqual(self.bot.send(self.c, text)["kind"], "clarify")
        for text in (
            "试算假设有雨",
            "试算如果我现在感觉很累",
            "如果提前十分钟返回呢",
            "试算不参考预测",
        ):
            self.assertEqual(self.bot.send(self.c, text)["kind"], "preview")
            self.assertEqual(current, self.c["current"])
        self.assertFalse(self.bot.provider.mock_calls)
        self.assertFalse(self.bot.weather_request.mock_calls)
        self.assertFalse(self.c["facts"].get("skip_forecast"))
        self.bot.send(self.c, "取消当前安排")
        self.assertEqual(self.bot.send(self.c, "试算如果有雨")["kind"], "clarify")
        self.assertFalse(self.c["current"])

    def test_every_hypothesis_is_read_only_even_when_unsupported(self):
        self.bot.provider = Mock()
        self.c["settings"]["online"] = True
        self.bot.weather_request = Mock()
        for text, expected in (
            ("请问如果组会延长15分钟会怎么样", "preview"),
            ("假设精神很好", "preview"),
            ("只想知道组会延长15分钟会怎样，先别改约。", "preview"),
            ("模拟一下组会延长15分钟会怎么样", "preview"),
            ("我想知道如果组会延长15分钟会怎么样？", "preview"),
            ("先不改约，如果组会延长15分钟会怎么样？", "preview"),
            ("不参考预测，如果组会延长15分钟会怎样？", "clarify"),
            ("假设组会延长15分钟，下雨就看书", "clarify"),
            ("假设精神很好，下雨就看书", "clarify"),
            ("假设组会延长15分钟", "preview"),
            ("如果组会延长15分钟，会不会来不及？", "preview"),
            ("假设提前10分钟返回", "preview"),
            ("要是组会延长15分钟？", "preview"),
            ("试算不查天气的情况", "clarify"),
            ("试算不参考预测，并且下雨", "clarify"),
            ("试算不要联网", "clarify"),
            ("试算组会延长15分钟，先不要查天气", "clarify"),
            ("试算一下如果我昨天身体精力2分会怎样", "clarify"),
            ("试算下雨，那我心率88会影响吗", "clarify"),
            ("试算组会延长15分钟", "preview"),
            ("确认改约", "clarify"),
            ("试算组会延长15分钟", "preview"),
            ("不改了，保留原计划", "clarify"),
        ):
            with self.subTest(text=text):
                c = deepcopy(self.c)
                t = self.bot.send(c, text)
                self.assertEqual(t["kind"], expected)
                if "88" in text:
                    self.assertNotIn("88", t["question"])
                c["turns"].pop()
                self.assertEqual(self.c, c)
                self.c["turns"].append(t)
        self.assertFalse(self.bot.provider.mock_calls)
        self.assertFalse(self.bot.weather_request.mock_calls)

    def test_conditional_new_plan_is_a_real_plan(self):
        for source, outside in (("clear", True), ("rain", False)):
            c = workspace()
            c["settings"]["source"] = source
            t = self.bot.send(c, "如果下雨就看书，不下雨就散步，17点到18点可以吗？")
            self.assertEqual(t["plan"]["first"]["outside"], outside)
            self.assertTrue(c["current"])

    def test_expired_observation_is_not_forwarded_to_later_slot(self):
        c = workspace()
        c["settings"]["source"] = "off"
        self.bot.send(c, "10点下课，10:05到10:20组会，散会后想走走，外面没下雨。11:30前回来。")
        t = self.bot.send(c, "试算组会延长15分钟")
        self.assertIn("天气未知", t["reply"])
        real = self.bot.apply_preview(c, t["id"], confirmed=True)
        self.assertEqual(t["preview"]["after"]["return_at"], real["plan"]["first"]["return_at"])
        self.assertFalse(real["plan"]["first"]["outside"])

    def test_same_day_stale_confirmation_is_atomic(self):
        from unittest.mock import patch
        from datetime import datetime

        for question, trial in (
            ("18:38下课，想读书。20:03前回来。", "试算提前10分钟返回"),
            ("18:38下课，18:50到19:20组会，散会后想看书，20:03前回来。", "试算组会延长15分钟"),
        ):
            c = workspace("personal")
            self.bot.send(c, question, now="18:18")
            t = self.bot.send(c, trial, now="18:18")
            self.assertEqual(t["kind"], "preview")
            snapshot = deepcopy(c)
            with patch(
                "campuspause.agent.local_now",
                return_value=datetime.fromisoformat(c["day"] + "T20:08"),
            ):
                with self.assertRaises(ValueError):
                    self.bot.apply_preview(c, t["id"], confirmed=True)
                self.assertEqual(c, snapshot)
                self.assertEqual(self.bot.send(c, trial)["kind"], "clarify")
                self.assertEqual(c["current"], snapshot["current"])

    def test_observation_expires_from_original_observation_not_current_clock(self):
        from datetime import datetime
        from unittest.mock import patch

        c = workspace("personal")
        c["settings"]["source"] = "off"
        self.bot.send(
            c, "10点下课，10:05到10:20组会，散会后想走走，外面没下雨。11:30前回来。", now="10:00"
        )
        t = self.bot.send(c, "试算组会延长15分钟", now="10:18")
        self.assertIn("天气未知", t["reply"])
        with patch(
            "campuspause.agent.local_now", return_value=datetime.fromisoformat(c["day"] + "T10:19")
        ):
            actual = self.bot.apply_preview(c, t["id"], confirmed=True)
        self.assertEqual(t["preview"]["after"]["return_at"], actual["plan"]["first"]["return_at"])
        self.assertFalse(actual["plan"]["first"]["outside"])

    def test_if_new_slot_or_fallback_only_does_not_block_real_plans(self):
        t = self.bot.send(workspace(), "如果17点到18点有空，想阅读，帮忙安排一下")
        self.assertEqual(t["plan"]["first"]["kind"], "read")
        self.bot.send(self.c, "将组会延长15分钟，如果下雨就看书")
        self.assertEqual(self.c["facts"]["agenda"]["blocks"][0]["end"], "18:15")

    def test_elapsed_time_never_carries_to_tomorrow(self):
        from datetime import datetime
        from unittest.mock import patch

        c = workspace("personal")
        self.bot.send(
            c, "10点下课，10:05到10:20组会，散会后想走走，外面没下雨。11:30前回来。", now="10:00"
        )
        t = self.bot.send(c, "试算组会延长5分钟", now="10:08")
        with patch(
            "campuspause.agent.local_now", return_value=datetime.fromisoformat(c["day"] + "T10:08")
        ):
            self.bot.apply_preview(c, t["id"], confirmed=True)
        self.assertNotIn("as_of", c["facts"])
        result = self.bot.send(
            c, "明天8点下课，8:10到8:30组会，散会后想走走。9:30前回来。", now="10:08"
        )
        self.assertEqual(result["plan"]["agenda"]["slot_start"], "08:30")

    def test_shift_to_imminent_slot_can_use_same_observation(self):
        c = workspace()
        c["settings"]["source"] = "off"
        self.bot.send(c, "10点下课，10:30到10:45组会，想走走，外面没下雨。11:30前回来。")
        t = self.bot.send(c, "试算提前20分钟返回")
        self.assertEqual(t["preview"]["after"]["kind"], "long_walk")
        actual = self.bot.apply_preview(c, t["id"], confirmed=True)
        self.assertEqual(t["preview"]["after"]["return_at"], actual["plan"]["first"]["return_at"])

    def test_when_confirmation_cannot_resolve_keep_previous_plan(self):
        from datetime import datetime
        from unittest.mock import patch

        c = workspace("personal")
        self.bot.send(
            c,
            "17点下课，先写30分钟报告。17:40到18:00组会，散会后想看书，18:40前回来，留10分钟。",
            now="16:55",
        )
        t = self.bot.send(c, "试算提前70分钟返回", now="17:05")
        self.assertIsNone(t["preview"]["after"]["kind"])
        original = deepcopy(c)
        with patch(
            "campuspause.agent.local_now", return_value=datetime.fromisoformat(c["day"] + "T17:05")
        ):
            with self.assertRaises(ValueError):
                self.bot.apply_preview(c, t["id"], confirmed=True)
        self.assertEqual(c, original)

    def test_trial_does_not_evict_the_base_after_sixty_turns(self):
        with TemporaryDirectory() as d:
            service = Service(d, offline=True)
            c = service.read("test", "demo")

            def do(op, **kw):
                nonlocal c
                c = service.change("test", dict(space="demo", revision=c["revision"], op=op, **kw))

            do("example", name="agenda")
            plan = c["current"]
            for i in range(61):
                do("chat", text="试算组会延长15分钟")
            self.assertEqual(c["current"], plan)
            self.assertEqual(len(c["turns"]), 60)
            do("apply_preview", trial_id=c["turns"][-1]["id"], confirmed=True)
            self.assertEqual(c["turns"][-1]["plan"]["replaces"], plan)

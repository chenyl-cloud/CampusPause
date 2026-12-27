"""The local form and the same request in chat use the same timing engine."""

import unittest
from copy import deepcopy
from unittest.mock import patch as mock_patch
from campuspause.weather import weather
from tempfile import TemporaryDirectory
from pathlib import Path

from campuspause.service import Service


class TripForm(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Service(Path(tmp.name), offline=True)
        self.state = self.app.read("local", "demo")
        self.apply("new")
        self.trip = dict(
            activity="swim",
            start="15:00",
            end="16:45",
            pool="open",
            duration=27,
            buffer=5,
            legs=dict(outbound=8, inbound=13, before=6, after=9),
            pool_hours=dict(start="15:20", end="16:20"),
            latest="leave",
        )

    def apply(self, op, **values):
        self.state = self.app.change(
            "local", dict(space="demo", revision=self.state["revision"], op=op, **values)
        )
        return self.state["turns"][-1] if self.state["turns"] else None

    def test_round_trip_and_confirmation(self):
        p = self.apply("arrange", facts=self.trip)["plan"]
        o = p["first"]
        self.assertEqual((o["travel"], o["prep"], o["total"], o["wait"]), (21, 15, 63, 12))
        self.assertEqual(
            (o["activity_start"], o["activity_end"], o["return_at"]), ("15:26", "15:53", "16:15")
        )
        self.assertEqual((o["latest_depart"], o["latest_leave"]), ("15:30", "16:20"))
        t = self.apply("chat", text="如果提前20分钟返回呢？")
        self.assertEqual(t["preview"]["after"]["return_at"], "16:15")
        self.assertEqual(self.state["current"], p["id"])
        t = self.apply("apply_preview", trial_id=t["id"], confirmed=True)
        self.assertEqual(t["plan"]["first"]["latest_leave"], "16:07")
        self.assertEqual(self.state["facts"]["legs"], self.trip["legs"])

    def test_consistent_chat_and_form(self):
        o = self.apply("arrange", facts=self.trip)["plan"]["first"]
        self.apply("new")
        p = self.apply(
            "chat",
            text="15点到16:45想游泳27分钟，泳池15:20到16:20开放，去程8分钟，返程13分钟，下水前准备6分钟，游完后更衣9分钟，留5分钟。最晚几点离开泳池？",
        )["plan"]
        self.assertEqual(o, p["first"])
        # The default backup is a walk. Its weather is relevant to that option alone.
        self.assertTrue(p["backup"]["outside"])
        self.assertIsNotNone(self.state["turns"][-1]["weather"])
        only = self.apply("arrange", facts=dict(self.trip, no_backup=True))
        self.assertIsNone(only["plan"]["backup"])
        self.assertIsNone(only["weather"])

    def test_changed_option_on_refresh_is_not_an_accepted_edit(self):
        o = self.apply(
            "arrange",
            facts=dict(
                self.trip,
                end="17:00",
                duration=30,
                legs=dict(outbound=8, inbound=14, before=6, after=9),
                no_backup=True,
            ),
        )
        self.assertIsNone(o["weather"])
        t = self.apply("chat", text="如果提前40分钟返回呢？")
        self.assertFalse(t["preview"]["after"]["kind"])
        self.assertFalse(t["preview"]["can_apply"])
        before = deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.apply("apply_preview", trial_id=t["id"], confirmed=True)
        self.assertEqual(self.app.read("local", "demo"), before)

    def test_never_substitute_a_different_activity_during_final_confirmation(self):
        self.apply("arrange", facts=dict(activity="walk", start="15:00", end="16:30", duration=35))
        t = self.apply("chat", text="如果提前10分钟返回呢？")
        self.assertTrue(t["preview"]["can_apply"])
        before = deepcopy(self.state)

        def changed(**kw):
            return weather(**{**kw, "source": "rain"})

        with mock_patch("campuspause.agent.weather", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "未保存"):
                self.apply("apply_preview", trial_id=t["id"], confirmed=True)
        self.assertEqual(self.app.read("local", "demo"), before)

    def test_explicit_no_alternatives_then_restore(self):
        small = dict(activity="read", start="15:00", end="15:20", duration=30)
        self.assertFalse(self.apply("arrange", facts=dict(small, no_backup=True))["plan"]["first"])
        self.assertTrue(self.apply("arrange", facts=dict(small, no_backup=False))["plan"]["first"])
        self.apply("chat", text="15点到16点想看书30分钟，不要备选。")
        self.assertTrue(
            self.apply("arrange", facts=dict(small, end="16:00", no_backup=False))["plan"]["backup"]
        )

    def test_conflicting_turn_never_silently_changes_budget(self):
        for text in (
            "往返20分钟，去程8分钟，返程14分钟",
            "准备收尾共20分钟，下水前准备8分钟，游完更衣14分钟",
        ):
            self.apply("new")
            t = self.apply("chat", text="15点到17点，想游泳30分钟，" + text)
            self.assertEqual(t["kind"], "clarify")
            self.assertIn("分段", t["reply"])
            self.assertFalse(t["trace"])

    def test_malformed_leg_and_venue_are_atomic(self):
        self.apply("arrange", facts=self.trip)
        for patch in (
            dict(legs={"inbound": 8}),
            dict(legs={"address": "here"}),
            dict(legs=None),
            dict(legs={"inbound": True, "outbound": 4}),
            dict(travel=19),
            dict(prep=77),
            dict(legs={"inbound": 407, "outbound": 500}),
            dict(pool_hours={"start": "15:35"}),
            dict(pool_hours={}),
            dict(pool_hours={"start": "16:35", "end": "15:30"}),
            dict(pool_hours="15:01"),
            dict(pool_hours={"start": "14:00", "end": "16:00", "owner": "a"}),
            dict(activity="study"),
            dict(latest="sometimes"),
            dict(shorter=31),
            dict(shorter=0),
            dict(no_backup=2),
            dict(no_backup=True, alternative="walk"),
            dict(exclusive=0),
            dict(walk_loop="chai"),
            dict(walk_loop="short_walk"),
        ):
            with self.subTest(patch=patch):
                snapshot = deepcopy(self.state)
                with self.assertRaises(ValueError):
                    self.apply("arrange", facts=dict(self.trip, **patch))
                self.assertEqual(self.app.read("local", "demo")["revision"], snapshot["revision"])
                self.assertEqual(self.app.read("local", "demo")["current"], snapshot["current"])

    def test_promote_and_edit_the_same_backup_in_one_turn(self):
        for method in ("改为游泳", "用备选", "选备选方案"):
            for extra, n, parts in [
                ("往返14分钟", 14, {"before": 7, "after": 8}),
                ("返程改为15分钟", 27, {"outbound": 12, "inbound": 15, "before": 7, "after": 8}),
            ]:
                with self.subTest(method=method, extra=extra):
                    self.apply("new")
                    t = self.apply(
                        "chat",
                        text="15点到17点，想看书23分钟，备选游泳28分钟，去程12分钟，返程9分钟，下水前准备7分钟，游完后更衣8分钟，泳池15:20到16:30开放。",
                    )
                    self.assertEqual(t["plan"]["backup"]["kind"], "swim")
                    t = self.apply("chat", text=method + "，" + extra + "。")
                    self.assertEqual(t["kind"], "plan")
                    o = t["plan"]["first"]
                    self.assertEqual((o["duration"], o["prep"], o["travel"]), (28, 15, n))
                    self.assertEqual(self.state["facts"]["legs"], parts)
                    self.assertNotEqual(self.state["facts"].get("alternative"), "swim")

    def test_select_named_backup_and_revise_one_leg(self):
        for text, n in (("用备选，收尾改为12分钟。", 19), ("选备选方案，准备改成5分钟。", 13)):
            self.apply("new")
            self.apply(
                "chat",
                text="15点到17点，想看书23分钟，去程6分钟，返程7分钟，备选游泳28分钟，去程12分钟，返程9分钟，下水前准备7分钟，游完后更衣8分钟，泳池15:20到16:30开放。",
            )
            self.assertEqual(self.apply("chat", text=text)["plan"]["first"]["prep"], n)

    def test_explicit_prep_split_and_date_on_venue(self):
        t = self.apply("chat", text="15点到17点，想游泳24分钟，准备8分钟，收尾11分钟。")
        self.assertEqual(
            [x["minutes"] for x in t["plan"]["first"]["timeline"]], [10, 8, 24, 11, 10]
        )
        t = self.apply("chat", text="泳池明天15:40到16:40开放。")
        self.assertEqual(self.state["facts"]["when"], "tomorrow")
        self.assertIsNone(t["plan"])
        self.assertEqual(t["kind"], "clarify")
        o = self.apply("chat", text="那就15点到17点游泳。")["plan"]
        self.assertEqual(o["day"], self.state["tomorrow"])
        self.assertEqual(o["first"]["timeline"][0]["start"], "15:30")

    def test_meeting_survives_a_city_and_form_change(self):
        self.apply("chat", text="15点到17点，想看书25分钟，中间有个组会。")
        for city in ("上海", "北京"):
            self.assertEqual(
                self.apply("chat", text=f"15点到16:50自习30分钟，{city}。")["kind"], "clarify"
            )
            self.assertEqual(self.state["facts"].get("pending_event"), "组会")

    def test_update_prep_or_finish_independently(self):
        self.apply("arrange", facts=self.trip)
        for text, minutes in (
            ("收尾改为12分钟。", 18),
            ("准备改成3分钟。", 15),
            ("准备和收尾共18分钟。", 18),
        ):
            t = self.apply("chat", text=text)
            self.assertEqual(t["plan"]["first"]["prep"], minutes)
        self.assertEqual(self.state["facts"]["legs"], {"outbound": 8, "inbound": 13})

    def test_hidden_detail_only_carried_with_same_scope(self):
        self.apply("arrange", facts=self.trip)
        simple = dict(
            activity="swim", start="15:00", end="16:40", duration=27, buffer=5, travel=21, prep=15
        )
        o = self.apply("arrange", facts=dict(simple, city="上海"))["plan"]["first"]
        self.assertEqual(o["activity_start"], "15:26")
        self.assertEqual(self.state["facts"]["legs"], self.trip["legs"])
        self.apply("arrange", facts=dict(simple, travel=12, pool_hours=None, latest="none"))
        self.assertNotIn("outbound", self.state["facts"].get("legs", {}))
        self.assertNotIn("pool_hours", self.state["facts"])
        self.assertNotIn("latest", self.state["facts"])

    def test_switching_loops_never_replaces_the_other_duration(self):
        self.apply(
            "chat", text="今天15点到17点想散步，优先走大圈32分钟，来不及就走小圈13分钟，往返6分钟。"
        )
        self.apply(
            "arrange",
            facts=dict(
                activity="walk",
                walk_loop="short_walk",
                duration=13,
                start="15:00",
                end="17:00",
                travel=6,
            ),
        )
        self.assertEqual(self.state["facts"]["walk_history"], dict(long_walk=32, short_walk=13))
        t = self.apply("chat", text="那还是走大圈。")
        self.assertEqual(t["plan"]["first"]["return_at"], "15:38")

    def test_loop_choice_and_short_fallback(self):
        self.apply(
            "chat", text="16点到17点在操场，想走大圈32分钟，来不及就走小圈15分钟，往返0分钟。"
        )
        p = self.apply(
            "arrange",
            facts=dict(activity="walk", start="16:00", end="16:21", travel=0, duration=32),
        )["plan"]
        self.assertEqual((p["first"]["kind"], p["first"]["duration"]), ("short_walk", 15))
        p = self.apply(
            "arrange",
            facts=dict(
                activity="walk",
                start="16:00",
                end="17:21",
                travel=0,
                duration=17,
                walk_loop="short_walk",
            ),
        )["plan"]
        self.assertEqual((p["first"]["kind"], p["first"]["duration"]), ("short_walk", 17))
        p = self.apply(
            "arrange",
            facts=dict(
                activity="study",
                start="16:10",
                end="16:40",
                duration=35,
                shorter=22,
                no_backup=True,
            ),
        )["plan"]
        self.assertEqual(p["first"]["duration"], 22)
        self.assertIsNone(p["backup"])

    def test_clear_open_status_if_form_removes_the_opening_hours(self):
        self.apply("arrange", facts=self.trip)
        self.apply(
            "arrange", facts=dict(activity="read", start="14:00", end="15:20", pool_hours=None)
        )
        self.assertNotIn("pool_hours", self.state["facts"])
        self.assertNotEqual(self.state["facts"].get("pool"), "open")
        p = self.apply("arrange", facts=dict(activity="swim", start="12:00", end="14:00"))["plan"]
        self.assertIn("请先确认泳池开放", p["first"]["conditions"])

    def test_pool_notes_are_never_locked_to_yesterday(self):
        self.apply("arrange", facts=self.trip)
        self.apply("chat", text="明天同一时段，想游泳。")
        self.assertNotIn("pool_hours", self.state["facts"])
        self.assertNotIn("pool", self.state["facts"])

    def test_same_day_form_keeps_unresolved_event(self):
        self.apply("chat", text="15点到17点，想看书25分钟，中间有个组会。")
        t = self.apply(
            "arrange", facts=dict(activity="read", duration=25, start="15:00", end="16:50")
        )
        self.assertEqual(t["kind"], "clarify")
        t = self.apply(
            "arrange",
            facts=dict(
                activity="read",
                duration=25,
                start="15:00",
                end="16:50",
                agenda={"blocks": [{"name": "组会", "start": "15:30", "end": "16:00"}]},
            ),
        )
        self.assertEqual(t["plan"]["available"], 50)

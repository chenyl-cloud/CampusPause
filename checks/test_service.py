import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

A = "a" * 48
B = "b" * 48


class LocalWorkspaces(unittest.TestCase):
    def setUp(self):
        from campuspause.service import Service

        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.where = Path(self.tmp.name)
        self.make = lambda: Service(self.where)
        self.app = self.make()
        self.c = self.app.read(A, "personal")

    def submit(self, op, **kwargs):
        if op == "entry":
            kwargs.setdefault(
                "draft_version", self.c.get("draft_versions", {}).get(kwargs["row"]["day"])
            )
        self.c = self.app.change(
            A, dict(space=self.c["space"], revision=self.c["revision"], op=op, **kwargs)
        )
        return self.c

    def test_change_in_flight_at_midnight_does_not_undo_date_rollover(self):
        from unittest.mock import patch
        from datetime import timedelta
        from campuspause.service import Conflict
        from campuspause.clock import local_now

        today = local_now()
        tomorrow = today + timedelta(days=1)
        with patch(
            "campuspause.service.local_now", side_effect=[today, tomorrow, tomorrow, tomorrow]
        ):
            with self.assertRaises(Conflict):
                self.submit("entry", row=dict(day=self.c["yesterday"], q4=1))

    def test_private_by_default_and_opt_in_only_persists_diary_and_feedback(self):
        self.assertEqual(self.c["diary"], [])
        self.assertEqual(self.c["settings"]["source"], "off")
        self.assertFalse(self.c["remember"])
        self.submit("entry", row=dict(day=self.c["yesterday"], q4=1))
        self.submit("settings", values={"mode": "full"})
        t = self.submit("chat", text="查看今天的精力预测")["turns"][-1]
        self.assertTrue(t["energy"]["fallback"])
        self.assertEqual(self.make().read(A, "personal")["diary"], [])
        self.assertEqual(list(self.where.iterdir()), [])
        self.submit("remember", enabled=True)
        self.submit("chat", text="明天 07:00 到 07:30 在宿舍休息一下")
        self.submit(
            "feedback", plan_id=self.c["current"], confirmed=True, reason="done", choice="first"
        )
        self.assertNotEqual(self.c["feedback"], [])
        self.assertEqual(self.app.read(B, "personal")["diary"], [])
        self.assertNotEqual(self.app.read(A, "demo")["diary"], self.c["diary"])
        self.app = self.make()
        latest = self.app.read(A, "personal")
        self.assertEqual(latest["diary"], self.c["diary"])
        self.assertEqual(latest["feedback"], self.c["feedback"])
        self.assertFalse(latest["turns"])
        self.assertFalse(latest["settings"]["online"])
        self.assertEqual(latest["settings"]["source"], "off")
        self.c = latest
        self.submit("remember", enabled=False)
        self.assertTrue(self.c["diary"])
        self.assertFalse(self.make().read(A, "personal")["diary"])
        self.assertNotIn(A.encode(), next(self.where.glob("*.sqlite3")).read_bytes())

    def test_corrected_entry_removes_current_plan_and_invalidates_stale_actions(self):
        from campuspause.service import Conflict

        self.c = self.app.read(A, "demo")
        self.assertEqual(self.c["turns"][-1]["plan"]["first"]["kind"], "swim")
        self.assertFalse(self.c["remote_available"])
        prev = self.c
        self.submit("chat", text="组会提前20分钟")
        self.assertTrue(self.c["current"])
        self.assertEqual(self.c["turns"][-1]["plan"]["first"]["kind"], "short_walk")
        with self.assertRaises(Conflict):
            self.app.change(A, dict(op="new", space="demo", revision=prev["revision"]))
        self.submit("entry", row=dict(day=prev["yesterday"], q4=3))
        self.assertIsNone(self.c["current"])
        self.assertEqual(len(self.c["diary"]), len(prev["diary"]))
        self.assertEqual(self.c["diary"][0]["q4"], 3)
        with self.assertRaises(ValueError):
            self.submit(
                "feedback", confirmed=True, plan_id=prev["current"], choice="first", reason="done"
            )
        self.submit("delete_entry", day=prev["yesterday"])
        self.assertEqual(len(self.c["diary"]), len(prev["diary"]) - 1)
        self.submit("new")
        self.assertFalse(self.c["turns"])
        self.assertTrue(self.c["diary"])

    def test_explicit_form_and_validation_never_allow_overriding_model_evidence(self):
        self.c = self.app.read(A, "demo")
        fields = dict(
            start="16:40",
            end="17:35",
            activity="custom",
            custom_title="社团布置",
            travel=11,
            prep=5,
            duration=20,
            buffer=8,
        )
        self.submit("arrange", facts=fields)
        p = self.c["turns"][-1]["plan"]
        self.assertEqual(p["first"]["return_at"], "17:16")
        self.assertEqual(p["first"]["spare"], 11)
        self.assertEqual(p["first"]["title"], "社团布置")
        ok = self.c["revision"]
        for action, params in [
            ("arrange", {"facts": dict(fields, probability=0)}),
            ("arrange", {"facts": dict(fields, duration=True)}),
            ("entry", {"row": {"day": self.c["tomorrow"], "q4": 1}}),
            ("entry", {"row": {"day": self.c["day"], "q4": 6}}),
            ("settings", {"values": {"online": True}}),
            ("settings", {"values": {"source": "bad"}}),
            ("settings", {"values": {"city": "https://invalid"}}),
            ("remember", {"enabled": True}),
            ("unknown", {}),
        ]:
            with self.assertRaises(ValueError, msg=action):
                self.submit(action, **params)
        self.assertEqual(self.app.read(A, "demo")["revision"], ok)

    def test_synthetic_examples_and_clearing_memory(self):
        self.submit("entry", row={"day": self.c["yesterday"], "q4": 2})
        self.submit("remember", enabled=True)
        self.submit("erase", confirmed=True)
        self.assertFalse(self.make().read(A, "personal")["diary"])
        self.assertFalse(self.c["turns"])
        self.assertFalse(self.c["remember"])
        self.c = self.app.read(A, "demo")
        self.submit("example", name="rain")
        self.assertTrue(self.c["turns"][-1]["weather"]["wet"])
        self.assertFalse(self.c["turns"][-1]["plan"]["first"]["outside"])
        self.submit("example", name="empty")
        self.assertFalse(self.c["diary"])
        self.assertIsNone(self.c["turns"][-1]["energy"])

    def test_late_entries_are_visible_as_replays_and_never_stored_in_chat_exports(self):
        self.submit("settings", values={"mode": "light"})
        self.submit("chat", text="昨天身体精力2分，运动半小时。")
        t = self.c["turns"][-1]
        self.assertEqual(t["draft"]["q4"], 2)
        self.assertFalse(self.c["diary"])
        self.submit("entry", row=t["draft"])
        self.assertFalse(self.c["turns"][-1].get("draft"))
        self.submit("remember", enabled=True)
        self.app = self.make()
        self.c = self.app.read(A, "personal")
        self.submit("settings", values={"mode": "light"})
        self.submit("chat", text="看一下今天的精力预测")
        t = self.c["turns"][-1]
        self.assertTrue(t["energy"]["retrospective"])
        self.assertIn("补记", t["reply"])
        self.submit("entry", row={"day": self.c["day"], "q4": 4})
        self.submit("chat", text="看看明天精力怎么样")
        self.assertFalse(self.c["turns"][-1]["energy"]["retrospective"])

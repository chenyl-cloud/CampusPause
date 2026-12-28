"""Verify the facts supplied to DeepSeek. Scripted replies do not measure comprehension."""

import json
from copy import deepcopy
from datetime import date, timedelta

from campuspause import context
from checks.support64 import Dialogue, call
from checks.test_draft65 import change, diary


class Readback(Dialogue):
    def last(self):
        return json.loads(self.http.payloads[-1]["messages"][-1]["content"])

    def test_edit_preserves_both_travel_bounds_without_mutating_the_plan(self):
        text = "下午三点到五点安排游泳，留十分钟，去七分回十三分，换衣和收尾各五分钟，游三十分钟，泳池已开。"
        self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="15:00",
                end="17:00",
                buffer=10,
                activity="swim",
                duration=30,
                route={"legs": dict(outbound=7, inbound=13, before=5, after=5)},
                venue={"pool": "open"},
                evidence=text,
            ),
            "已排好。",
        )
        old = self.ctx["current"]
        edit = "返程现在用十九分钟，帮我更新。"
        self.send(
            edit,
            call(
                "plan_activity",
                action="edit",
                base_id=old["id"],
                route={"legs": {"inbound": 19}},
                evidence=edit,
            ),
            "路程已经更新。",
        )
        expected = deepcopy(self.ctx["current"])
        self.assertNotEqual(old["id"], expected["id"])
        self.send("两次留到最迟出发相差多少？", "提前六分钟。")
        delta = self.last()["state"]["active"]["last_change"]
        for field in ("latest_depart", "latest_leave"):
            self.assertEqual(delta["before"][field], old["plan"]["first"][field])
            self.assertEqual(delta["after"][field], expected["plan"]["first"][field])
            self.assertNotEqual(delta["before"][field], delta["after"][field])
        self.assertEqual(self.ctx["current"], expected)
        self.assertNotIn("latest_depart", expected["last_change"]["before"])
        self.send("这一轮不用精力预测。", "明白。")
        self.assertNotIn("last_change", self.last()["state"]["active"])

    def test_history_days_are_distinct_from_training_examples_and_yesterdays_data(self):
        self.ctx.update(context.workspace("low"))
        self.ctx["settings"]["online"] = True
        self.send(
            "能估一下今天晚间的体力吗？",
            call("forecast_energy", target_day="today"),
            "只能作参考。",
        )
        energy = self.last()
        self.assertEqual(energy["observations"], 0)
        self.assertIn("个人", energy["observations_role"])
        self.assertIn("D−2", energy["observations_role"])
        self.assertIn("D−29", energy["observations_role"])
        self.assertNotIn("observations_role", self.ctx["forecast"])
        text = "给我安排十点到十一点看书。"
        self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="10:00",
                end="11:00",
                activity="read",
                evidence=text,
            ),
            "阅读已安排。",
        )
        embedded = self.last()["forecast"]
        self.assertEqual(embedded["id"], energy["id"])
        self.assertNotIn("observations_role", embedded)
        self.send("数据的观察数是什么意思？", "指个人历史中的参照天数。")
        self.assertEqual(
            self.last()["state"]["forecast"]["observations_role"], energy["observations_role"]
        )
        self.send("这次不用精力预测", "可以。")
        self.assertIsNone(self.last()["state"]["forecast"])
        self.assertNotIn("observations_role", self.http.payloads[-1]["messages"][-1]["content"])

    def test_late_review_explains_which_day_a_new_review_would_support(self):
        self.send(
            "昨天身体精力两分",
            diary(change("q4", 2, "身体精力两分"), day="yesterday"),
            "可以核对。",
        )
        now = date.fromisoformat(self.ctx["day"])
        info = self.last()["if_saved_now"]
        self.assertEqual(info["target_day"], str(now))
        self.assertEqual(info["if_complete"], "replay_only")
        self.assertEqual(info["today_review_target"], str(now + timedelta(days=1)))
        self.send("我这次不用精力预测。", "明白。")
        self.assertNotIn("if_saved_now", self.last()["state"]["review"][0])
        self.assertFalse(self.ctx["diary"])

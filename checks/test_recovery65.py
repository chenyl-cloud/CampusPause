"""After the frozen evaluation, exercise the provider seam with fresh fixtures."""

import json

from checks.support64 import Dialogue, call, completion
from checks.test_draft65 import change, diary


class TurnBudget(Dialogue):
    def test_complex_call_can_finish_without_a_second_interpretation_pass(self):
        text = "睡眠四分，情绪二分。"

        def bounded(payload):
            result = completion(diary(change("q2", 4, "睡眠四分"), change("q5", 2, "情绪二分")))
            if payload["max_tokens"] < 2800:
                result["choices"][0]["finish_reason"] = "length"
            return result

        turn = self.send(text, bounded, "已放在草稿里。")
        self.assertEqual(len(turn["trace"]), 1)
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"], {"q2": 4, "q5": 2})
        self.assertEqual(len(self.http.payloads), 2)
        self.assertEqual(len({p["max_tokens"] for p in self.http.payloads}), 1)
        self.assertEqual(len(self.send("回一个嗯", "嗯")["requests"]), 1)

    def test_truncated_output_never_dispatches_even_a_well_formed_partial_call(self):
        result = completion(
            call("update_diary_draft", day="today", operations=[change("q2", 4, "睡眠四分")])
        )
        result["choices"][0]["finish_reason"] = "length"
        turn = self.send("睡眠四分", result)
        self.assertEqual(turn["trace"], [])
        self.assertEqual(self.ctx["drafts"], {})
        self.assertEqual(len(self.http.payloads), 1)


class Units(Dialogue):
    def seed(self):
        self.send(
            "身体精力四分，社交时间第二档。",
            diary(change("q4", 4, "身体精力四分"), change("q6_6", 2, "社交时间第二档", unit="bin")),
            "请核对。",
        )
        return self.ctx["drafts"][self.ctx["day"]]

    def test_adjust_is_relative_for_matching_scale_units(self):
        self.seed()
        result = self.send(
            "社交加两档，体力减一分。",
            diary(
                change("q6_6", 2, "社交加两档", op="adjust", unit="bin"),
                change("q4", -1, "体力减一分", op="adjust", unit="score"),
            ),
            "请核对。",
        )
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"], {"q6_6": 4, "q4": 3})
        self.assertEqual(len(result["trace"]), 1)
        self.assertTrue(result["trace"][0]["ok"])

    def test_adjust_rejects_mismatched_units_minutes_ranges_and_missing_base(self):
        old = self.seed()
        for name, unit, delta in (
            ("q4", "bin", -1),
            ("q6_6", "score", 1),
            ("q6_6", "minutes", 1),
            ("q6_6", "bin", -2),
            ("q5", "score", 1),
            ("q4", "score", 0),
        ):
            with self.subTest(name=name, unit=unit, delta=delta):
                self.send(
                    "再调一级",
                    diary(change(name, delta, "再调一级", op="adjust", unit=unit)),
                    "先核对。",
                )
                self.assertEqual(self.ctx["drafts"][self.ctx["day"]], old)


class ModelState(Dialogue):
    def active(self):
        text = "给我排下午两点起读书十二分钟，备选自习，最晚两点五十五回来，留五分钟。"
        self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="14:00",
                end="14:55",
                buffer=5,
                activity="read",
                duration=12,
                alternative="study",
                evidence=text,
            ),
            "排好了。",
        )
        return self.ctx["current"]

    def last_message(self):
        return json.loads(self.http.payloads[-1]["messages"][-1]["content"])

    def test_trial_displays_target_and_available_action_on_both_reads(self):
        current = self.active()
        self.send(
            "只看看累的时候",
            call("preview_change", base_id=current["id"], change="tired"),
            "没有替换。",
        )
        trial = self.last_message()
        self.assertFalse(trial["can_apply"])
        self.assertEqual(trial["duration_delta_min"], {"first": 0, "backup": -15})
        self.assertIn("无应用按钮", trial["application"])
        self.send("主选呢？", "仍是十二分钟。")
        state = self.last_message()["state"]
        self.assertEqual(state["preview"], trial)
        self.assertEqual(state["active"]["latest_return"], "14:55")
        self.assertEqual(state["active"]["finish_by"], "14:50")
        self.assertEqual(self.ctx["current"], current)
        self.send(
            "试试提前半小时回",
            call("preview_change", base_id=current["id"], change="deadline", minutes=30),
            "只是试算。",
        )
        result = self.last_message()
        self.assertTrue(result["can_apply"])
        self.assertIn("本人确认", result["application"])
        self.assertEqual(result["duration_delta_min"], {"first": 0, "backup": -15})
        self.assertEqual(self.ctx["current"], current)

    def test_preview_never_suppresses_check_on_explicit_current_deadline(self):
        current = self.active()
        self.send(
            "试试提前十分钟回",
            call("preview_change", base_id=current["id"], change="deadline", minutes=10),
            "如果提前，那最晚返回是14:45。",
        )
        answer = "现在最晚返回是14:55。"
        result = self.send("问原安排，最晚几点？", "现在最晚返回是14:50。", answer)
        self.assertEqual(result["reply"], answer)
        self.assertEqual(result["trace"], [])
        self.assertEqual(self.ctx["current"], current)

    def test_confirmed_feedback_is_distinct_from_a_proposal_and_scoped_to_session(self):
        self.op("consent", enabled=True)
        fields = dict(day="today", start="15:00", end="16:00", activity="read", alternative="music")
        plan = self.op("arrange", values=fields)["current"]
        card = self.op(
            "propose", values=dict(choice="backup", reason="conflict", base_id=plan["id"])
        )["feedback_card"]

        def read_state():
            self.http.queue.append("请看卡片。")
            self.op("chat", text="刚才是怎么回事？")
            return self.last_message()["state"]

        pending = read_state()
        self.assertFalse(pending["feedback_pending"]["confirmed"])
        self.assertFalse(pending["feedback_context"])
        self.op("feedback", id=card["id"], confirmed=True)
        state = read_state()
        self.assertIsNone(state["feedback_pending"])
        receipt = state["feedback_context"]
        self.assertTrue(receipt["confirmed"])
        self.assertEqual(
            (receipt["plan_id"], receipt["choice"], receipt["activity"], receipt["reason"]),
            (plan["id"], "backup", "music", "conflict"),
        )
        self.assertEqual(self.view["current"], plan)
        self.assertEqual(len(self.view["feedback"]), 1)
        self.op("arrange", values=dict(fields, start="15:15"))
        self.assertFalse(read_state()["feedback_context"])
        self.op("new")
        self.assertFalse(read_state()["feedback_context"])
        self.assertEqual(len(self.view["feedback"]), 1)

    def test_draft_cutoff_is_independent_of_missing_values_and_skip(self):
        for label, late in [("yesterday", True), ("today", False)]:
            self.send("身体精力三分", diary(change("q4", 3, "身体精力三分"), day=label), "请核对。")
            hint = self.last_message()["if_saved_now"]
            self.assertEqual(hint["eligibility"], "incomplete")
            self.assertIs(hint["cutoff_passed"], late)
            self.assertEqual(hint["if_complete"], "replay_only" if late else "ok")
        self.send("这轮不用精力预测。", "好的。")
        for d in self.last_message()["state"]["review"]:
            self.assertNotIn("if_saved_now", d)
        self.assertFalse(self.ctx["diary"])
        self.assertIsNone(self.ctx["forecast"])

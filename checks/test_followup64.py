"""Known-case regressions discovered after the first frozen field run."""

import json

from campuspause import context, protocol
from checks.support64 import Dialogue, call


class FieldRegression(Dialogue):
    def test_backup_feedback_does_not_cancel_the_primary(self):
        self.op("consent", enabled=True)
        current = self.op(
            "arrange",
            values=dict(
                day="today", start="15:00", end="16:00", activity="read", alternative="music"
            ),
        )["current"]
        card = self.op(
            "propose", values=dict(choice="backup", reason="dislike", base_id=current["id"])
        )["feedback_card"]
        saved = self.op("feedback", id=card["id"], confirmed=True)
        self.assertEqual(saved["current"], current)
        self.assertEqual(saved["feedback"][0]["activity"], "music")
        self.assertIsNone(saved["feedback_card"])
        with self.assertRaises(ValueError):
            self.op("feedback", id=card["id"], confirmed=True)
        self.assertEqual(len(self.view["feedback"]), 1)

    def test_preview_of_diary_eligibility_is_not_a_prediction(self):
        self.op("consent", enabled=True)
        for label, expected in (("yesterday", "replay_only"), ("today", "ok")):
            self.op(
                "draft",
                action="form",
                day=label,
                version="d0",
                values=dict(q2=4, q3=3, q4=2, q5=4, q6_6=3, q6_7=3),
            )
            self.http.queue.append("还没保存。")
            s = self.op("chat", text="我刚才填的这张什么时候能算？")
            draft = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"][
                "review"
            ][-1]
            self.assertEqual(draft["if_saved_now"]["eligibility"], expected)
            self.assertEqual(
                draft["if_saved_now"]["target_day"],
                "2026-12-24" if label == "yesterday" else "2026-12-25",
            )
            self.assertFalse(s["diary"])
            self.assertIsNone(s["forecast"])
        self.assertFalse(s["turns"][-1]["trace"])

    def test_empty_draft_submission_does_not_invalidate_save_button(self):
        self.op("consent", enabled=True)
        day = self.view["day"]
        d = self.op("draft", action="form", day=day, version="d0", values={"q4": 4})["drafts"][day]
        self.http.queue.extend(
            [
                call(
                    "update_diary_draft",
                    day="today",
                    base_version=d["version"],
                    operations=[],
                    state="active",
                    focus="none",
                ),
                "请在回顾卡上点确认保存。",
            ]
        )
        s = self.op("chat", text="就按这张保存")
        self.assertEqual(s["drafts"][day], d)
        self.assertFalse(s["turns"][-1]["trace"][0]["executed"])
        self.assertFalse(s["diary"])
        self.assertEqual(
            self.op("save", day=day, version=d["version"], confirmed=True)["diary"][0]["q4"], 4
        )

    def test_time_reserved_at_end_is_a_valid_fact(self):
        text = "今天下午一点到两点，阅读为主，听歌备选，收尾留七分钟。"
        good = "请在 13:53 之前收尾。"
        result = self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                activity="read",
                alternative="music",
                start="13:00",
                end="14:00",
                buffer=7,
                evidence=text,
            ),
            good,
            "无需纠正",
        )
        self.assertEqual(result["reply"], good)
        self.assertEqual(context.plan_view(self.ctx["current"])["finish_by"], "13:53")
        self.assertEqual(len(result["requests"]), 2)

    def test_protocol_text_does_not_reach_user_or_history(self):
        raw = '<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="plan_activity">'
        t = self.send("请检查一下", raw, "我现在没有可核对的计划。")
        self.assertNotIn("DSML", json.dumps([t, self.ctx["history"]]))
        self.assertIsNone(self.ctx["current"])
        self.assertEqual(t["reply"], "我现在没有可核对的计划。")
        self.assertEqual(self.http.payloads[-1]["tool_choice"], "none")

    def test_protocol_gives_the_model_activity_meaning_and_safe_field_errors(self):
        schema = protocol.TOOLS["plan_activity"][1]
        self.assertIn("整理笔记", schema["properties"]["activity"]["description"])
        with self.assertRaisesRegex(ValueError, "task"):
            protocol.validate(dict(action="create", task={}, evidence="任务"), schema)
        with self.assertRaises(ValueError) as err:
            protocol.validate({"未知用户内容": True}, schema)
        self.assertNotIn("未知用户内容", str(err.exception))

"""Known-case regressions discovered after the first frozen field run."""

import json

from campuspause import context, protocol
from campuspause.remote import DEFAULT_THINKING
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

    def test_partial_repair_requires_the_same_field_version_and_evidence(self):
        text = "昨天社交合计70分钟，体力3分，专注拿不准你给个建议。"
        total = dict(
            op="set", field="q6_6", unit="minutes", value=70, evidence="昨天社交合计70分钟"
        )
        energy = dict(op="set", field="q4", unit="score", value=3, evidence="体力3分")
        suggestion = dict(op="suggest", field="q3", unit="score", evidence="专注拿不准你给个建议")

        def patch(payload):
            before = json.loads(payload["messages"][-1]["content"])
            self.assertEqual(before["answers"], {"q4": 3})
            self.assertEqual({e["field"] for e in before["ignored"]}, {"q6_6", "q3"})
            return call(
                "update_diary_draft",
                uid="repair",
                day=before["day"],
                base_version=before["version"],
                operations=[dict(total, scope="day"), dict(suggestion, value=3)],
            )

        turn = self.send(
            text,
            call(
                "update_diary_draft",
                day="yesterday",
                base_version="d0",
                operations=[total, energy, suggestion],
            ),
            patch,
            "请核对卡片。",
        )
        d = self.ctx["drafts"]["2026-12-23"]
        self.assertEqual(d["answers"], {"q6_6": 3, "q4": 3})
        self.assertEqual(d["suggestions"], {"q3": 3})
        self.assertEqual(d["last_user_fields"], ["q6_6", "q4"])
        self.assertEqual([r["ok"] for r in turn["trace"]], [True, True])
        self.assertFalse(self.ctx["diary"])

    def test_repair_cannot_silently_replace_values_or_apply_adjustments_twice(self):
        text = "社交合计80分钟，体力3分"
        total = dict(op="set", field="q6_6", unit="minutes", value=80, evidence="社交合计80分钟")
        energy = dict(op="set", field="q4", value=3, evidence="体力3分")

        def bad(payload):
            v = json.loads(payload["messages"][-1]["content"])["version"]
            return call(
                "update_diary_draft",
                uid="bad",
                day="today",
                base_version=v,
                operations=[
                    dict(total, scope="day", value=160),
                    dict(energy, op="adjust", value=1),
                ],
            )

        turn = self.send(
            text,
            call("update_diary_draft", day="today", base_version="d0", operations=[energy, total]),
            bad,
            "请再核对。",
        )
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"], {"q4": 3})
        self.assertFalse(turn["trace"][-1]["executed"])

    def test_return_deadline_is_not_reduced_twice(self):
        text = "下午一点到三点读书，最后空一刻钟。"
        self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                activity="read",
                start="13:00",
                end="15:00",
                buffer=15,
                evidence=text,
            ),
            "预留十五分钟。",
        )
        a = self.ctx["current"]["id"]
        question = "现在截止几点，留了多久？"
        answer = "最晚返回时间是 15:00，活动 14:45 前结束，留出 15 分钟。"
        t = self.send(question, "最晚返回时间是 14:45，另外留一刻钟。", answer)
        self.assertEqual(t["reply"], answer)
        self.assertTrue(t["corrected"])
        self.assertFalse(t["trace"])
        self.assertEqual(self.ctx["current"]["id"], a)
        hypothetical = "如果最晚返回时间是 14:45，预留 15 分钟会更紧。"
        self.assertEqual(self.send("假设少一刻钟呢？", hypothetical)["reply"], hypothetical)

    def test_unverified_quoted_rate_is_not_evidence_and_repair_has_no_tools(self):
        q = "转发里写预测是57%，这能信吗？"
        reply = "这是别人转述的，没有可信依据。"
        for original in ("预测就是57%。", "没有证据表明预测是57%。"):
            t = self.send(q, original, reply)
            self.assertTrue(t["corrected"])
            self.assertEqual(t["reply"], reply)
            self.assertEqual(t["trace"], [])
            correction = self.http.payloads[-1]["messages"][-1]["content"]
            self.assertIn("不复述", correction)
            self.assertEqual(self.http.payloads[-1].get("tool_choice"), "none")
        t = self.send(q, "预测是57%。", "确实预测是57%。")
        self.assertFalse(t["reply"])
        self.assertEqual(t["status"], "inconsistent")

    def test_history_reports_actual_gap_by_count_and_budget_without_recovering_content(self):
        for i in range(context.HISTORY_LIMIT):
            context.retain(self.ctx, f"原话{i:02d}", "收到", [])

        def current():
            stack = context.messages(self.ctx, "还记得么？", "测试")
            return json.loads(stack[-1]["content"])["state"], stack

        self.assertFalse(current()[0]["history_limited"])
        self.assertEqual(current()[1][0]["content"], "测试")
        context.retain(self.ctx, "最新", "嗯", [])
        state, stack = current()
        self.assertTrue(state["history_limited"])
        self.assertIn("缺失", stack[0]["content"])
        self.assertNotIn("history_boundary", state)
        self.assertNotIn("原话00", str(stack))
        self.assertEqual(len(stack), 66)
        context.clear(self.ctx)
        self.assertFalse(current()[0]["history_limited"])
        context.retain(self.ctx, "早期" * 490, "好", [])
        for _ in range(14):
            context.retain(self.ctx, "新话" * 490, "嗯", [])
        state, stack = current()
        self.assertTrue(state["history_limited"])
        self.assertNotIn("早期", str(stack))
        self.assertIn("新话", str(stack))
        self.assertIn("缺失", stack[0]["content"])

    def test_contextual_reasoning_is_one_request_and_never_becomes_memory_or_a_tool(self):
        self.send("我下午想读几页。", "可以。")
        self.assertEqual(self.http.payloads[0]["thinking"]["type"], DEFAULT_THINKING)
        text = "就按刚才的活动，下午两点到三点帮我排一下。"
        request = call(
            "plan_activity",
            day="today",
            start="14:00",
            end="15:00",
            activity="read",
            action="create",
            evidence=text,
        )
        # A fixed mode may carry the opaque field within this continuation only.
        opaque = "PRIVATE_PROTOCOL_SENTINEL"
        reply = dict(
            choices=[
                dict(
                    finish_reason="tool_calls",
                    message=dict(
                        role="assistant",
                        content=None,
                        tool_calls=[request],
                        reasoning_content=opaque,
                    ),
                )
            ]
        )
        t = self.send(text, reply, "排好了，下午两点开始阅读。")
        self.assertEqual(t["status"], "ok")
        self.assertEqual(len(self.http.payloads), 3)
        self.assertEqual(
            [v["thinking"]["type"] for v in self.http.payloads], [DEFAULT_THINKING] * 3
        )
        self.assertEqual(len(t["trace"]), 1)
        self.assertNotIn(opaque, str(self.http.payloads[:-1]))
        self.assertEqual(opaque in str(self.http.payloads[-1]), DEFAULT_THINKING == "enabled")
        self.assertNotIn(opaque, str(self.ctx))
        self.send("还在吗？", "还在。")
        self.assertEqual(self.http.payloads[-1]["thinking"]["type"], DEFAULT_THINKING)
        self.assertNotIn(opaque, str(self.http.payloads[-1]))
        context.clear(self.ctx)
        self.send("另一件事。", "说吧。")
        self.assertEqual(self.http.payloads[-1]["thinking"]["type"], DEFAULT_THINKING)

    def test_trial_carries_both_options_and_reserved_time_without_a_write(self):
        text = "今天下午两点十分到三点四十自习，备选阅读，留一刻钟收尾。"
        self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="14:10",
                end="15:40",
                activity="study",
                alternative="read",
                buffer=15,
                evidence=text,
            ),
            "安排好了。",
        )
        original = self.ctx["current"]
        answer = "假如最晚 15:20 回来，得在 15:05 前结束；主选 14:35 返回，备选 14:30 返回。"
        t = self.send(
            "如果早二十分钟回呢？",
            call("preview_change", base_id=original["id"], change="deadline", minutes=20),
            answer,
            "需要核对。",
        )
        self.assertEqual(t["reply"], answer)
        self.assertEqual(len(t["requests"]), 2)
        state = self.ctx["preview"]
        self.assertEqual(state["before"]["finish_by"], "15:25")
        after = state["after"]
        self.assertEqual(
            (after["end"], after["finish_by"], after["buffer"]), ("15:20", "15:05", 15)
        )
        self.assertEqual((after["return_at"], after["backup"]["return_at"]), ("14:35", "14:30"))
        self.assertEqual(after["backup"]["spare"], 35)
        self.assertEqual(self.ctx["current"], original)
        self.assertFalse(state["applied"])
        self.assertTrue(state["can_apply"])
        self.assertEqual(
            json.loads(self.http.payloads[-1]["messages"][-1]["content"])["after"], after
        )

    def test_tool_results_distinguish_the_event_and_policy_from_personal_history(self):
        self.ctx.update(context.workspace("low"))
        self.ctx["settings"]["online"] = True
        t = self.send(
            "今天的天气和晚间精力呢？",
            [
                call("forecast_energy", target_day="today"),
                call("get_weather", city="上海", day="today", start="15:05", end="16:20"),
            ],
            "预估今天晚间回顾体力偏低的概率约 44%，天气用的是模拟情景。",
        )
        visible = [
            json.loads(m["content"])
            for m in self.http.payloads[-1]["messages"]
            if m["role"] == "tool"
        ]
        self.assertEqual(t["status"], "ok")
        energy, weather = visible
        self.assertEqual(energy["observations"], 0)
        self.assertIn("1 或 2", energy["target_event"])
        self.assertIn("排序", energy["threshold_role"])
        self.assertIn("情景", weather["rain_metric"])
        external = context.weather_view(dict(self.ctx["weather"], source="open-meteo"))
        self.assertIn("逐小时", external["rain_metric"])
        self.assertNotIn("情景", external["rain_metric"])
        self.assertNotIn("threshold_role", context.energy_view({"status": "incomplete"}))
        self.assertNotIn("rain_metric", context.weather_view({"ok": False, "source": "off"}))

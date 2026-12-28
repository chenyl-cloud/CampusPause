"""Natural dialogue, teammate scenarios, dependency roundtrip, trial & feedback tests (V7)."""

from checks.support64 import Dialogue, call


class NaturalDialogueV7(Dialogue):
    def test_direct_conversation_and_teammate_four_turns(self):
        # Turn 1: Emotional venting -> zero tool calls, pure listening
        t1 = self.send(
            "歇了一会儿好多了。其实刚才是跟同学因为小组作业吵了一架，先听我说。",
            "听起来刚吵完确实挺委屈的，你想说说当时怎么了吗？我听着。",
        )
        self.assertEqual(t1["status"], "ok")
        self.assertFalse(t1["trace"])
        self.assertIsNone(self.ctx["current"])

        # Turn 2: "气消了一点" + 17:00-18:00 solo -> schedules solo quiet rest
        t2 = self.send(
            "现在气消了一点。还是 17:00 到 18:00，我想一个人待着，别安排要见人的。",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="17:00",
                end="18:00",
                activity="rest",
                company="solo",
            ),
            "先在 17:00 到 18:00 给你安排 15 分钟安静休息，一个人清净一下。",
        )
        self.assertEqual(t2["trace"][0]["status"], "ok")
        self.assertEqual(self.ctx["current"]["plan"]["first"]["kind"], "rest")
        self.assertEqual(self.ctx["current"]["facts"]["company"], "solo")

        # Turn 3: Asking why -> zero tool calls, explains existing plan without re-scheduling
        plan_id = self.ctx["current"]["id"]
        t3 = self.send(
            "为什么给我排这个？我刚才不是说 17:00 到 18:00 吗？",
            "因为你说想一个人待着，所以把安静休息放在 17:00 到 18:00 的空档里，17:15 结束。",
        )
        self.assertFalse(t3["trace"])
        self.assertEqual(self.ctx["current"]["id"], plan_id)

        # Turn 4: Deadline shortened to 17:40 -> preserves start=17:00 & company=solo!
        t4 = self.send(
            "组会提前了，我 17:40 就得走。",
            call("plan_activity", action="edit", end="17:40"),
            "已把截止时间改成 17:40，仍保留 17:00 开始的 15 分钟安静休息，17:15 就能结束。",
        )
        self.assertEqual(t4["trace"][0]["status"], "ok")
        self.assertEqual(self.ctx["current"]["plan"]["start"], "17:00")
        self.assertEqual(self.ctx["current"]["plan"]["end"], "17:40")
        self.assertEqual(self.ctx["current"]["facts"]["company"], "solo")

    def test_dependency_roundtrip_and_trial_apply_and_feedback(self):
        # Seed yesterday 6/6 so forecast_energy is required before scheduling today
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        # Clear cached auto-forecast to test explicit multi-step forecast_energy -> plan_activity
        self.op("consent", enabled=True)
        self.http.queue.extend(
            [
                call("forecast_energy", target_day="today"),
                call(
                    "plan_activity",
                    action="create",
                    day="today",
                    start="17:00",
                    end="18:00",
                    activity="read",
                    alternative="music",
                ),
                "结合昨天的状态预测，先安排 10 分钟短时阅读，备选听一会儿音乐。",
            ]
        )
        self.op("chat", text="今天下午五点到六点想读会儿书，备选听歌。")
        self.assertEqual(self.view["current"]["plan"]["first"]["kind"], "short_read")
        self.assertTrue(self.view["current"]["forecast_used"])

        # Preview deadline change (10m earlier) -> can_apply=True -> apply via UI confirmation
        self.http.queue.extend(
            [
                call("preview_change", change="deadline", minutes=10),
                "提前 10 分钟后截止变为 17:50，短时阅读仍能排下，可以点击确认应用。",
            ]
        )
        self.op("chat", text="如果提前十分钟回来呢？")
        self.assertTrue(self.view["preview"]["can_apply"])
        self.op("apply", id=self.view["preview"]["id"], confirmed=True)
        self.assertEqual(self.view["current"]["plan"]["end"], "17:50")

        # Propose feedback without base_id -> user confirms -> recorded
        self.http.queue.extend(
            [
                call("propose_feedback", choice="first", reason="done", feeling="good"),
                "太好了，可以在右侧卡片点确认记录这次反馈。",
            ]
        )
        self.op("chat", text="读完感觉精神好多了")
        self.assertIsNotNone(self.view["feedback_card"])
        self.op("feedback", id=self.view["feedback_card"]["id"], confirmed=True)
        self.assertEqual(len(self.view["feedback"]), 1)
        self.assertIsNone(self.view["current"])

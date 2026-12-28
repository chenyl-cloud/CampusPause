"""Public interaction contract, exercised at the application boundary."""

import json

from checks.support64 import Dialogue, call


class PublicCases(Dialogue):
    def test_private_turn_cannot_be_recovered_from_state_or_context(self):
        self.op("consent", enabled=True)
        self.http.queue.append("午休的时候散了二十分钟步呀。")
        secret = "午休散步这段别记"
        self.op("chat", text=secret)
        self.assertTrue(self.view["turns"][-1]["private"])
        self.assertEqual(self.view["turns"][-1]["reply"], "午休的时候散了二十分钟步呀。")
        retrieved = self.service.read(self.owner, "personal")
        self.assertNotIn("午休", json.dumps(retrieved, ensure_ascii=False))
        self.assertFalse(retrieved["turns"])
        self.http.queue.append("可以聊聊电影。")
        self.op("chat", text="换个话题")
        self.assertNotIn("午休", str(self.http.payloads[-1]["messages"]))

    def test_read_only_question_still_receives_history(self):
        self.send("我在写两句宣传语", "月色入怀。灯下听风。")
        t = self.send("别改计划，把后一句缩短", "听风。")
        self.assertEqual(t["context_pairs"], 1)
        self.assertIn("灯下听风", str(self.http.payloads[-1]))
        self.assertFalse(t["trace"])

    def test_no_unjustified_answer_when_only_private_material_was_sent(self):
        self.send(
            "体力4分别记",
            call(
                "update_diary_draft",
                day="today",
                base_version="d0",
                operations=[dict(op="set", field="q4", value=4, evidence="体力4分")],
            ),
            "好的。",
        )
        self.assertFalse(self.ctx["drafts"])
        self.assertFalse(self.ctx["history"])

    def test_inflight_model_plan_does_not_invent_secondary_when_user_excluded(self):
        first = "下午五点到六点，只给我读书，不要备选"
        self.send(
            first,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="17:00",
                end="18:00",
                activity="read",
                no_backup=True,
                evidence=first,
            ),
            "好。",
        )
        self.assertIsNone(self.ctx["current"]["plan"]["backup"])
        self.assertTrue(self.ctx["current"]["plan"]["first"])
        self.assertTrue(self.ctx["turns"][-1]["trace"][0]["summary"]["first"]["title"])
        self.assertIn("return_at", self.ctx["turns"][-1]["trace"][0]["summary"]["first"])

    def test_no_fabricated_duration_or_swapped_returns(self):
        text = "下午五点到六点看书"
        t = self.send(
            text,
            call(
                "plan_activity",
                action="create",
                day="today",
                activity="read",
                start="17:00",
                end="18:00",
                evidence=text,
            ),
            "首选阅读10分钟，17:10返回，备选17:20回来。",
            "首选阅读20分钟，17:20返回，备选17:10回来。",
        )
        self.assertEqual(t["reply"], "首选阅读20分钟，17:20返回，备选17:10回来。")
        self.assertEqual(len(t["trace"]), 1)
        self.assertEqual(self.http.payloads[-1]["tool_choice"], "none")

    def test_suspension_does_not_break_access_to_saved_answers_only(self):
        self.op("consent", enabled=True)
        self.op(
            "draft",
            action="form",
            day=self.view["day"],
            values={"q4": 3, "q2": 3, "q3": 3, "q5": 2, "q6_7": 4, "q6_6": 2},
            version="d0",
        )
        self.op("forecast", values={"target_day": "tomorrow"})
        self.assertEqual(self.view["forecast"]["status"], "incomplete")
        d = self.view["drafts"][self.view["day"]]
        self.op("save", confirmed=True, day=d["day"], version=d["version"])
        self.op("forecast", values={"target_day": "tomorrow"})
        result = self.view["forecast"]
        self.assertEqual(result["status"], "ok")
        self.op("draft", action="form", day=d["day"], values={"q5": 5}, version="d0")
        self.http.queue.append("目前的预测仍然来自已保存的版本。")
        self.op("chat", text="要等到什么时候生效？")
        snapshot = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"]
        self.assertTrue(snapshot["review"][0]["editing_saved"])
        self.assertEqual(snapshot["forecast"]["id"], result["id"])
        self.assertEqual(snapshot["versions"]["yesterday"], "d0")

    def test_lightweight_multi_step_and_real_planning_contrast(self):
        from campuspause.context import workspace

        for profile, minutes in (("low", 10), ("steady", 20)):
            self.ctx = workspace(profile)
            self.ctx["settings"]["online"] = True
            text = "五点到六点，请留给阅读"
            self.send(
                text,
                call("forecast_energy", target_day="today"),
                call(
                    "plan_activity",
                    action="create",
                    day="today",
                    activity="read",
                    start="17:00",
                    end="18:00",
                    evidence=text,
                ),
                "安排好了。",
            )
            plan = self.ctx["current"]
            self.assertEqual(plan["plan"]["first"]["duration"], minutes)
            self.assertEqual(plan["changed_by_forecast"], profile == "low")
            self.assertAlmostEqual(
                plan["energy"]["probability"], 0.442461 if profile == "low" else 0.353557, 5
            )
            text = "改成常规版"
            self.send(
                text,
                call(
                    "plan_activity",
                    action="edit",
                    preference="long",
                    base_id=plan["id"],
                    evidence=text,
                ),
                "用常规版。",
            )
            self.assertEqual(self.ctx["current"]["cause"], "user_preference")
            self.assertEqual(self.ctx["current"]["energy"]["id"], plan["energy"]["id"])
            t = self.send("为什么换成了常规版？", "刚才你自己选了常规版。")
            self.assertFalse(t["trace"])

    def test_synthetic_reference_windows(self):
        for i in range(35):
            if i in (0, 2, 12, 16, 17, 19, 32, 33, 34):
                with self.subTest(length=i):
                    self.assertEqual(len(self.ctx["history"]), min(i, 32))
            msg = f"计划名第{i}版"
            self.send(msg, f"标题{i}")
            if i in (0, 2, 12, 16, 17, 19, 32, 33, 34):
                turns = self.http.payloads[-1]["messages"][1:-1]
                self.assertEqual(len(turns), min(i, 32) * 2)
                self.assertEqual(
                    [t["content"] for t in turns[::2]],
                    [f"计划名第{j}版" for j in range(max(0, i - 32), i)],
                )
                self.assertTrue(
                    all(
                        t["role"] == ("assistant" if n % 2 else "user") for n, t in enumerate(turns)
                    )
                )

    def test_ordinary_chat_to_plan_query_and_edit_only(self):
        for line in (
            "环保海报获奖了",
            "我的羽毛球海报也拿奖了",
            "推荐一本书",
            "刚和同学吵了一架，先听我说",
        ):
            self.assertFalse(self.send(line, "我在听。")["trace"])
        ask = "现在气消了一点。还是17:00到18:00，想一个人看书，别安排要见人的。"
        self.send(
            ask,
            call(
                "plan_activity",
                day="today",
                action="create",
                activity="read",
                start="17:00",
                end="18:00",
                company="solo",
                evidence=ask,
            ),
            "可以自己读书。",
        )
        original = self.ctx["current"]
        self.assertFalse(self.send("为什么给我排这个？", "刚才你说想独处。")["trace"])
        self.assertEqual(original, self.ctx["current"])
        edit = "组会提前了，17:40就得走"
        self.send(
            edit,
            call(
                "plan_activity", action="edit", base_id=original["id"], end="17:40", evidence=edit
            ),
            "已经把结束时间改成17:40。",
        )
        now = self.ctx["current"]
        self.assertEqual(now["plan"]["end"], "17:40")
        for k in ("first", "backup"):
            slot = now["plan"][k]
            if slot:
                self.assertFalse(slot["group"])
                self.assertLessEqual(slot["return_at"], "17:40")
        line = "把这段留给爵士乐"
        self.send(
            line,
            call(
                "plan_activity", action="edit", base_id=now["id"], activity="music", evidence=line
            ),
            "换成了听歌。",
        )
        self.assertEqual(self.ctx["current"]["facts"]["activity"], "music")
        self.assertEqual(self.ctx["current"]["plan"]["start"], "17:00")
        old = self.ctx["current"]["id"]
        self.send(
            "羽毛球海报获奖了",
            call(
                "plan_activity",
                action="edit",
                base_id=old,
                activity="badminton",
                evidence="请换羽毛球",
            ),
            "祝贺你。",
        )
        self.assertEqual(old, self.ctx["current"]["id"])

    def test_model_recording_confirmation_is_not_a_command(self):
        text = "今天身体状态3分"
        self.send(
            text,
            call(
                "update_diary_draft",
                day="today",
                base_version="d0",
                operations=[dict(field="q4", op="set", value=3, evidence=text)],
            ),
            "已保存日记。",
            "已经放在草稿里，确认后保存。",
        )
        self.assertFalse(self.ctx["diary"])
        self.assertTrue(self.ctx["turns"][-1]["corrected"])

    def test_switching_transport_failure_and_cost_meter(self):
        from campuspause.remote import DeepSeek
        from campuspause.agent import Assistant

        attempts = []

        def claim():
            attempts.append(True)

        self.bot = Assistant(provider=DeepSeek(transport=self.http, reserve=claim))
        t = self.send("你好", TimeoutError(), "你好。")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(self.http.payloads), 2)
        self.assertEqual(len(t["requests"]), 2)
        self.assertEqual(t["requests"][0]["error"], "network")
        self.assertEqual(t["requests"][1]["usage"]["prompt_tokens"], 10)

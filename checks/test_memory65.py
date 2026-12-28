"""Conversation scope, provenance and consent. Inspect the actual provider payload."""

import json
from pathlib import Path

from campuspause import context, guard
from checks.support64 import Dialogue, call


def state(http):
    return json.loads(http.payloads[-1]["messages"][-1]["content"])["state"]


class Windows(Dialogue):
    def test_32_pairs_and_character_budget(self):
        for i in range(35):
            self.send(f"我给本子换了第{i}种颜色。", f"编号是{i}。")
            msgs = self.http.payloads[-1]["messages"]
            self.assertEqual(len(msgs), 2 + 2 * min(i, 32))
            self.assertEqual(len(state(self.http)["user_turn_ids"]), min(i, 32))
            self.assertEqual(state(self.http)["history_limited"], i > 32)
            if i >= 1:
                self.assertIn(f"第{max(i - 32, 0)}种", msgs[1]["content"])
        for _ in range(8):
            self.send("不要" + "选择" * 480, "不要" + "同意" * 480)
        msgs = self.http.payloads[-1]["messages"]
        self.assertLessEqual(sum(len(m["content"]) for m in msgs[1:]), 14000)
        self.assertTrue(state(self.http)["history_limited"])
        self.assertTrue(all(m["content"].startswith("不要") for m in msgs[1:-1]))
        self.assertNotIn("颜色", str(msgs))

    def test_draft_and_independent_pairs_survive_filtered_lookups(self):
        self.ctx = context.workspace("low", now="09:00")
        self.ctx["settings"]["online"] = True
        self.send("我写的展板题目是云朵。", "云朵听着挺轻。")
        self.send(
            "今天天气如何",
            call("get_weather", city="上海", day="today", start="15:00", end="16:00"),
            "模拟降水上限可看卡片。",
        )
        self.send("再说一遍刚才的天气", "刚才是模拟天气，最高降水概率为20%。")
        self.send("今天精力呢", call("forecast_energy", target_day="today"), "偏低概率约44%。")
        self.send("刚才是多少？", "44.25%左右。")
        self.send(
            "我睡眠三分，早上还在背台词。",
            call(
                "update_diary_draft",
                day="today",
                base_version="d0",
                operations=[dict(op="set", field="q2", value=3, evidence="我睡眠三分")],
            ),
            "先放在草稿。",
        )
        self.send("这轮别查天气，接着帮我写。", "可以。")
        visible = str(self.http.payloads[-1]["messages"])
        for word in ("云朵", "44.25", "台词"):
            self.assertIn(word, visible)
        for word in ("模拟降水上限", "最高降水概率", "max_rain_pct"):
            self.assertNotIn(word, visible)
        self.send("别用预测，继续回顾。", "好。")
        visible = str(self.http.payloads[-1]["messages"])
        self.assertIn("台词", visible)
        self.assertEqual(state(self.http)["review"][0]["answers"], {"q2": 3})
        self.assertIn("云朵", visible)
        for word in ("44.25", "偏低概率约44%", "0.44246"):
            self.assertNotIn(word, visible)
        self.send("不要看之前的聊天，写两句。", "好。")
        self.assertEqual(len(self.http.payloads[-1]["messages"]), 2)
        self.assertTrue(state(self.http)["history_limited"])
        self.send("现在可以，之前展板题目是什么？", "云朵。")
        self.assertIn("云朵", str(self.http.payloads[-1]["messages"]))
        self.assertIn("44.25", str(self.http.payloads[-1]["messages"]))


class Privacy(Dialogue):
    def test_immediate_reply_has_no_second_copy_or_private_retry(self):
        self.op("consent", enabled=True)
        self.op("remember", enabled=True)
        self.http.queue.extend(["墨绿色。", "我听到了，你可以慢慢说。"])
        self.op("chat", text="封面我选墨绿色。")
        payload = dict(
            op="chat",
            text="这段别记，我想聊紫藤花。",
            space="personal",
            revision=self.view["revision"],
            request_id="privateonce789",
        )
        once = self.service.change(self.owner, payload)
        self.assertEqual(once["turns"][-1]["reply"], "我听到了，你可以慢慢说。")
        self.assertTrue(once["turns"][-1]["private"])
        for obj in (
            self.service.read(self.owner, "personal"),
            self.service.change(self.owner, payload),
            self.service.cache,
            self.service.requests,
        ):
            self.assertNotIn("紫藤花", str(obj))
            self.assertNotIn("慢慢说", str(obj))
        self.assertIn("墨绿色", str(self.service.cache))
        self.view = self.service.read(self.owner, "personal")
        self.http.queue.extend([TimeoutError(), TimeoutError()])
        self.op("chat", text="先听我说，别记录这条，我在想谢幕的事。")
        self.assertFalse(self.view["can_retry"])
        self.assertNotIn("谢幕", str(self.service.cache))
        for f in Path(self.tmp.name).glob("*.sqlite3*"):
            self.assertNotIn("紫藤花".encode(), f.read_bytes())

    def test_quoted_refusals_and_other_speech_do_not_erase_prior_turns(self):
        for request in (
            "他让我别记仇。",
            "能不能把“别替我记下来”改得婉转点？",
            '帮我把"别把作业发出去"改写给同学。',
            "先不保存，等我再想想。",
        ):
            t = self.send(request, "好。")
            self.assertFalse(t.get("private"))
            self.assertEqual(t["reply"], "好。")
        self.assertEqual(len(self.ctx["history"]), 4)
        for text in ("不要把这段发给模型。", "这个不要发送给 DeepSeek。"):
            t = self.send(text)
            self.assertEqual(t["status"], "not_sent")
        self.assertEqual(guard.boundary("改写‘密码=abcdefghi’"), "blocked")
        self.assertEqual(len(self.http.payloads), 4)

    def test_mixed_refusal_does_not_drop_other_answer_and_prior_topic(self):
        self.send("给社团起个名字", "微光。")
        text = "专注两分，午休走了30分钟，这段别记。"
        t = self.send(
            text,
            call(
                "update_diary_draft",
                day="today",
                base_version="d0",
                operations=[
                    dict(op="set", field="q3", value=2, evidence="专注两分"),
                    dict(
                        op="fragment",
                        field="q6_7",
                        unit="minutes",
                        value=30,
                        evidence="午休走了30分钟",
                    ),
                ],
            ),
            "专注分在草稿里。",
        )
        self.assertTrue(t["private"])
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"], {"q3": 2})
        self.assertFalse(self.ctx["drafts"][self.ctx["day"]]["fragments"])
        self.assertNotIn("午休", str(self.ctx))
        self.assertEqual(len(self.ctx["turns"]), 1)
        self.send("之前的社团名？", "微光。")
        self.assertIn("微光", str(self.http.payloads[-1]))
        self.assertNotIn("午休", str(self.http.payloads[-1]))


class Scopes(Dialogue):
    def test_broader_window_needs_fresh_consent_and_new_history(self):
        self.op("consent", enabled=True)
        self.http.queue.append("你好。")
        self.op("chat", text="早上好。")
        raw = self.service.cache[self.owner, "personal"]
        raw["settings"]["history_window"] = 16
        v = self.service.read(self.owner, "personal")
        self.assertFalse(v["settings"]["online"])
        self.assertFalse(v["turns"])
        self.assertEqual(v["history_count"], 0)

    def test_tool_directed_optout_removes_old_results_before_next_request(self):
        self.ctx = context.workspace("low")
        self.ctx["settings"]["online"] = True
        self.send("社团叫青柠。", "青柠好。")
        self.send("请预测今天。", call("forecast_energy", target_day="today"), "约44%。")
        msg = "今天三点到四点读书，按自己的状态决定，别考虑那个概率。"
        self.send(
            msg,
            call(
                "plan_activity",
                action="create",
                day="today",
                start="15:00",
                end="16:00",
                activity="read",
                forecast_use="omit_turn",
                evidence=msg,
            ),
            "好。",
        )
        payload = str(self.http.payloads[-1]["messages"])
        self.assertNotIn("0.44246", payload)
        self.assertNotIn("约44%", payload)
        self.assertIn("青柠", payload)
        self.assertFalse(self.ctx["current"]["forecast_used"])

    def test_restoring_an_entry_cannot_reexpose_a_restricted_read(self):
        self.ctx = context.workspace("low")
        self.ctx["settings"]["online"] = True
        first = "请给我排阅读。"
        self.send(
            first,
            call("forecast_energy", target_day="today"),
            call(
                "plan_activity",
                action="create",
                day="today",
                activity="read",
                start="15:00",
                end="16:00",
                evidence=first,
            ),
            "好。",
        )
        old = self.ctx["current"]
        self.send(
            "换成散步，别查天气。",
            call(
                "plan_activity",
                action="edit",
                base_id=old["id"],
                activity="walk",
                alternative="review",
                evidence="换成散步",
            ),
            "已调整。",
        )
        p = self.ctx["current"]
        self.send(
            "别用预测，撤销。",
            call("plan_activity", action="undo", base_id=p["id"], evidence="撤销"),
            "原条件需要核对。",
        )
        self.assertNotIn("0.44246", str(self.http.payloads[-1]["messages"]))

    def test_non_action_wording_does_not_require_any_evidence_of_a_plan(self):
        for phrase in ("我把文案改好了。", "把题目换好了。", "这句话改好了，看看行吗？"):
            t = self.send("把文案换一下", phrase, "重说。")
            self.assertEqual(t["reply"], phrase)
            self.http.queue.clear()

    def test_revoking_weather_keeps_unrelated_history_and_removes_expired_forecast(self):
        from campuspause import service
        from campuspause.weather import fixture

        self.ctx["settings"]["source"] = "live"
        self.bot.weather_request = lambda url: fixture(self.ctx["day"], False)
        self.send("名字用白鹭。", "白鹭好。")
        self.send(
            "下午三点天气？",
            call("get_weather", city="上海", day="today", start="15:00", end="16:00"),
            "天气看卡片。",
        )
        self.assertTrue(self.ctx["weather"]["ok"])
        self.ctx["weather"]["expires"] = "2020-01-01T00:00:00+08:00"
        self.send("接着聊。", "可以。")
        self.assertIsNone(state(self.http)["weather"])
        self.assertNotIn("天气看卡片", str(self.http.payloads[-1]["messages"]))
        service.settings(self.ctx, {"source": "off"})
        self.send("刚才的名字呢？", "白鹭。")
        messages = self.http.payloads[-1]["messages"]
        self.assertIn("名字用白鹭", str(messages))
        self.assertNotIn("天气看卡片", str(messages))

import json
from campuspause import context
from campuspause.agent import Assistant, PROMPT
from campuspause.remote import COMPLETION_BUDGET, DEFAULT_THINKING, DeepSeek, REQUEST_LIMIT
from checks.support64 import Dialogue, call, completion


class Transport(Dialogue):
    def test_reasoning_only_inside_current_continuation_with_same_setting(self):
        marker = "EPHEMERAL_PROVIDER_FIELD"
        self.assertEqual(DEFAULT_THINKING, "disabled")
        self.assertEqual(COMPLETION_BUDGET, 2048)
        for switch in ("disabled", "enabled"):
            context.clear(self.ctx)
            self.bot = Assistant(provider=DeepSeek(transport=self.http, thinking=switch))
            self.http.payloads.clear()
            self.send("早上好", "你好。")
            self.assertEqual(len(self.http.payloads), 1)
            q = "查一下精力"
            proposed = completion(call("forecast_energy", target_day="today"))
            proposed["choices"][0]["message"]["reasoning_content"] = marker
            t = self.send(q, proposed, TimeoutError(), TimeoutError())
            self.assertEqual(t["status"], "network")
            self.assertLessEqual(len(t["requests"]), REQUEST_LIMIT)
            self.assertEqual(marker in str(self.http.payloads[-1]), switch == "enabled")
            self.assertNotIn(marker, str(self.ctx))
            self.http.queue.append("还没有昨天完整记录。")
            self.bot.send(self.ctx, q, retry=True)
            self.assertEqual(self.http.payloads[-1]["tool_choice"], "none")
            self.send("聊别的。", "行。")
            self.assertEqual(len({p["thinking"]["type"] for p in self.http.payloads}), 1)
            self.assertNotIn(marker, str(self.http.payloads[-2:]))
            self.assertNotIn(marker, str(self.ctx))
            self.assertNotIn("reasoning_content", str(self.ctx))
        self.assertLess(len(PROMPT), 500)
        with self.assertRaises(ValueError):
            DeepSeek(transport=self.http, thinking="contextual")

    def test_fixed_six_tools_and_clean_v7_schema(self):
        self.send("说一声好。", "好")
        payload = self.http.payloads[0]
        self.assertEqual(len(payload["tools"]), 6)
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(payload["model"], "deepseek-flash")
        self.assertEqual(payload["thinking"]["type"], "disabled")
        self.assertEqual(payload["temperature"], 0.3)
        self.assertIn("state", json.loads(payload["messages"][-1]["content"]))
        functions = {t["function"]["name"]: t["function"] for t in payload["tools"]}
        self.assertEqual(
            set(functions),
            {
                "forecast_energy",
                "get_weather",
                "plan_activity",
                "preview_change",
                "update_diary",
                "propose_feedback",
            },
        )
        # No evidence quote policing in any tool schema.
        for fn in functions.values():
            self.assertNotIn("evidence", fn["parameters"]["properties"])
        self.assertNotIn("base_id", functions["preview_change"]["parameters"]["required"])
        self.assertNotIn("base_id", functions["propose_feedback"]["parameters"]["required"])

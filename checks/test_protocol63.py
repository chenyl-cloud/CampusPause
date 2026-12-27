"""Acceptance invariants for the local/remote dialogue contract."""

import unittest

from campuspause.clauses import analyze
from checks.test_public63 import Trial, BOOK, GUIDE, STORY


class Authority(unittest.TestCase):
    def test_source_and_transition(self):
        raw = "他说‘去跑步’，但是 ４ 点改听歌。"
        a, b = analyze(raw)
        self.assertTrue(a.quoted and not b.quoted)
        self.assertEqual(b.transition, "但是")
        start = b.compact.index("4")
        i, j = b.source(start, start + 2)
        self.assertEqual(raw[i:j], "４ 点")

    def test_withdrawal_and_replacement(self):
        for phrase in (
            "请改成听歌，还是算了",
            "换成听歌。维持原样",
            "替我写句‘想散步’，别动原计划",
        ):
            t = Trial()
            t.say(BOOK)
            t.offer = "edit"
            result = t.say(phrase)
            self.assertTrue(
                result["stable"] and not result["tools"] and not result["changed"], phrase
            )
            result = t.say("原来想保持不变，还是帮我换成听歌吧，时间不变。")
            self.assertEqual(result["activity"], "music")
            self.assertEqual(result["tools"], ["plan_activity"])

    def test_permission_is_separate(self):
        for text in ("四，这个不想让你记", "4，这一条不用记下来"):
            t = Trial()
            t.say(STORY)
            ids = t.ctx["_chat_ids"].copy()
            t.say(GUIDE)
            reply = t.say(text)
            self.assertFalse(reply["calls"] or t.draft()["fields"])
            self.assertEqual(ids, t.ctx["_chat_ids"])
            self.assertNotIn(text, str(t.ctx))
            t.say("别再用之前的闲聊")
            self.assertFalse(t.ctx.get("_chat_ids") or t.draft()["memory"])


class SemanticProposal(unittest.TestCase):
    def test_free_answer_does_not_commit_a_weak_candidate(self):
        from checks.test_remote import intent

        for phrase in (
            "我在想听歌对学习有帮助吗？",
            "路过食堂，想找地方翻几页漫画。",
            "操场上的同学在跑步",
        ):
            t = Trial()
            t.say(BOOK)
            requests = []

            def answer(payload):
                requests.append(payload)
                return {"choices": [{"message": {"content": "这事得看你自己怎么想。"}}]}

            t.bot.provider.transport = answer
            row = t.say(phrase)
            self.assertEqual(len(requests), 1)
            self.assertEqual(requests[0]["tool_choice"], "auto")
            self.assertEqual(row["reply"], "这事得看你自己怎么想。")
            self.assertTrue(row["stable"] and not row["tools"])
            t.bot.provider.transport = lambda _: intent(
                "plan_activity", activity="swim", use=[], evidence={"activity": "游泳"}
            )
            self.assertFalse(t.say(phrase)["tools"])

    def test_promotion_needs_verifiable_goal(self):
        from checks.test_remote import intent, response
        import json

        for activity in ("music", "swim"):
            t = Trial()
            t.say(BOOK)

            def answer(payload):
                body = json.loads(payload["messages"][1]["content"])
                if "id" in body:
                    return response(dict(id=body["id"], text="{安排}。"))
                return intent(
                    "plan_activity",
                    activity=activity,
                    use=[],
                    evidence={"activity": "耳机里的歌"},
                )

            t.bot.provider.transport = answer
            result = t.say("把这段留给耳机里的歌吧")
            if activity == "music":
                self.assertEqual(result["activity"], "music")
                self.assertEqual(result["tools"], ["plan_activity"])
            else:
                self.assertTrue(result["stable"] and not result["tools"])
                self.assertEqual(result["kind"], "clarify")

    def test_duplicate_key_and_truncation(self):
        from checks.test_remote import intent

        for mode in ("duplicate", "length"):
            t = Trial()
            t.say(BOOK)
            answer = intent(
                "plan_activity", activity="music", use=[], evidence={"activity": "耳机里的歌"}
            )
            if mode == "length":
                answer["choices"][0]["finish_reason"] = "length"
            else:
                fn = answer["choices"][0]["message"]["tool_calls"][0]["function"]
                fn["arguments"] = '{"activity":"swim",' + fn["arguments"][1:]
            t.bot.provider.transport = lambda _: answer
            self.assertFalse(t.say("把这段留给耳机里的歌吧")["changed"])

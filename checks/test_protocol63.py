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

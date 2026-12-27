import unittest

from campuspause.agent import Assistant, workspace
from campuspause.remote import DeepSeek


class DiaryChat(unittest.TestCase):
    def setUp(self):
        self.context = workspace("empty")
        self.context["settings"]["online"] = True
        self.agent = Assistant(
            provider=DeepSeek(transport=lambda _: self.fail("A diary should remain on device"))
        )

    def test_note_becomes_local_draft_never_a_silent_write_or_remote_message(self):
        text = "帮我记一下昨天的日记，身体精力2分、睡眠质量4分、专注3分、情绪精力2分，运动半小时，社交1小时。"
        t = self.agent.send(self.context, text)
        self.assertEqual(t["kind"], "diary")
        self.assertEqual(
            t["draft"], {"day": "2026-12-23", "q4": 2, "q2": 4, "q3": 3, "q5": 2, "q6_7": 2, "q6_6": 3}
        )
        self.assertFalse(t["trace"])
        self.assertFalse(self.context["diary"])
        self.assertNotIn("2分", t["question"])
        self.assertNotIn("remote", t)

    def test_missing_and_ambiguous_inputs_are_not_invented(self):
        t = self.agent.send(self.context, "记录今天的日记，睡眠 7 小时，身体精力四分，运动 40 分钟。")
        self.assertEqual(t["draft"], {"day": "2026-12-24", "q4": 4, "q6_7": 2})
        t = self.agent.send(self.context, "我昨天身体精力2分，我想改一下，身体精力4分。")
        self.assertNotIn("q4", t["draft"])
        t = self.agent.send(self.context, "补记昨天日记，睡眠4分，社交2小时30分钟。")
        self.assertNotIn("q4", t["draft"])
        self.assertEqual(t["draft"].get("q6_6"), 4)
        self.assertEqual(t["draft"]["q2"], 4)
        self.assertFalse(self.context["diary"])

    def test_draft_does_not_guess_the_day_or_turn_a_future_prediction_into_an_answer(self):
        for msg in ["我想记日记，精力三分", "记录明天的身体精力4分", "昨晚精力2分，今天精力3分，记日记"]:
            t = self.agent.send(self.context, msg)
            self.assertEqual(t["kind"], "diary")
            self.assertIsNone(t["draft"])
            self.assertFalse(self.context["diary"])

    def test_diary_intent_does_not_shadow_an_activity_or_probability_question(self):
        from campuspause.notes import extract_draft

        for msg in (
            "今天17点到18点想运动40分钟",
            "今天心情很不好",
            "现在精力怎么样",
            "明天的低精力概率呢",
            "不想填日记，给我一个建议",
        ):
            self.assertIsNone(extract_draft(msg, "2026-12-24"))

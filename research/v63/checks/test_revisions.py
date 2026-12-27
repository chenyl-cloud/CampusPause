import unittest
from campuspause.agent import Assistant, workspace
from campuspause.remote import DeepSeek
from checks.test_remote import intent


class Revisions(unittest.TestCase):
    def test_exclusions_accumulate_then_user_can_change_their_mind(self):
        c = workspace("low")
        a = Assistant()
        p = a.send(c, "17:00 到 19:00 想游泳，来不及就散步。")
        self.assertEqual(p["plan"]["first"]["kind"], "swim")
        p = a.send(c, "不游泳了，改成散步吧。")
        self.assertEqual(p["plan"]["first"]["kind"], "short_walk")
        p = a.send(c, "也不想散步，换个活动。")
        self.assertNotIn("swim", [o["kind"] for o in p["plan"]["options"]])
        self.assertFalse(p["plan"]["first"]["outside"])
        p = a.send(c, "我又想游泳了，泳池开放。")
        self.assertEqual(p["plan"]["first"]["kind"], "swim")
        p = a.send(c, "换一个")
        self.assertNotEqual(p["plan"]["first"]["kind"], "swim")

    def test_explicit_time_span_not_two_identical_walk_routes(self):
        a = Assistant()
        c = workspace("low")
        p = a.send(c, "17:00 到 18:00，想散步十五分钟")
        self.assertEqual(p["plan"]["first"]["duration"], 15)
        self.assertFalse(p["plan"]["backup"]["kind"].endswith("_walk"))
        self.assertFalse(p["plan"]["changed_by_model"])
        p = a.send(c, "我今天不想出门，想在宿舍休息。")
        self.assertEqual(p["plan"]["first"]["kind"], "rest")
        self.assertFalse(p["plan"]["first"]["outside"])

    def test_vague_window_does_not_turn_into_now_and_expired_plans_are_invalid(self):
        a = Assistant()
        c = workspace()
        self.assertEqual(a.send(c, "下午有1小时，想和朋友出去走走")["kind"], "clarify")
        p = a.send(c, "下午三点开始")
        self.assertEqual((p["plan"]["start"], p["plan"]["end"]), ("15:00", "16:00"))
        ctx = workspace("personal")
        self.assertEqual(a.send(ctx, "15:00 到 16:00，想看书", now="19:00")["kind"], "clarify")
        self.assertIsNone(ctx["current"])
        r = a.send(ctx, "明天 15:00 到 16:00，想看书", now="19:00")
        self.assertEqual(r["kind"], "plan")
        self.assertEqual(r["plan"]["first"]["kind"], "read")

    def test_cannot_guess_fatigue_or_bypass_an_explicit_request_to_listen(self):
        a = Assistant(
            provider=DeepSeek(transport=lambda _: intent("plan_activity", feeling="tired", use=[]))
        )
        c = workspace()
        c["settings"]["online"] = True
        t = a.send(c, "15:00 到 17:00，想去校园散步。")
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        t = a.send(c, "先听我说，别安排。")
        self.assertEqual(t["kind"], "listen")
        self.assertFalse(t["trace"])
        t = a.send(c, "17:00 到 18:00，天气怎么样？")
        self.assertEqual([x["tool"] for x in t["trace"]], ["get_weather"])
        self.assertEqual(t["kind"], "weather")

    def test_closed_conditions_and_edits(self):
        a = Assistant()
        c = workspace()
        a.send(c, "想游泳，17:00 到 19:00")
        p = a.send(c, "泳池没开，我现在想改成去图书馆学习。")
        self.assertEqual(p["plan"]["first"]["kind"], "study")
        self.assertNotIn("alternative", c["facts"])
        p = a.send(c, "下课推迟十分钟")
        self.assertEqual(p["plan"]["start"], "17:10")

"""Public design examples. Never used as unseen evaluation cases."""
import json
import unittest
from datetime import timedelta
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from campuspause.agent import Assistant, workspace
from campuspause.clock import local_now
from campuspause.planning import family
from campuspause.remote import DeepSeek
from campuspause.service import Service
from checks.test_remote import intent, response


def mock_bot(sent):
    def transport(payload):
        body = json.loads(payload["messages"][-1]["content"])
        sent.append(body)
        if "tools" in payload:
            return intent("plan_activity", use=["get_weather"], activity="walk")
        return response(dict(id=body["id"], text="先{主选}，用{时长}，{返回}回来。"))

    return Assistant(provider=DeepSeek(transport=transport))


class Language(unittest.TestCase):
    def test_48_phrasings(self):
        goals = [("walk", "在校园", "散步"), ("read", "在图书馆", "看书"), ("music", "戴耳机", "听歌")]
        frames = ["{}，跑步和游泳都不要。", "{}。跑步和游泳都不要。",
                  "跑步和游泳都不要，{}。", "{}，不要跑步和游泳。"]
        slot = "下午四点到五点，预留十分钟。"
        for (goal, extra, verb), long, frame, multi in product(goals, (0, 1), frames, (0, 1)):
            q = frame.format("我想" + extra * long + verb)
            with self.subTest(q=q, multi=multi):
                ctx, bot = workspace("partial"), Assistant()
                ctx["settings"]["mode"] = "full"
                for msg in ([q, slot] if multi else [slot + q]):
                    t = bot.send(ctx, msg)
                self.assertEqual(ctx["facts"].get("activity"), goal)
                self.assertEqual(family(t["plan"]["first"]["kind"]), goal)
                self.assertEqual(ctx["facts"]["avoid"], ["run", "swim"])
                self.assertEqual(any(x["tool"] == "get_weather" for x in t["trace"]), goal == "walk")

    def test_reverse_and_retraction(self):
        c, bot = workspace(), Assistant()
        bot.send(c, "16:00到17:00，散步、跑步和游泳都不要")
        self.assertEqual(c["facts"]["avoid"], ["run", "swim", "walk"])
        bot.send(c, "我还是想在校园散步")
        self.assertEqual(c["facts"]["avoid"], ["run", "swim"])
        bot.send(c, "我不想在校园散步，想看书")
        self.assertEqual(c["facts"]["activity"], "read")

    def test_split_rating_and_plan(self):
        sent, c = [], workspace("empty")
        c["settings"]["online"] = True
        t = mock_bot(sent).send(c, "记一下今天体力3分，睡眠质量4分。明天16:00到17:00想散步")
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(t["draft"]["day"], c["day"])
        self.assertEqual(t["draft"]["q2"], 4)
        self.assertIn("散步", sent[0]["message"])
        self.assertNotRegex(str(sent), "体力|睡眠|3分|4分")
        self.assertFalse(c["diary"])

    def test_live_score_is_not_a_diary(self):
        c = workspace()
        t = Assistant().send(c, "我现在心情2分，帮我安排今天16点到17点")
        self.assertFalse(t.get("draft"))
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(c["facts"]["mood"], "down")


class State(unittest.TestCase):
    def test_continue_and_clarify(self):
        c, bot = workspace("empty"), Assistant()
        bot.send(c, "帮我记一下今天，身体精力3分，运动半小时")
        t = bot.send(c, "睡眠质量4分，专注3分，情绪精力2分，社交一小时。明天四点到五点想在校园散步，跑步和游泳都不要")
        self.assertEqual(t["kind"], "clarify")
        self.assertEqual(len(t["draft"]), 7)
        t = bot.send(c, "下午，预留十分钟")
        self.assertEqual(t["plan"]["start"], "16:00")
        self.assertEqual(t["plan"]["end"], "17:00")
        self.assertEqual(c["facts"]["avoid"], ["run", "swim"])

    def test_feedback(self):
        c, bot = workspace("low"), Assistant()
        bot.send(c, "16:00到17:00想走小圈")
        t = bot.send(c, "小圈走完了，还是有点累")
        self.assertEqual(t.get("reason"), "done")
        self.assertEqual(t.get("followup_feeling"), "tired")
        self.assertFalse(c["feedback"])

    def test_midnight_permissions(self):
        with TemporaryDirectory() as folder:
            app, owner = Service(Path(folder)), "a"*48
            c = app.read(owner, "personal")
            app.change(owner, dict(space="personal", revision=c["revision"], op="chat",
                                   text="不要查天气，不要用我的日记"))
            with patch("campuspause.service.local_now", return_value=local_now()+timedelta(days=1)):
                state = app.read(owner, "personal")
            self.assertTrue(state["facts"].get("skip_weather"))
            self.assertTrue(state["facts"].get("skip_forecast"))


class Expression(unittest.TestCase):
    def test_compose_hides_real_values(self):
        sent, c = [], workspace()
        c["settings"]["online"] = True
        t = mock_bot(sent).send(c, "16:00到17:00想散步")
        self.assertGreaterEqual(len(sent), 2)
        for body in sent[1:]:
            self.assertNotIn(t["plan"]["first"]["return_at"], str(body))
            self.assertNotIn("分钟", str(body))
            self.assertNotIn(t["plan"]["first"]["title"], str(body))

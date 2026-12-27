"""End-to-end consent tests with a recording, local-only transport."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from campuspause.agent import Assistant, workspace
from campuspause.remote import LISTEN, DeepSeek, RemoteError
from campuspause.service import Conflict, Service, change_settings
from checks.test_remote import intent, response
from checks.test_session61 import OWNER, TODAY

FIRST = "我刚跟队友起了争执，先听我说。"
SECOND = "他只回了句还不够好，挺委屈的。"
ASK = "我要怎么和他开口？"
ANSWER = "听到这句话，心里会挺堵的。"


class Consent(unittest.TestCase):
    def setUp(self):
        self.received = []
        self.c = workspace("steady")
        self.c["settings"]["online"] = True
        self.bot = Assistant(provider=DeepSeek(transport=self.transport))
        self.answer = ANSWER

    def transport(self, payload):
        body = json.loads(payload["messages"][-1]["content"])
        self.received.append(body)
        if payload["messages"][0]["content"].startswith(LISTEN):
            self.assertEqual([x["function"]["name"] for x in payload["tools"]], ["listen"])
            return {"choices": [{"message": {"content": self.answer}}]}
        if "tools" in payload:
            return intent("plan_activity", use=[])
        return response(dict(id=body["id"], text="{安排}。"))

    def say(self, text):
        return self.bot.send(self.c, text)

    def set_memory(self, b=True):
        change_settings(self.c, {"chat_memory": b}, True)

    def test_default_and_nonretroactive_consent(self):
        self.assertFalse(self.c["settings"]["chat_memory"])
        self.say(FIRST)
        self.say(SECOND)
        self.assertEqual(self.received[-1], {"message": SECOND})
        self.set_memory()
        self.say(ASK)
        self.assertEqual(self.received[-1], {"message": ASK})
        self.say(FIRST)
        # FIRST is a new, self-contained story. It doesn't need the earlier question.
        self.assertEqual(self.received[-1], {"message": FIRST})
        self.say(ASK)
        self.assertEqual(self.received[-1]["recent_chat"], [dict(user=FIRST, assistant=ANSWER)])
        self.set_memory(False)
        self.set_memory()
        self.say(ASK)
        self.assertEqual(self.received[-1], {"message": ASK})

    def test_two_safe_pairs_across_a_plan_and_a_review(self):
        self.set_memory()
        self.say("我有些难过，听我说。")
        self.say(FIRST)
        self.say(SECOND)
        start = len(self.received)
        t = self.say("16点到17点想读书")
        self.assertIsNotNone(t["plan"])
        self.say("为什么这样排？")
        for body in self.received[start:]:
            self.assertNotIn("recent_chat", body)
            self.assertNotIn("争执", str(body))
        t = self.say(ASK)
        self.assertEqual(t["kind"], "listen")
        self.assertFalse(t["trace"])
        self.assertEqual(
            self.received[-1],
            dict(
                message=ASK,
                recent_chat=[
                    dict(user=FIRST, assistant=ANSWER),
                    dict(user=SECOND, assistant=ANSWER),
                ],
            ),
        )
        self.assertEqual(t["remote"]["chat_pairs"], 2)
        self.assertNotIn(FIRST, str(t["remote"]))
        active = self.c["current"]
        self.set_memory(False)
        self.assertEqual(self.c["current"], active)

    def test_sensitive_data_and_utterances_are_excluded_even_when_opted_in(self):
        for phrase in (
            "我住花园路三号",
            "昨天体力两分",
            "我刚走了半小时",
            "我在上海",
            "下周一组会",
            "四点下课",
            "我和小张争执了",
            "李明和我吵架了",
            "我叫演示名",
            "我电话是13800000000",
            "测量心率为八十",
            "我的回顾写完了",
            "我刚才留了反馈",
            "明天下午有课",
            "我到操场了",
            "预报说要下雨",
            "我在宿舍3号楼402室",
            "手表显示睡得不好",
            "我下午在教室参加讨论",
        ):
            with self.subTest(phrase=phrase):
                self.c = workspace("steady")
                self.c["settings"]["online"] = True
                self.set_memory()
                self.say(phrase + "。先听我说。")
                self.say(ASK)
                self.assertEqual(self.received[-1], dict(message=ASK))
        self.assertNotIn("recent_chat", str(self.c.get("feedback")))

    def test_recheck_both_sides_and_retry(self):
        self.set_memory()
        t = self.say(FIRST)
        t["reply"] = "在寝室等吧。"
        self.say(ASK)
        self.assertEqual(self.received[-1], dict(message=ASK))
        for q in ("心率高", "我住中心路五号", "我有会议", "今天评价4分", "20:00 见"):
            with self.assertRaises(RemoteError):
                self.bot.provider.request(
                    LISTEN,
                    dict(message=ASK, recent_chat=[dict(user=FIRST, assistant=q)]),
                    "route",
                    {},
                )
        self.assertEqual(len(self.received), 2)

    def test_no_network_or_memory_without_explicit_consent(self):
        for val in ("true", 1, None):
            with self.assertRaises(ValueError):
                self.set_memory(val)
        self.set_memory()
        self.say(FIRST)
        self.say("请不要联网，先听我说")
        self.assertFalse(self.c["settings"]["chat_memory"])
        with self.assertRaises(ValueError):
            self.set_memory()
        change_settings(self.c, {"online": True, "chat_memory": True}, True)
        self.say(ASK)
        self.assertEqual(self.received[-1], dict(message=ASK))
        self.say("忘掉前面的聊天")
        self.assertFalse(self.c["settings"]["chat_memory"])
        self.assertTrue(self.c["settings"]["online"])
        self.assertEqual(len(self.received), 2)

    def test_lifecycle_and_no_persistence(self):
        with (
            TemporaryDirectory() as folder,
            patch("campuspause.service.local_now", return_value=TODAY) as now,
        ):
            app = Service(Path(folder), assistant=self.bot)

            def do(op, **kw):
                return app.change(
                    OWNER,
                    dict(
                        op=op,
                        space="personal",
                        revision=app.read(OWNER, "personal")["revision"],
                        **kw,
                    ),
                )

            do("settings", values=dict(online=True, chat_memory=True))
            t = do("chat", text=FIRST)
            self.assertNotIn("_chat_ids", t)
            do("remember", enabled=True)
            self.assertNotIn(FIRST, str(app.records.read(OWNER)))
            self.assertFalse(app.read("b" * 48, "personal")["settings"]["chat_memory"])
            self.assertFalse(app.read(OWNER, "demo")["settings"]["chat_memory"])
            self.assertFalse(do("new")["settings"]["chat_memory"])
            do("settings", values=dict(chat_memory=True))
            do("chat", text=FIRST)
            now.return_value = TODAY + timedelta(days=1)
            self.assertFalse(app.read(OWNER, "personal")["settings"]["chat_memory"])

    def test_ordinary_dispute_can_resume_after_detailed_itinerary(self):
        self.set_memory()
        for q in ("刚跟队友吵架了，挺郁闷的。", "他说我没帮忙，我觉得委屈。"):
            self.assertEqual(self.say(q)["kind"], "listen")
        self.say("16点到17点想读书，去程10分钟，回程5分钟。")
        self.say("为什么？")
        self.say("改到17点到18点")
        plan = self.c["current"]
        self.assertEqual(self.say(ASK)["kind"], "listen")
        self.assertEqual(self.c["current"], plan)
        self.assertEqual(set(self.received[-1]), {"message", "recent_chat"})
        self.assertEqual(len(self.received[-1]["recent_chat"]), 2)

    def test_spoken_revocation_applies_before_sending(self):
        for s in (
            "别再记住刚才的对话",
            "把刚才的话忘了吧",
            "关闭接续最近两轮闲聊",
            "请不要把之前的聊天带给模型",
            "不用接续之前的闲聊了",
            "关掉记忆功能",
            "先关掉记忆，我想说点别的",
            "别记住我的话",
            "不要记住我说的话",
            "这次别记了",
            "把刚才那段话忘掉",
            "不要记住下面的话",
            "关闭闲聊记忆，也不要联网",
        ):
            with self.subTest(s=s):
                self.c["settings"]["online"] = True
                self.set_memory()
                self.say(FIRST)
                before = len(self.received)
                self.say(s)
                self.assertFalse(self.c["settings"]["chat_memory"])
                self.assertNotIn("_chat_ids", self.c)
                self.assertEqual(before, len(self.received))
                if "不要联网" in s:
                    self.assertFalse(self.c["settings"]["online"])

    def test_revocation_survives_a_blocked_or_private_clause(self):
        for extra in (
            "读一下我和室友聊天那段原文",
            "我叫 纸鸢花",
            "日记里写着：纸鸢花。",
            "昨天身体精力3分",
        ):
            for s in (extra + "，关闭闲聊记忆", "关闭闲聊记忆。" + extra):
                with self.subTest(s=s):
                    self.set_memory()
                    self.say(FIRST)
                    before = len(self.received)
                    self.say(s)
                    t = self.c["turns"][-1]
                    self.assertEqual(len(self.received), before)
                    self.assertFalse(self.c["settings"]["chat_memory"])
                    self.assertNotIn("_chat_ids", self.c)
                    self.assertNotIn("纸鸢花", str(t))
                    self.assertNotIn("3分", str(t))
                    if "室友" in s:
                        self.assertEqual(t["kind"], "blocked")
                    self.say(FIRST)
                    self.say(ASK)
                    self.assertNotIn("recent_chat", self.received[-1])

    def test_separate_approval_for_diary_and_memory(self):
        self.set_memory()
        self.say(FIRST)
        before = len(self.received)
        self.say("16点到17点想看书，别把这句话记进日记。")
        self.assertTrue(self.c["settings"]["chat_memory"])
        self.assertEqual(len(self.received), before)
        self.assertEqual(self.c["facts"]["activity"], "read")
        self.say(ASK)
        self.assertEqual(self.received[-1]["recent_chat"], [dict(user=FIRST, assistant=ANSWER)])

    def test_private_details_on_either_side_stay_out_of_history(self):
        for phrase in (
            "在西门",
            "他还在江城",
            "你在海棠巷",
            "周末见面",
            "周二有面试",
            "明早排练",
            "我从海棠巷回来",
            "我刚到篮球场",
            "课后还要值班",
            "傍晚要补课",
            "晚饭后要去开小组讨论",
            "精力只给自己打了二",
            "精力值是二",
            "体力打了三",
        ):
            for speaker in ("user", "assistant"):
                with self.subTest(phrase=phrase, speaker=speaker):
                    self.set_memory(False)
                    self.set_memory()
                    self.answer = ANSWER if speaker == "user" else phrase + "。" + ANSWER
                    self.say(FIRST if speaker == "assistant" else phrase + "，" + FIRST)
                    self.answer = ANSWER
                    self.say(ASK)
                    self.assertEqual(self.received[-1], dict(message=ASK))

    def test_online_and_weather_revocation_during_requests(self):
        for stage in ("listen", "route", "compose", "weather"):
            with self.subTest(stage=stage), TemporaryDirectory() as folder:
                calls = []
                space = "personal" if stage == "weather" else "demo"

                def do(op, **kw):
                    return app.change(
                        OWNER,
                        dict(op=op, space=space, revision=app.read(OWNER, space)["revision"], **kw),
                    )

                def intercept(payload):
                    kind = (
                        "weather"
                        if isinstance(payload, str)
                        else "compose"
                        if "tools" not in payload
                        else "listen"
                        if payload["messages"][0]["content"].startswith(LISTEN)
                        else "route"
                    )
                    calls.append(kind)
                    if kind == stage:
                        do("settings", values=dict(online=False, source="off"))
                        if stage != "route":
                            raise TimeoutError
                    return self.transport(payload)

                app = Service(
                    Path(folder),
                    assistant=Assistant(
                        provider=DeepSeek(transport=intercept), weather_request=intercept
                    ),
                )
                do(
                    "settings",
                    values=dict(
                        online=stage != "weather", source="live" if stage == "weather" else "off"
                    ),
                )
                message = {"listen": FIRST, "weather": "上海16点到17点的天气怎么样？"}.get(
                    stage, "16点到17点想读书"
                )
                with self.assertRaises(Conflict):
                    do("chat", text=message)
                self.assertEqual(calls, (["route"] if stage == "compose" else []) + [stage])

    def test_revocation_before_retry(self):
        arrived, release = Event(), Event()

        def intercept(payload):
            body = json.loads(payload["messages"][-1]["content"])
            if body.get("recent_chat"):
                self.received.append(body)
                arrived.set()
                release.wait(timeout=5)
                raise TimeoutError
            return self.transport(payload)

        with TemporaryDirectory() as folder:
            app = Service(Path(folder), assistant=Assistant(provider=DeepSeek(transport=intercept)))

            def do(op, **kw):
                return app.change(
                    OWNER,
                    dict(op=op, space="demo", revision=app.read(OWNER, "demo")["revision"], **kw),
                )

            do("settings", values=dict(online=True, chat_memory=True))
            do("chat", text=FIRST)
            with ThreadPoolExecutor(1) as workers:
                result = workers.submit(do, "chat", text=ASK)
                try:
                    self.assertTrue(arrived.wait(4))
                    do("settings", values=dict(chat_memory=False))
                finally:
                    release.set()
                with self.assertRaises(Conflict):
                    result.result(timeout=5)
            self.assertEqual(len(self.received), 2)

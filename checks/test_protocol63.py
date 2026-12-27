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


class ReviewScope(unittest.TestCase):
    def test_episode_identity_and_daily_correction(self):
        t = Trial()
        t.say(GUIDE)
        t.say("午休走了半小时，我跟同学聊了一个半小时。")
        day = t.ctx["day"]
        seg = t.ctx["segments"][day]
        self.assertEqual(len({i for item in seg.values() for i in item["ids"]}), 2)
        t.say("这两个时段不是全天总量。")
        self.assertEqual(t.draft()["pending"], {"q6_7": [30], "q6_6": [90]})
        t.say("上面两段是全天总数。")
        self.assertEqual(t.draft()["fields"], dict(q6_7=2, q6_6=3))
        r = t.say("等等，聊天那项是44分钟，走路没变。")
        self.assertEqual(t.draft()["fields"], dict(q6_7=2, q6_6=2))
        self.assertIn("44", r["reply"])
        self.assertFalse(r["calls"])

    def test_multiple_days_and_overlapping_episodes(self):
        t = Trial()
        t.say(GUIDE)
        t.say("今天我和室友走了半小时，昨天跟同学聊了一小时。")
        self.assertEqual(t.draft()["pending"], dict(q6_7=[30]))
        self.assertIn("q6_6", t.ctx["segments"]["2026-12-23"])
        t.say("今天两段就是全天总量")
        self.assertFalse(t.draft()["fields"])
        t = Trial()
        t.say(GUIDE)
        t.say("上午聊了十分钟，下午又聊天半小时")
        t.say("两段都是全天总数")
        self.assertFalse(t.draft()["fields"])
        self.assertEqual(t.draft()["pending"], dict(q6_6=[10, 30]))
        t.say("全天社交40分钟")
        self.assertEqual(t.draft()["fields"], dict(q6_6=2))

    def test_refuse_and_correct_only_the_named_value(self):
        for phrase in (
            "体力4分，专注两分，专注不要记了",
            "4，专注3分，这一项不记",
            "体力就四分吧，专注不止两分",
            "体力4分，先别保存",
        ):
            t = Trial()
            t.say(GUIDE)
            r = t.say(phrase)
            self.assertEqual(t.draft()["fields"], dict(q4=4), phrase)
            self.assertFalse(r["calls"] or t.ctx.get("undated"))
        for phrase in (
            "他走了半小时",
            "明天来回要半小时",
            "前天走了40分钟",
            "我跟他说“走了40分钟，体力四分，睡眠3分”",
            "体力2.5分",
            "4，这一条不记录",
        ):
            t = Trial()
            t.say(GUIDE)
            t.say(phrase)
            self.assertFalse(t.draft()["pending"] or t.draft()["fields"], phrase)

    def test_withdraw_only_last_duration(self):
        for clause in ("午休走了30分钟", "跟同学聊了半小时"):
            t = Trial()
            t.say(GUIDE)
            reply = t.say(f"专注两分，{clause}，这段别记")
            self.assertFalse(t.draft()["pending"] or reply["calls"])
            self.assertEqual(t.draft()["fields"], {"q3": 2})
            self.assertNotIn(clause, str(t.ctx))

    def test_missing_or_stale_version_cannot_save(self):
        from campuspause.service import Service, Conflict
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            srv = Service(directory)
            owner = "a" * 48
            state = srv.read(owner, "personal")
            state = srv.change(
                owner,
                dict(op="chat", space="personal", revision=state["revision"], text="今天体力4分"),
            )
            day = state["day"]
            for kw in ({}, {"draft_version": "old"}):
                with self.assertRaises(Conflict):
                    srv.change(
                        owner,
                        dict(
                            op="entry",
                            space="personal",
                            revision=state["revision"],
                            row=state["drafts"][day],
                            **kw,
                        ),
                    )
            self.assertEqual(srv.read(owner, "personal")["diary"], [])


class ContextUse(unittest.TestCase):
    def test_switch_then_resume(self):
        for line, n in [("我想跟他道歉", 0), ("说回刚才和同学的争执，我想道歉。", 1)]:
            t = Trial()
            t.say(STORY)
            self.assertFalse(t.say("换个话题，给我讲个笑话。")["pairs"])
            self.assertEqual(t.say(line)["pairs"], n)
        t = Trial()
        t.say(STORY)
        t.say("室友借了我的书")
        self.assertFalse(t.say("我要怎么和他开口？")["pairs"])

    def test_send_only_relevant_user_evidence(self):
        from campuspause.chat_context import select, unsupported_reference
        from campuspause.remote import LISTEN, RemoteError

        t = Trial()
        t.say(STORY)
        self.assertFalse(t.say("给我写个欢迎新生的开场白。")["pairs"])
        pair = dict(user="好烦", assistant="是和室友吵架了吗？")
        self.assertFalse(select("我要怎么跟他开口？", [pair]))
        self.assertTrue(unsupported_reference("我想和他和好", "你可以跟室友说。", [pair]))
        with self.assertRaises(RemoteError):
            t.bot.provider.request(
                LISTEN, dict(message="这事儿先放下，讲个笑话", recent_chat=[pair]), "route", {}
            )

    def test_topic_can_be_resumed_over_tools_not_beyond_window(self):
        t = Trial()
        t.say(STORY)
        t.say(BOOK)
        self.assertTrue(t.say("我还在纠结刚才那次争执，先听我说。")["story_sent"])
        t.say("换个话题，想聊电影。")
        self.assertFalse(t.say("说回刚才和同学的争执。")["story_sent"])


class ExpressionChecks(unittest.TestCase):
    def test_hypotheses_and_unsent_messages(self):
        from campuspause.expression import conversational_answer

        for text in (
            "天气预报为什么不请假？今天晴天。",
            "我刚发给他了。",
            "我查了最新天气预报。",
            "你上次跟我说过这件事。",
            "我已经把计划改成了散步。",
            "他肯定是故意的。",
        ):
            self.assertFalse(conversational_answer("给我讲个笑话", text), text)
        example = "比如，咱们先聊3分钟，好吗？"
        self.assertEqual(conversational_answer("举个例子", example), example)

    def test_read_only_time_and_single_edit(self):
        from scripts.chat_evidence import card_only, bound_returns

        t = Trial()
        t.say(BOOK)
        t.offer = "edit"
        change = t.say("那帮我改成听歌")
        self.assertEqual(change["tools"], ["plan_activity"])
        self.assertEqual(change["calls"], 1)
        edit = t.ctx["turns"][-1]
        self.assertTrue(card_only(edit))
        self.assertTrue(bound_returns(edit, edit["reply"]))
        self.assertFalse(card_only(dict(edit, reply=edit["reply"].replace("16:10", "16:11"))))
        for text, expected in (("几点结束？", "16:10"), ("还剩多久？", "50 分钟")):
            r = t.say(text)
            self.assertIn(expected, r["reply"])
            self.assertFalse(r["tools"] or r["changed"] or r["calls"])
            self.assertLess(len(r["reply"]), 30)

    def test_no_forced_choice_or_booking_while_writing(self):
        for text in (
            "帮我改成听歌或散步",
            "我想换成听歌，又想换成散步。",
            "换成听歌或者散步吧，我还没决定。",
            "帮我想一句‘我今天只想听歌’，别动安排。",
        ):
            t = Trial()
            t.say(BOOK)
            t.offer = "edit"
            result = t.say(text)
            self.assertFalse(result["changed"] or result["tools"], text)

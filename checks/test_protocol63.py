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


class FollowUpRegressions(unittest.TestCase):
    """Known failure families, kept separate from the frozen first run."""

    def test_withdrawn_number_and_separate_answer(self):
        for text in ("我给五分，等一下，这项别替我写入。", "选3分，先不要再为我记录。"):
            t = Trial()
            t.say(GUIDE)
            row = t.say(text)
            self.assertFalse(
                row["calls"]
                or t.draft()["fields"]
                or any(t.ctx.get("draft_changes", {}).values())
            )
            self.assertNotIn(text.split("，")[0], str(t.ctx))
            self.assertTrue(t.draft()["memory"])
            t.say("今天体力给四分，只留在草稿，暂时不要保存。")
            r = t.say("今天睡眠2分这项不要记，专注请填三分。")
            self.assertFalse(r["calls"])
            self.assertEqual(t.draft()["fields"], {"q4": 4, "q3": 3})
            self.assertNotIn("睡眠2分", str(t.ctx))

    def test_local_review_stays_local_during_uncertainty(self):
        t = Trial()
        for text in (
            "我要填今天的问卷，朋友说她专注只有两分。",
            "假如我的情绪只有3分怎么办。",
            "今天我体力不是两分。",
            "今天我的心情是3.5分。",
            "看书时思绪总是飘走。",
        ):
            r = t.say(text)
            self.assertFalse(r["tools"] or r["calls"] or t.draft()["fields"], text)
        self.assertIn("专注", r["reply"])
        t.say("专注我选三分。")
        self.assertEqual(t.draft()["fields"], {"q3": 3})
        t = Trial()
        self.assertFalse(t.say("别填今天的问卷。")["calls"])
        self.assertFalse(t.ctx.get("focus") or t.ctx.get("drafts"))
        t.say(GUIDE)
        self.assertTrue(t.say("我想安排16:00到17:00看书。")["changed"])

    def test_meal_subtotal_and_explicit_day(self):
        for time in ("晚饭时", "午餐后"):
            t = Trial()
            t.say(f"做今天的回顾，{time}跟朋友聊天合计32分钟。")
            self.assertEqual(t.draft()["pending"], {"q6_6": [32]})
            t.say("刚才聊天那段说少了，更正为48分钟。")
            self.assertFalse(t.draft()["fields"])
            self.assertEqual(t.draft()["pending"], {"q6_6": [48]})
            t.say("全天聊天一共90分钟。")
            self.assertEqual(t.draft()["fields"], {"q6_6": 3})

    def test_switch_has_no_business_context_and_can_return(self):
        t = Trial()
        t.say(STORY)
        change = t.say("另一个问题，聊聊秋叶的颜色，不提刚才的事情。")
        self.assertEqual(change["keys"], ["message"])
        self.assertTrue(t.say("说回那件事，我怎么和他和解？")["story_sent"])
        t = Trial()
        t.say(STORY)
        for subject in ("秋叶", "稻田", "木雕"):
            self.assertFalse(t.say(f"还想聊聊{subject}，先听我说。")["pairs"])
        self.assertFalse(t.say("你记得刚才我说的是谁吗？")["pairs"])
        self.assertTrue(t.say("换个话题，帮我安排16:00到17:00看书。")["changed"])

    def test_selection_and_question_about_selection(self):
        t = Trial()
        t.say("14:00到15:00安排自习")
        changed = t.say("把之前的自习换掉，还是替我换成休息吧。")
        self.assertEqual(changed["tools"], ["plan_activity"])
        self.assertEqual(changed["activity"], "rest")
        self.assertIn("45 分钟", t.say("按现在首选我还剩多少时间？")["reply"])
        t = Trial()
        t.say(BOOK)
        t.say("我想选短版，时段不变。")
        self.assertTrue(t.say("帮我换成常规版。")["changed"])
        t.offer = "edit"
        for question in ("为什么换成了常规版？", "为何改为了常规版？", "首选还有多少余量？"):
            r = t.say(question)
            self.assertFalse(r["changed"] or r["tools"] or r["calls"])
            self.assertTrue(r["stable"])
            self.assertIn("40 分钟" if "余量" in question else "20 分钟", r["reply"])

    def test_good_news_is_not_a_request_for_advice(self):
        happy = Trial(False).say("告诉你个好消息，我的画被选中了！")
        self.assertIn("开心", happy["reply"])
        sad = Trial(False).say("本想分享个好消息，可惜比赛没能入围。")
        self.assertNotIn("开心", sad["reply"])

    def test_condition_binds_to_the_right_option(self):
        from campuspause.expression import verified

        t = Trial(False)
        t.ctx["settings"]["source"] = "clear"
        t.say("16:00到17:00想看书，备选散步")
        plan = t.ctx["turns"][-1]["plan"]
        self.assertTrue(plan["backup"]["outside"])
        for phrase in ("如果不想动，卡片里还有", "不愿意出门的话，也可以选"):
            with self.assertRaisesRegex(ValueError, "unsupported_relation"):
                verified(dict(id="x", text="{安排}。" + phrase + "{另一种}。"), "x", plan)
        text = verified(dict(id="x", text="如果不想出门，可以{安排}。或者{另一种}。"), "x", plan)
        self.assertIn(plan["first"]["title"], text)

    def test_ending_a_chat_differs_from_listening_quietly(self):
        for text in ("谢谢，先聊到这里，不用再问我啦。", "今天先聊到这儿吧，别再追问了。"):
            end = Trial(False).say(text)
            self.assertIn("聊到这", end["reply"])
            self.assertFalse(end["tools"] or end["changed"])
        listening = Trial(False).say("先听我说，不用再问我。")
        self.assertIn("听", listening["reply"])
        plan = Trial(False).say("我们先聊到这里，帮我安排16:00到17:00看书。")
        self.assertTrue(plan["changed"])
        self.assertEqual(plan["activity"], "read")

    def test_scoped_refusal_before_opening_a_review(self):
        for online in (False, True):
            t = Trial(online)
            result = t.say("专注两分，午休走了半小时，这段别记。")
            self.assertFalse(result["calls"] or result["tools"] or t.draft()["fields"])
            self.assertEqual(t.ctx.get("undated"), {"q3": 2})
            self.assertIn("昨天", result["reply"])
            t.say("是今天。")
            self.assertEqual(t.draft(), dict(fields={"q3": 2}, pending={}, memory=online))
            self.assertNotIn("半小时", str(t.ctx))

            t = Trial(online)
            t.say(BOOK)
            result = t.say("今天体力四分，这项别记，专注三分，帮我改成听歌。")
            self.assertEqual(t.draft(), dict(fields={"q3": 3}, pending={}, memory=online))
            self.assertEqual(result["tools"], ["plan_activity"])
            self.assertEqual(result["activity"], "music")
            self.assertFalse(result["calls"])
            self.assertNotIn("体力四分", str(t.ctx))

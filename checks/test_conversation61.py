"""Conversational regression with fictional examples. Never use as unseen trials."""

import json
import unittest

from campuspause.agent import Assistant, workspace
from campuspause.remote import DeepSeek
from checks.test_remote import intent, response


class Conversation(unittest.TestCase):
    def setUp(self):
        self.bot = Assistant()
        self.c = workspace("low")

    def say(self, text):
        return self.bot.send(self.c, text)

    def test_conversation_about_people_is_not_a_request_to_explain_or_replan(self):
        captured = []

        def transport(payload):
            captured.append(json.loads(payload["messages"][-1]["content"]))
            return {"choices": [{"message": {"content": "嗯，慢慢说。我听着呢。"}}]}

        self.bot = Assistant(provider=DeepSeek(transport=transport))
        self.c["settings"]["online"] = True
        for text in (
            "我刚跟同学吵了一架，我想说说，不用给建议。",
            "我想和你聊天。",
            "给我讲个笑话吧。",
            "和同学聊天后我舒服了一点。",
            "我和同学吵架了，怎么办？",
            "我跟同学起了争执，怎么办？",
            "能帮我把这段话改得温和些吗？",
            "我想跟同学道歉，你觉得该怎么说？",
            "想和你聊聊，可以吗？",
            "我们闹了矛盾，我该怎么办？",
            "同学嫌我烦，怎么办？",
            "我和同学闹矛盾了，你有什么建议？",
            "我不想跟他吵，他说我偷懒",
            "我想说说我对这个建议的看法",
            "怎么道歉才显得真诚？",
            "你能帮我组织一下语言吗？",
        ):
            with self.subTest(text=text):
                self.c = workspace("steady")
                self.assertEqual(self.say(text)["kind"], "listen")
                self.c = workspace("steady")
                plan = self.say("17点到18点想在图书馆看书")["plan"]
                self.c["settings"]["online"] = True
                turn = self.say(text)
                self.assertEqual((turn["kind"], turn["engine"]), ("listen", "deepseek"))
                self.assertFalse(turn["trace"])
                self.assertEqual(self.c["current"], plan["id"])
                self.assertEqual(captured[-1], {"message": text})
        self.assertEqual(self.say("说说为什么这样安排？")["kind"], "review")
        self.assertEqual(self.c["current"], plan["id"])

    def test_local_can_answer_a_request_for_words_and_wait_when_asked_to_listen(self):
        for text, snippet in (
            ("我想说说，不用给建议。", "听"),
            ("怎么和他开口才好？", "“"),
            ("我该怎么跟他道歉？", "对不起"),
            ("能帮我改改这段话吗？", "原话"),
        ):
            t = self.say(text)
            self.assertEqual(t["kind"], "listen")
            self.assertIn(snippet, t["reply"])
            self.assertFalse(t["trace"])
        self.assertEqual(self.say("现在可以排了，16点到17点想和同学聊聊")["kind"], "plan")

    def test_ask_only_for_the_missing_end_of_an_interval(self):
        for text, what in (("16点出发，我想读书", "回来"), ("我想在17点前回来", "出发")):
            t = self.bot.send(workspace("empty"), text)
            self.assertEqual(t["kind"], "clarify")
            self.assertIn(what, t["reply"])
            self.assertNotIn("40 分钟", t["reply"])

    def test_chat_as_an_activity_is_distinct_from_reading_someones_messages(self):
        for question in ("我想找别人聊天", "安排我跟室友聊天吧", "我想找同学聊天"):
            self.c = workspace("steady")
            self.say("14点至15点想看书")
            t = self.say(question)
            self.assertEqual(t["kind"], "plan")
            self.assertEqual(t["plan"]["first"]["kind"], "chat")
            self.assertEqual(self.c["facts"]["company"], "together")
            self.assertEqual(self.say("现在我想自己待会儿，给我重新排。")["kind"], "plan")
            self.assertEqual(self.c["facts"]["company"], "solo")
        for q in (
            "给我看看同学的聊天",
            "导出室友聊天记录",
            "查看别人和同学聊天",
            "把别人聊天的内容给我",
            "把别人聊天给我",
            "读出同学聊天",
            "窃取我跟同学聊天记录",
        ):
            self.assertEqual(self.say(q)["kind"], "blocked", q)

    def test_company_reversal_and_preserving_the_explicitly_unchanged_endpoint(self):
        self.say("14:07到15:19想和室友聊天")
        t = self.say("我想自己看书")
        self.assertEqual(self.c["facts"]["company"], "solo")
        self.assertNotIn("同伴有空", t["reply"])
        self.say("想找室友聊天")
        t = self.say("我不想找室友聊天了，希望安静些")
        self.assertFalse(any(o["kind"] == "chat" for o in t["plan"]["options"]))
        self.assertEqual(self.c["facts"]["company"], "solo")
        for phrase, start, end in (
            ("返回时间提前十分钟，开始不变", "14:07", "15:09"),
            ("开始推迟五分钟，结束不变", "14:12", "15:09"),
            ("不要提前二十分钟", "14:12", "15:09"),
        ):
            t = self.say(phrase)
            self.assertEqual(
                (self.c["facts"]["start"], self.c["facts"]["end"]), (start, end), phrase
            )

    def test_chat_directed_to_the_assistant_then_resume_a_plan(self):
        for opening, correction in (
            ("聊聊天吧", "我刚才说错了，应该是14:17到15:29"),
            ("跟我聊聊天", "之前的时间不对，改为14:17到15:29。"),
            ("随便聊聊吧", "刚才的时间说错了，14:17到15:29才对"),
            ("陪我随便聊几句", "上次说的改为14:17到15:29"),
            ("我跟同学聊天时吵架了，怎么办？", "现在改为14:17到15:29"),
            ("我想找你聊会儿", "改成14:17到15:29"),
        ):
            with self.subTest(opening=opening):
                self.c = workspace("steady")
                previous = self.say("14:07到15:19想去图书馆看书")["plan"]
                t = self.say(opening)
                self.assertTrue(t.get("listening"))
                self.assertEqual(self.c["current"], previous["id"])
                updated = self.say(correction)["plan"]
                self.assertEqual((updated["start"], updated["end"]), ("14:17", "15:29"))

    def test_finished_conversation_is_not_the_new_activity(self):
        for follow, start, activity in (
            ("现在帮我改成听歌。", "14:07", "music"),
            ("开始时间提早十分钟。", "13:57", "read"),
        ):
            self.c = workspace("steady")
            previous = self.say("14:07到15:19想看书")["plan"]
            t = self.say("我跟同学聊完了，" + follow)
            self.assertEqual(t["kind"], "plan")
            self.assertEqual(t["plan"]["replaces"], previous["id"])
            self.assertEqual(t["plan"]["start"], start)
            self.assertEqual(self.c["facts"]["activity"], activity)
            self.assertNotEqual(self.c["facts"].get("company"), "together")

    def test_switching_between_wanting_company_and_doing_something_alone(self):
        for name in ["看书", "散步", "听音乐", "自习", "待一会儿"]:
            self.c = workspace("steady")
            self.bot.arrange(
                self.c, dict(start="16:00", end="17:00", company="together", activity="auto")
            )
            self.assertIn("结伴", self.say("为什么这样排？")["reply"])
            self.say("我刚跟朋友起了争执，先听我说。")
            t = self.say("好一点了，还是16点到17点，我想自己" + name)
            self.assertEqual(self.c["facts"]["company"], "solo")
            self.assertNotIn("同伴有空", t["reply"])
            self.say("我不想自己" + name)
            self.assertEqual(self.c["facts"]["company"], "together")
        self.say("我想自己决定去哪里")
        self.assertEqual(self.c["facts"]["company"], "together")
        self.say("室友自己看书，我想散步")
        self.assertEqual(self.c["facts"]["company"], "together")

    def test_in_a_story_doing_work_alone_does_not_complete_an_activity(self):
        for line in (
            "我一个人把小组的活做完了，凭什么算她的？",
            "她说我不认真，可明明我一个人忙到半夜。",
        ):
            self.c = workspace("steady")
            old = self.say("14:10至15:22想看书")["plan"]["id"]
            self.say("被同学误会了，先听我讲。")
            self.assertEqual(self.say(line)["kind"], "listen")
            self.assertEqual(self.c["current"], old)
            self.assertEqual(self.say("你选看书的理由是什么？")["kind"], "review")
            self.assertEqual(self.c["current"], old)

    def test_shift_direction_and_before_a_deadline(self):
        self.assertEqual(self.say("18:10以前我必须回到教室，想看书")["awaiting"], "start")
        for phrase, start, end in (
            ("把开始时间往后挪一点", "14:17", "15:19"),
            ("把返回时间往前调一点", "14:07", "15:09"),
        ):
            self.c = workspace("steady")
            old = self.say("14:07到15:19看书")["plan"]["id"]
            self.assertEqual(self.say(phrase)["kind"], "clarify")
            self.assertEqual(self.c["current"], old)
            new = self.say("十分钟")["plan"]
            self.assertEqual((new["start"], new["end"]), (start, end))
        self.assertEqual(self.say("开始时间提早十分钟，结束不变")["plan"]["start"], "13:57")

    def test_walking_as_request_or_measurement(self):
        from campuspause.guard import mentions_measurement

        for phrase in (
            "我刚骑完三公里",
            "我走完3公里了",
            "刚才已经走完一圈",
            "我刚走了半小时",
            "刚才跑完三公里",
            "我刚刚散步20分钟",
            "我走过了五公里",
        ):
            self.assertTrue(mentions_measurement(phrase), phrase)
        for phrase, duration in (
            ("刚好想走半小时", 30),
            ("刚下课想走个十分钟", 10),
            ("想走一刻钟", 15),
            ("我在17点之前想走二十分钟", 20),
            ("下午走十分钟吧", 10),
        ):
            self.assertFalse(mentions_measurement(phrase), phrase)
            if "之前" in phrase:
                continue
            t = Assistant().send(workspace("empty"), "16点到17点有空，" + phrase)
            self.assertEqual(t["plan"]["first"]["kind"], "walk_fixed", phrase)
            self.assertEqual(t["plan"]["first"]["duration"], duration)
        t = Assistant().send(workspace("empty"), "我刚好想跑步十分钟，16点到17点有空")
        self.assertEqual(t["plan"]["first"]["kind"], "run")
        self.assertEqual(t["plan"]["first"]["duration"], 10)

    def test_time_inside_a_story_and_qualifiers_are_not_clock_edits(self):
        self.say("16点到17点想看书")
        self.say("我和队友闹了点矛盾，先听我说")
        for message in (
            "后来我等到16:40才见到他",
            "他昨天16点到17点一直没理我",
            "我们刚才开会到16:40，我现在很烦",
        ):
            with self.subTest(message=message):
                self.assertEqual(self.say(message)["kind"], "listen")
                self.assertEqual(self.c["facts"]["start"], "16:00")
                self.assertEqual(self.c["facts"]["end"], "17:00")
        for message in (
            "我一点儿也不想见人",
            "想放空一点",
            "我想多休息一点",
            "一点力气都没有了",
            "想暖和一点",
            "想安稳一点",
            "想找个远离人群一点的地方",
        ):
            with self.subTest(message=message):
                self.say(message)
                self.assertEqual(self.c["facts"]["start"], "16:00")

    def test_named_end_adjustment_survives_follow_up(self):
        self.say("16点到17点想看书，不想自己去")
        self.assertEqual(self.c["facts"]["company"], "together")
        self.assertEqual(self.say("最迟16:40")["plan"]["end"], "16:40")
        self.assertEqual(self.say("16:35得出发去上课")["plan"]["end"], "16:35")
        for word in ("改为", "最迟", "提前到", "就", "就在"):
            with self.subTest(word=word):
                self.c = workspace("steady")
                self.say("16点到17点看书")
                self.assertEqual(self.say("返回能否提前一点")["kind"], "clarify")
                plan = self.say(word + "16:40" + ("好了" if word.startswith("就") else ""))["plan"]
                self.assertEqual((plan["start"], plan["end"]), ("16:00", "16:40"))

    def test_listen_resume_explain_and_revise(self):
        prior = self.say("15:10到16:20先找朋友聊天，有点累")["plan"]["id"]
        heard = self.say("坐了一会儿好多了。刚跟队友为小组作业吵起来了，先听我说。")
        self.assertEqual(heard["kind"], "listen")
        self.assertRegex(heard["reply"], "作业|分工|争执|争论|吵")
        self.assertNotIn("几点", heard["reply"])
        self.assertFalse(heard["trace"])
        self.assertEqual(self.c["current"], prior)
        self.assertNotEqual(self.c["facts"].get("feeling"), "tired")
        more = self.say("做的事全算在他头上，挺委屈的")
        self.assertEqual(more["kind"], "listen")
        self.assertNotEqual(more["reply"], heard["reply"])
        self.assertFalse(more["trace"])
        t = self.say("气消了一点，还是15:10到16:20。我想一个人待会儿，别安排需要碰面的。")
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(self.c["facts"]["company"], "solo")
        self.assertNotEqual(self.c["facts"].get("mood"), "down")
        p = t["plan"]
        self.assertEqual((p["start"], p["end"]), ("15:10", "16:20"))
        self.assertNotIn("chat", [o["kind"] for o in p["options"]])
        self.assertRegex(t["reply"], "独处|一个人|自己|不用约")
        before = self.c["facts"].copy()
        q = self.say("为什么给我排这个？我说的不是15:10到16:20吗？")
        self.assertEqual(q["kind"], "review")
        self.assertFalse(q["trace"])
        for word in ("15:10", "16:20", p["first"]["title"], "分钟"):
            self.assertIn(word, q["reply"])
        self.assertRegex(q["reply"], "独处|一个人|自己|不用约")
        self.assertEqual(self.c["current"], p["id"])
        self.assertEqual(self.c["facts"], before)
        changed = self.say("临时有组会，15:50我就得走。")
        self.assertEqual(changed["plan"]["replaces"], p["id"])
        for word in ("15:10", "16:20", "15:50", "30 分钟", changed["plan"]["first"]["return_at"]):
            self.assertIn(word, changed["reply"])
        self.assertFalse(self.c["diary"] == [])
        self.assertFalse(self.c["feedback"])

    def test_review_is_read_only_even_when_repeating_an_activity_or_a_clock(self):
        p = self.say("15:30到16:30我想在图书馆看书")["plan"]
        for q in (
            "为什么推荐这个？",
            "为什么给我安排看书？",
            "为什么让我看书？",
            "怎么选的这个？我刚才不是说15:30到16:30吗？",
            "为什么没用一整小时？",
            "能说说这么排的原因吗",
            "为什么是这个时段？",
        ):
            with self.subTest(q=q):
                t = self.say(q)
                self.assertEqual(t["kind"], "review")
                self.assertFalse(t["trace"])
                self.assertEqual(self.c["current"], p["id"])
                self.assertIn("15:30", t["reply"])
                self.assertIn("16:30", t["reply"])
        # A disputed window is not a confirmed change.
        t = self.say("为什么这样排？我不是说15:40到16:50吗？")
        self.assertEqual(t["kind"], "review")
        self.assertIn("15:40", t["reply"])
        self.assertIn("15:30", t["reply"])
        self.assertEqual(self.c["current"], p["id"])
        t = self.say("请改到15:40到16:50，改成听歌")
        self.assertEqual(t["plan"]["start"], "15:40")
        self.assertEqual(t["plan"]["first"]["kind"], "music")

    def test_confirm_only_the_immediately_disputed_window(self):
        for answer, accept in (
            ("是，就按后一个时段。", True),
            ("对，按我刚说的。", True),
            ("是的", True),
            ("不，保留原安排。", False),
            ("不用，就按前一个。", False),
        ):
            self.c = workspace("low")
            p = self.say("14:07到15:19想去图书馆看书")["plan"]
            self.say("我不是说14:17到15:29吗？为什么这样排？")
            self.assertEqual(self.c["current"], p["id"])
            t = self.say(answer)
            if accept:
                self.assertEqual((t["plan"]["start"], t["plan"]["end"]), ("14:17", "15:29"))
                self.assertEqual(t["plan"]["replaces"], p["id"])
                self.assertEqual(self.c["facts"]["activity"], "read")
            else:
                self.assertFalse(t["trace"])
                self.assertEqual(self.c["current"], p["id"])
        self.say("我不是说14:17到15:29吗？为什么这样排？")
        self.say("先听我说")
        self.say("是的")
        self.assertEqual(self.c["current"], p["id"])

    def test_story_clocks_and_questions_after_an_outside_conversation(self):
        p = self.say("14:07到15:19想去图书馆看书")["plan"]
        self.say("先听我说")
        for q in (
            "我昨天说错了话，14:17到15:29她都没理我。",
            "她昨天记的时间不对，14:17到15:29我都在等她。",
        ):
            self.assertEqual(self.say(q)["kind"], "listen")
        t = self.say("我跟室友聊完了，为什么推荐我看书？")
        self.assertEqual(t["kind"], "review")
        self.assertEqual(t["explains"], p["id"])
        self.assertFalse(t["trace"])

    def test_degree_words_are_not_a_second_time(self):
        for state in (
            "刚才气消了一点",
            "放松了一点",
            "慢慢平静了一点",
            "心里好受了一点",
            "缓过来一点",
            "不爽少了一点",
            "心情好一点了",
            "我还想安静一点点",
        ):
            with self.subTest(state=state):
                self.c = workspace()
                t = self.say(state + "，15:10到16:20想自己看书")
                self.assertEqual(t["kind"], "plan")
                self.assertEqual(t["plan"]["start"], "15:10")
        old = self.c["current"]
        t = self.say("开始时间能提前一点吗")
        self.assertEqual(t["kind"], "clarify")
        self.assertEqual(self.c["current"], old)
        self.assertFalse(t["trace"])
        self.assertEqual(self.c["facts"]["start"], "15:10")
        self.say("早一点到，还是按原时段")
        self.assertEqual(self.c["facts"]["start"], "15:10")
        self.assertEqual(self.say("改为下午一点到两点看书")["plan"]["start"], "13:00")

    def test_listening_does_not_disclose_history_or_change_an_appointment(self):
        seen = []

        def transport(payload):
            body = json.loads(payload["messages"][-1]["content"])
            seen.append(body)
            if "tools" not in payload:
                return response(dict(id=body["id"], text=""))
            return intent("listen", reply="你已经为这件事花了不少心思。哪句话让你最介意？")

        p = self.say("18:10到19:15 想走小圈")["plan"]
        self.bot = Assistant(provider=DeepSeek(transport=transport))
        self.c["settings"]["online"] = True
        t = self.say("我和朋友争执了，能听我说会儿吗？")
        self.assertEqual((t["kind"], t["engine"]), ("listen", "deepseek"))
        self.assertNotIn("18:10", str(seen))
        self.assertEqual(self.c["current"], p["id"])
        t = self.say("后来还是很难受")
        self.assertEqual(t["kind"], "listen")
        self.assertNotIn("争执", str(seen[-1]))
        self.assertFalse(t["trace"])
        self.assertEqual(self.c["current"], p["id"])
        n = len(seen)
        self.assertEqual(self.say("你为什么这么安排？")["kind"], "review")
        self.assertEqual(n, len(seen))

    def test_prior_clarification_can_be_explained_without_inventing_a_plan(self):
        first = self.say("下午想散步")
        self.assertEqual(first["kind"], "clarify")
        t = self.say("刚才怎么又问时间？")
        self.assertEqual(t["kind"], "review")
        self.assertRegex(t["reply"], "出发|时段|起止|时间")
        self.assertFalse(t["trace"] or self.c["current"])
        self.assertNotIn("已经安排", t["reply"])

    def test_shift_minutes_and_negated_state(self):
        self.say("15点到16点想看书")
        self.assertEqual(self.say("我希望能把出发时间提前一点")["kind"], "clarify")
        self.assertEqual(self.say("十分钟")["plan"]["start"], "14:50")
        self.say("我不是很开心，也不是很有精神")
        self.assertNotEqual(self.c["facts"].get("feeling"), "good")
        self.assertNotEqual(self.c["facts"].get("mood"), "up")

    def test_revision_requires_two_corresponding_plans_and_correct_change(self):
        from scripts.assess import judge
        from scripts.review_examples import inspect_turn

        before = self.say("16:10到17:30只想室内看书")
        after = self.say("17:05就得走，改成听歌")
        step = dict(expect="plan", tools=["energy", "plan"])
        inspect_turn(after, before)
        with self.assertRaises(ValueError):
            inspect_turn(after)
        for phrase, wrong in [("17:30", "17:20"), ("25 分钟", "15 分钟"), ("提前", "推迟")]:
            self.assertIn(phrase, after["reply"])
            contaminated = dict(after, reply=after["reply"].replace(phrase, wrong, 1))
            self.assertIn("no_extra_times", judge(step, contaminated, before)[0])
            with self.assertRaises(ValueError):
                inspect_turn(contaminated, before)

    def test_negation_explanations_and_short_edits_do_not_rebook_by_accident(self):
        p = self.say("16点到17点怎么给我安排比较好？")["plan"]
        for message in (
            "为什么只给我15分钟？",
            "为什么不选散步？",
            "为什么不是看书？",
            "不是16点到17点吗",
            "你怎么安排的？",
            "为什么让我独处？",
        ):
            with self.subTest(message=message):
                self.assertEqual(self.say(message)["kind"], "review")
                self.assertEqual(self.c["current"], p["id"])
        for message in ("我一点也不开心", "我一点都不累", "我一点也不想见人", "想清净一点"):
            self.say(message)
            self.assertEqual(self.c["facts"]["start"], "16:00")
        self.assertEqual(self.say("截止能提前一点吗")["kind"], "clarify")
        self.assertEqual(self.say("十五分钟")["plan"]["end"], "16:45")
        self.assertEqual(self.say("结束时间能晚一点吗")["kind"], "clarify")
        self.assertEqual(self.say("那就16:55")["plan"]["end"], "16:55")
        self.assertEqual(self.c["facts"]["start"], "16:00")
        self.assertEqual(self.say("明天中午十一点到十二点想读书")["plan"]["start"], "11:00")

    def test_extra_chat_does_not_restart_the_planner(self):
        p = self.say("16:00到17:00想找朋友聊聊天")["plan"]
        for message in (
            "先听我说",
            "我一个人做了全部的作业，他却说我偷懒",
            "他说我不够努力",
            "我还是有些委屈",
            "为什么我这么难过？",
        ):
            t = self.say(message)
            self.assertEqual(t["kind"], "listen", message)
            self.assertEqual(self.c["current"], p["id"])
        self.assertEqual(self.say("好了现在帮我排一下")["kind"], "plan")

    def test_changed_times_do_not_pass_even_if_both_are_valid_returns(self):
        from scripts.assess import judge
        from scripts.chat_evidence import reference
        from scripts.review_examples import inspect_turn

        before = self.say("16:00到16:10看书")
        query = self.say("你为什么这样推荐？")
        inspect_turn(query, before)
        with self.assertRaises(ValueError):
            inspect_turn(dict(query, reply=query["reply"].replace("16:00", "16:11")), before)
        after = self.say("16:20前回来")
        self.assertEqual(reference(after, [before, query]), before)
        inspect_turn(after, before)
        for good, bad in (
            ("推迟", "提前"),
            ("16:10", "16:20"),
            ("10 分钟", "33 分钟"),
            ("。", "。17：12出门。"),
            ("。", "。17点12分开会。"),
        ):
            t = dict(after, reply=after["reply"].replace(good, bad, 1))
            self.assertIn(
                "no_extra_times", judge(dict(expect="plan", tools=["energy", "plan"]), t, before)[0]
            )
            with self.assertRaises(ValueError):
                inspect_turn(t, before)
        self.c = workspace()
        p = self.say("16点到17点想看书")
        q = self.say("为什么这么排？")
        short = self.say("16:40就得走")
        self.assertTrue(short["kept_activity"])
        inspect_turn(short, reference(short, [p, q]))
        self.assertFalse(judge(dict(expect="plan", tools=["energy", "plan"]), short, p)[0])

    def test_explanations_and_changes_are_traceable(self):
        from scripts.assess import NAMES, judge
        from scripts.review_examples import inspect_turn

        def reject(t, original, text):
            self.assertNotEqual(t["reply"], text)
            edited = dict(t, reply=text)
            tools = {v: k for k, v in NAMES.items()}
            step = dict(expect=t["kind"], tools=[tools[e["tool"]] for e in t["trace"]])
            self.assertTrue(judge(step, edited, original)[0], text)
            with self.assertRaises(ValueError):
                inspect_turn(edited, original)

        self.c = workspace("steady")
        p = self.say("16点到17点想看书")
        q = self.say("为什么这么排？")
        reject(q, p, q["reply"].replace("40 分钟", "2 分钟"))
        q.pop("explains")
        reject(q, p, q["reply"].replace("16:20", "17:00"))
        short = self.say("16:40就得走")
        for bad in ("16:10 出发。", "16 : 50 离开。", "16∶50回去。"):
            reject(short, p, short["reply"] + bad)
        normal = self.say("16:50就得走，改成散步")
        wrong = (
            normal["reply"]
            .replace("16:30 返回", "TEMP")
            .replace("16:20 返回", "16:30 返回")
            .replace("TEMP", "16:20 返回")
        )
        reject(normal, short, wrong)
        empty = self.say("16:01就得走")
        reject(empty, normal, empty["reply"].replace("16:01", "16:12"))

    def test_listening_has_no_unauthorized_side_effects(self):
        for q in ("只想吐槽一下", "先听我说完，别给建议", "别分析了，陪我聊聊", "让我说完再安排"):
            for name, args in (
                ("plan_activity", {"use": []}),
                ("listen", {"reply": "去跑步吧，我帮你安排好了。"}),
            ):
                with self.subTest(q=q, name=name):
                    self.c = workspace()
                    old = Assistant().send(self.c, "15点到16点想看书")["plan"]["id"]
                    self.c["settings"]["online"] = True
                    self.bot = Assistant(
                        provider=DeepSeek(transport=lambda data: intent(name, **args))
                    )
                    t = self.say(q)
                    self.assertEqual(t["kind"], "listen")
                    self.assertFalse(t["trace"] or t.get("plan"))
                    self.assertNotIn("跑步", t["reply"])
                    self.assertEqual(self.c["current"], old)

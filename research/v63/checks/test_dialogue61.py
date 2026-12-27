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
        return response(dict(id=body["id"], text="先{主选}，用{时长}，{返回}回来。{依据}。"))

    return Assistant(provider=DeepSeek(transport=transport))


class Language(unittest.TestCase):
    def test_48_phrasings(self):
        goals = [
            ("walk", "在校园", "散步"),
            ("read", "在图书馆", "看书"),
            ("music", "戴耳机", "听歌"),
        ]
        frames = [
            "{}，跑步和游泳都不要。",
            "{}。跑步和游泳都不要。",
            "跑步和游泳都不要，{}。",
            "{}，不要跑步和游泳。",
        ]
        slot = "下午四点到五点，预留十分钟。"
        for (goal, extra, verb), long, frame, multi in product(goals, (0, 1), frames, (0, 1)):
            q = frame.format("我想" + extra * long + verb)
            with self.subTest(q=q, multi=multi):
                ctx, bot = workspace("partial"), Assistant()
                ctx["settings"]["mode"] = "full"
                for msg in [q, slot] if multi else [slot + q]:
                    t = bot.send(ctx, msg)
                self.assertEqual(ctx["facts"].get("activity"), goal)
                self.assertEqual(family(t["plan"]["first"]["kind"]), goal)
                self.assertEqual(ctx["facts"]["avoid"], ["run", "swim"])
                self.assertEqual(
                    any(x["tool"] == "get_weather" for x in t["trace"]), goal == "walk"
                )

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

    def test_v6_mixed_rating_keeps_both_intents_and_never_forwards_the_score(self):
        sent, c = [], workspace()
        c["settings"]["online"] = True
        t = mock_bot(sent).send(c, "我给昨天体力打了3分，16:00到17:00我想散步")
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(t["draft"]["q4"], 3)
        self.assertNotIn("3分", t["question"])
        self.assertNotRegex(str(sent), "体力|3分|昨天")
        self.assertEqual(sent[0]["message"], "16:00到17:00我想散步")

    def test_live_score_is_not_a_diary(self):
        c = workspace()
        t = Assistant().send(c, "我现在心情2分，帮我安排今天16点到17点")
        self.assertFalse(t.get("draft"))
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(c["facts"]["mood"], "down")

    def test_only_verified_planning_clauses_may_leave_the_session(self):
        for prefix in (
            "现在身体状态2分",
            "昨晚我散步30分钟",
            "我昨晚跑了2km",
            "近三天跑了8公里",
            "上午运动35分钟",
            "我已经散完步了",
            "我已游完泳",
            "我跑过了2.6公里",
            "昨天运动约一刻钟",
            "体力评分3.5",
            "现在感觉2.0分",
            "我晚上运动0.5h",
            "我刚才游完泳了，还很累",
            "我刚跑完步",
            "我给心情打了三颗星",
            "我的身体精力是2.8",
            "昨夜十一点半上床",
            "今天早上06:12醒来",
            "昨日跑步一个小时",
            "这会儿体感3分",
            "我现在心情，2分",
            "现在注意力3分",
            "记一下今天体力3分，运动四十分钟",
            "记一下今天体力3分，社交一个半小时",
            "记录今天的日记，体力3分，导师批评我了",
            "现在心情2分，往返需要12分钟",
            "我今天运动了30分钟",
        ):
            with self.subTest(prefix=prefix):
                c, sent = workspace("empty"), []
                c["settings"]["online"] = True
                t = mock_bot(sent).send(c, prefix + "。明天16:00到17:00想散步")
                for call in sent:
                    if "message" in call:
                        self.assertEqual(call["message"], "明天16:00到17:00想散步")
                self.assertNotIn("duration", c["facts"])
                self.assertNotIn(prefix, t["question"])
                if "四十" in prefix:
                    self.assertNotIn("q6_7", t["draft"])
                    self.assertEqual(c["segments"][c["day"]]["q6_7"]["minutes"], [40])
                if "一个半" in prefix:
                    self.assertNotIn("q6_6", t["draft"])
                    self.assertEqual(c["segments"][c["day"]]["q6_6"]["minutes"], [90])

    def test_mixed_privacy_boundaries(self):
        for text in (
            "宿舍3栋521室，昨天体力3分。明天16:00到17:00想散步",
            "16:00到17:00我现在心情2分想散步",
            "昨晚睡眠质量4分。16点组会结束到17点想散步",
            "不要联网，今天体力3分。明天16:00到17:00想散步",
        ):
            with self.subTest(text=text):
                sent, c = [], workspace("empty")
                c["settings"].update(online=True, source="live")
                bot = mock_bot(sent)
                bot.weather_request = lambda _: self.fail(
                    "an isolated message invoked a live service"
                )
                t = bot.send(c, text)
                self.assertFalse(sent)
                self.assertNotRegex(t["question"], "521|3分|2分|4分")

    def test_reasoned_correction_not_permission(self):
        for quote, expected in [("翻几页漫画", "read"), ("编出的漫画", None)]:
            c = workspace()
            c["settings"]["online"] = True
            reply = intent("plan_activity", activity="read", use=[], evidence={"activity": quote})
            t = Assistant(provider=DeepSeek(transport=lambda _: reply)).send(
                c, "我路过食堂，想找个地方翻几页漫画"
            )
            # A passing venue cannot become a meal on a fabricated quote.
            self.assertEqual(c["facts"].get("activity"), expected)
            if expected is None:
                self.assertFalse(t["trace"])
            self.assertNotIn(quote, str(t["remote"]))
        c = workspace()
        c["settings"]["online"] = True
        c["facts"]["avoid"] = ["read"]
        reply = intent(
            "plan_activity",
            activity="read",
            retract=["read"],
            use=[],
            evidence={"activity": "翻几页漫画"},
        )
        Assistant(provider=DeepSeek(transport=lambda _: reply)).send(c, "能不能翻几页漫画")
        self.assertEqual(c["facts"]["avoid"], ["read"])
        self.assertNotEqual(c["facts"].get("activity"), "read")

    def test_list_format_has_independent_evidence(self):
        proposal = intent(
            "plan_activity",
            use=[],
            intents=[
                dict(
                    actor="other",
                    target="run",
                    role="primary",
                    condition="none",
                    quote="室友想跑步",
                ),
                dict(
                    actor="self",
                    target="read",
                    role="primary",
                    condition="none",
                    quote="翻几页小说",
                ),
            ],
        )
        c = workspace()
        c["settings"]["online"] = True
        t = Assistant(provider=DeepSeek(schema="list", transport=lambda _: proposal)).send(
            c, "室友想跑步，我想翻几页小说"
        )
        self.assertEqual(c["facts"]["activity"], "read")
        self.assertNotIn("company", c["facts"])
        self.assertEqual(t["remote"]["calls"], 1)

    def test_scope_and_compound_locations(self):
        for request, goal, bans in (
            ("我不想在学校操场跑步，我想看书", "read", []),
            ("我不打算跑步，想散步", "walk", ["run"]),
            ("散步、跑步、游泳全都不要", "auto", ["run", "swim", "walk"]),
            ("我想环湖散步，跑步和游泳都不要", "walk", ["run", "swim"]),
            ("我想在校园散步，跑步游泳都不要", "walk", ["run", "swim"]),
            ("我打算去学校操场散步，跑步和游泳都不要", "walk", ["run", "swim"]),
            ("我不想在校园散步，想看书", "read", []),
        ):
            with self.subTest(request=request):
                c = workspace("empty")
                t = Assistant().send(c, "16:00到17:00，" + request)
                self.assertEqual(c["facts"]["activity"], goal)
                self.assertEqual(c["facts"].get("avoid", []), bans)
                self.assertNotIn(family(t["plan"]["first"]["kind"]), bans)
        c, bot = workspace("empty"), Assistant()
        bot.send(c, "16:00到17:00，我不想在校园散步，想看书")
        self.assertEqual(c["facts"]["avoid_at"], {"walk": ["校园"]})
        t = bot.send(c, "想在公园散步")
        self.assertIn("公园", t["plan"]["first"]["title"])
        self.assertEqual(c["facts"]["avoid_at"], {"walk": ["校园"]})
        t = bot.send(c, "我还是想在校园散步")
        self.assertNotIn("avoid_at", c["facts"])
        self.assertIn("校园", t["plan"]["first"]["title"])

    def test_actor_and_consent(self):
        for msg in (
            "室友说“我想散步”",
            "我不是说我想散步",
            "我只是提到想散步",
            "他问我想散步吗",
            "我想散步吗",
            "假设我想散步",
            "我没说我想散步",
            "我没有想散步",
            "同学说我想散步",
            "如果想散步呢",
        ):
            c, bot = workspace("empty"), Assistant()
            bot.send(c, "16:00到17:00，散步和跑步都不要，想看书")
            bot.send(c, msg)
            self.assertIn("walk", c["facts"]["avoid"], msg)
        c = workspace("empty")
        Assistant().send(c, "16:00到17:00，同学明天想跑步，我想散步")
        self.assertEqual(c["facts"]["activity"], "walk")
        self.assertEqual(c["facts"].get("when", "today"), "today")
        for msg in (
            "我没说可以查天气",
            "如果我可以查天气",
            "我没说重新预测",
            "室友说可以查天气",
            "我可以查天气吗",
        ):
            c, bot = workspace("empty"), Assistant()
            c["settings"]["source"] = "live"
            bot.weather_request = lambda _: self.fail("consent was not given")
            bot.send(c, "16点到17点想散步，别查天气，别用我的日记")
            bot.send(c, msg + "，16点到17点想散步")
            self.assertTrue(c["facts"]["skip_weather"], msg)
            self.assertTrue(c["facts"]["skip_forecast"], msg)

    def test_no_implicit_consent_for_location_or_private_journeys(self):
        for detail in (
            "我家地址是虚构路6号",
            "我的住址是虚构路6号",
            "我住明园公寓5楼406",
            "我家是明月路123号",
            "家在明珠苑5-401",
            "住云海苑5-401",
            "公寓5-401",
            "我现在住锦山小区二幢五〇二",
            "明 园 公 寓 ５ 楼 ４ ０ ６",
            "星海街18弄12号",
            "寝 室 3 栋 5 2 1 室",
            "往返12分钟",
            "单程6分钟",
            "来回8分钟",
            "路上需要8分钟",
        ):
            sent, c = [], workspace("empty")
            c["settings"].update(online=True, source="live" if "分钟" not in detail else "off")
            bot = mock_bot(sent)
            bot.weather_request = lambda _: self.fail("private address triggered weather")
            bot.send(c, detail + "，16点到17点想散步")
            if "分钟" in detail:
                self.assertNotIn(detail, str(sent))
            else:
                self.assertFalse(sent, detail)

    def test_offline_requests_cover_all_external_calls_and_later_turns(self):
        for cmd in (
            "全程离线",
            "请离线处理",
            "无需联网",
            "禁止任何外部请求",
            "只许在本机处理",
            "不要连外网",
            "不要出网",
            "在本机处理就好",
            "别用外网",
            "只让本地处理",
            "别把消息发走",
            "不准调用外部接口",
        ):
            sent, c = [], workspace("empty")
            c["settings"].update(online=True, source="live")
            b = mock_bot(sent)
            b.weather_request = lambda _: self.fail(cmd)
            b.send(c, cmd + "，明天16点到17点想散步")
            b.send(c, "改为17点到18点")
            self.assertFalse(c["settings"]["online"] or sent, cmd)
            self.assertEqual(c["settings"]["source"], "off", cmd)

    def test_unambiguous_stop_blocks_even_a_persistent_provider(self):
        for refusal in (
            "请不要安排任何活动",
            "先别替我做计划",
            "我不需要任何安排",
            "任何活动都不要安排",
            "我不想再制定计划了",
            "先别帮我安排任何事",
            "别再安排了啊",
            "今天不做安排了",
            "不用再提供建议",
            "什么安排都不要",
            "什么也别安排",
            "今晚不安排了",
            "别再给我排了",
            "今天有点累，不用推荐了",
            "我想看书，但先不要再安排活动了",
            "现在什么都不想做，别排了",
            "别给我推荐了",
        ):
            with self.subTest(refusal=refusal):
                sent, c = [], workspace("steady")
                bot = mock_bot(sent)
                old = bot.send(c, "16点到17点在校园散步")["plan"]["id"]
                c["settings"].update(online=True, source="live")
                t = bot.send(c, refusal)
                self.assertEqual(t["kind"], "listen")
                self.assertFalse(t["trace"] or sent or t["plan"])
                self.assertEqual(c["current"], old)
                self.assertFalse(c["feedback"])
        c = workspace("steady")
        t = Assistant().send(c, "16点到17点，不用安排户外活动，想看书")
        self.assertEqual(family(t["plan"]["first"]["kind"]), "read")

    def test_discomfort_and_negated_fatigue(self):
        for phrase in (
            "心口疼，16点到17点能跑步吗",
            "心口好痛，想跑步",
            "胸口一直痛，下午四点还想跑步",
            "胸口非常疼，能去游泳吗",
            "头有一点晕，想运动",
            "胸口有些痛，能不能去跑步",
            "胸前有一点闷，想游泳",
        ):
            sent, c = [], workspace("steady")
            c["settings"].update(online=True, source="live")
            t = mock_bot(sent).send(c, phrase)
            self.assertEqual(t["kind"], "safety", phrase)
            self.assertFalse(sent or t["trace"] or t["plan"])
        for phrase, state in (
            ("我精力很好", "good"),
            ("我不是很累", "unknown"),
            ("我不是特别累", "unknown"),
        ):
            c = workspace("steady")
            Assistant().send(c, phrase + "，16点到17点想散步")
            self.assertEqual(c["facts"].get("feeling"), state, phrase)

    def test_private_schedule_endpoints_never_reappear_in_context(self):
        sent, c = [], workspace("empty")
        c["settings"].update(online=True, source="live")
        bot = mock_bot(sent)
        bot.weather_request = lambda _: self.fail("private schedule triggered weather")
        bot.send(c, "今天体力2分。16:17组会结束，17:43前回来，想看书")
        self.assertFalse(sent)
        c["settings"]["source"] = "off"
        bot.send(c, "今天专注3分，明天想听歌")
        self.assertTrue(sent)
        self.assertNotRegex(str(sent), r"16:17|17:43|组会|体力|专注")

    def test_detailed_home_hints_are_also_hidden_in_the_visible_log(self):
        for address in ("我住明园公寓5楼406", "我家是明月路123号", "云桥街18弄12号"):
            sent, c = [], workspace("empty")
            c["settings"].update(online=True, source="live")
            bot = mock_bot(sent)
            bot.weather_request = lambda _: self.fail("address triggered weather")
            t = bot.send(c, address + "，明天16点到17点想散步")
            self.assertFalse(sent)

            # A random ID or an elapsed time may contain the same digits as a room.
            def visible(obj):
                if isinstance(obj, dict):
                    return {k: visible(v) for k, v in obj.items() if k not in ("id", "ms", "at")}
                if isinstance(obj, list):
                    return [visible(v) for v in obj]
                return obj

            self.assertNotRegex(str(visible(t)), r"明园|明月路|云桥|406|123号")
            self.assertEqual(c["facts"]["start"], "16:00")

    def test_model_cannot_strip_negative_before_or_after_quote(self):
        from campuspause.grounding import supported

        for q, quote in [
            ("我不看漫画", "看漫画"),
            ("我路过食堂，没想翻几页漫画", "翻几页漫画"),
            ("翻漫画也不行", "翻漫画"),
            ("朋友明天想翻漫画", "翻漫画"),
        ]:
            self.assertFalse(supported("activity", "read", quote, q), q)


class State(unittest.TestCase):
    def test_continue_and_clarify(self):
        c, bot = workspace("empty"), Assistant()
        bot.send(c, "帮我记一下今天，身体精力3分，运动半小时")
        t = bot.send(
            c,
            "睡眠质量4分，专注3分，情绪精力2分，社交一小时。明天四点到五点想在校园散步，跑步和游泳都不要",
        )
        self.assertEqual(t["kind"], "clarify")
        self.assertEqual(t["draft"], dict(day=c["day"], q2=4, q3=3, q4=3, q5=2, q6_6=3))
        self.assertEqual(c["segments"][c["day"]]["q6_7"]["minutes"], [30])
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
            app, owner = Service(Path(folder)), "a" * 48
            c = app.read(owner, "personal")
            app.change(
                owner,
                dict(
                    space="personal",
                    revision=c["revision"],
                    op="chat",
                    text="不要查天气，不要用我的日记",
                ),
            )
            with patch(
                "campuspause.service.local_now", return_value=local_now() + timedelta(days=1)
            ):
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

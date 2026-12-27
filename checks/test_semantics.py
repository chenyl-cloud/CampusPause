"""Cross-turn behavior of the V6 conversation endpoint, with no network calls."""

import json
import unittest

from campuspause.agent import Assistant, workspace
from campuspause.planning import family
from campuspause.remote import DeepSeek
from checks.test_remote import intent, response


class Meaning(unittest.TestCase):
    def setUp(self):
        self.c = workspace("steady")
        self.bot = Assistant()

    def say(self, question):
        return self.bot.send(self.c, question, now="16:30")

    def test_refuse_a_list_in_either_direction_without_losing_a_positive_request(self):
        for phrase in (
            "别给我安排跑步或游泳",
            "跑步、游泳都不要",
            "不想游泳或者跑步",
            "不想跑步和游泳",
            "跑步，游泳这两项都不想去",
            "不要跑步、游泳和骑车",
        ):
            with self.subTest(phrase):
                ctx = workspace()
                t = self.bot.send(ctx, f"17:00到19:00，{phrase}，想听歌")
                banned = {"swim", "run"} | ({"cycle"} if "骑车" in phrase else set())
                self.assertEqual(set(ctx["facts"].get("avoid", [])), banned)
                self.assertEqual(t["plan"]["first"]["kind"], "music")
                self.assertFalse(banned & {family(o["kind"]) for o in t["plan"]["options"]})
        self.assertEqual(
            self.say("17:00到19:00，别安排跑步，游泳可以")["plan"]["first"]["kind"], "swim"
        )

    def test_mention_is_not_revocation_and_clarification_never_replaces_a_plan(self):
        t = self.say("17点到19点，游泳和跑步都不要，我想听歌")
        self.assertEqual(t["plan"]["first"]["kind"], "music")
        t = self.say("室友想游泳，我想听歌")
        self.assertEqual(t["plan"]["first"]["kind"], "music")
        self.assertEqual(self.c["facts"]["avoid"], ["run", "swim"])
        current = self.c["current"]
        t = self.say("游泳需要多久？")
        self.assertEqual(self.c["current"], current)
        self.assertIn("估", t["reply"])
        self.assertFalse(t["trace"])
        self.assertEqual(self.c["facts"]["avoid"], ["run", "swim"])
        t = self.say("改主意了，还是去游泳")
        self.assertEqual(t["plan"]["first"]["kind"], "swim")
        self.assertEqual(self.c["facts"]["avoid"], ["run"])

    def test_conditional_backup_is_local_and_is_not_a_weather_observation(self):
        for condition in (
            "下雨就室内看书",
            "如果下雨就留在室内看书",
            "要是有雨就换成去图书馆看书",
            "下雨的话只在室内阅读",
            "不行就留在室内看书",
        ):
            for source, want in (("clear", "walk"), ("rain", "read"), ("off", "read")):
                with self.subTest(source=source, condition=condition):
                    c = workspace()
                    c["settings"]["source"] = source
                    t = self.bot.send(c, f"下午五点到六点想去操场走走，{condition}")
                    self.assertEqual(family(t["plan"]["first"]["kind"]), want)
                    self.assertEqual(bool(t["weather"]), source != "off")
                    self.assertNotIn("wet_now", c["facts"])
                    if source == "off":
                        self.assertIn("天气未确认", t["reply"])
        # Venue belongs to the fallback even if there's a number and a condition.
        self.say("17:00到18:00想散步，如果下雨就在室内看书15分钟，往返8分钟。")
        t = self.say("组会提前20分钟")
        self.assertEqual(t["plan"]["first"]["return_at"], "17:30")
        self.assertEqual(t["plan"]["backup"]["return_at"], "17:23")

    def test_completed_background_and_actual_feedback_are_different(self):
        for previous in ("", "15点到16点想散步"):
            for fact in (
                "我刚完成了作业",
                "写完了作业",
                "刚做完了实验",
                "作业还没做完",
                "我已经完成了小组报告",
            ):
                with self.subTest(previous=previous, fact=fact):
                    c = workspace()
                    if previous:
                        self.bot.send(c, previous)
                    t = self.bot.send(c, fact + "，17点到18点想休息")
                    self.assertEqual(t["kind"], "plan")
                    self.assertEqual(t["plan"]["first"]["kind"], "rest")
                    self.assertFalse(c["feedback"])
        self.say("17:00到18:30想自习，备选是听音乐")
        t = self.say("刚才的散步已完成")
        self.assertEqual(t["kind"], "clarify")
        self.assertNotIn("for_plan", t)
        self.assertFalse(t["trace"])
        t = self.say("刚才的听歌已完成")
        self.assertEqual(
            (t["kind"], t["for_plan"], t["choice"]), ("confirm", self.c["current"], "backup")
        )

    def test_feedback_and_new_request_do_not_bind_to_the_wrong_revision(self):
        old = self.say("17:00到18:00去散步")["plan"]["id"]
        t = self.say("刚才的散步已完成，18:10到19:10想听歌")
        self.assertEqual(t["for_plan"], old)
        self.assertIn("新安排", t["reply"])
        self.assertFalse(self.c["feedback"])
        self.bot.confirm(self.c, old, "done", confirmed=True)
        self.assertEqual(self.c["feedback"][0]["plan_id"], old)
        p = self.c["turns"][-1]["plan"]
        self.assertEqual((p["start"], p["first"]["kind"]), ("18:10", "music"))
        self.assertNotEqual(self.c["current"], old)
        t = self.say("听歌已完成，19:30到20:00想看书")
        self.assertEqual(t["for_plan"], p["id"])
        t = self.say("只改约，不记反馈")
        self.assertEqual(t["plan"]["first"]["kind"], "read")
        self.assertEqual(len(self.c["feedback"]), 1)

    def test_route_has_feasibility_without_leaking_diary_or_device_measurements(self):
        seen = []

        def reply(request):
            args = json.loads(request["messages"][-1]["content"])
            if "tools" in request:
                seen.append(args)
                return intent("plan_activity", use=["forecast_energy"])
            return response(
                {
                    "id": args["id"],
                    "text": "先{主选}，用{时长}，{返回}回来。{依据}。也可{备选}，{备返}回来。",
                }
            )

        bot = Assistant(provider=DeepSeek(transport=reply))
        for trip, active in ((6, True), (35, False)):
            ctx = workspace()
            self.bot.send(ctx, f"17:00到18:00自习45分钟，不行就散步12分钟，往返{trip}分钟")
            ctx["settings"]["online"] = True
            t = bot.send(ctx, "组会提前20分钟")
            self.assertEqual(seen[-1]["viable_outdoor"], active)
            self.assertNotIn("组会", str(seen[-1]))
            self.assertEqual(bool(t["weather"]), active)
            self.assertNotIn("alternative_costs", str(seen[-1]))
            self.assertNotIn("q4", str(seen[-1]))
            self.assertNotIn("probability", str(seen[-1]))
        bot.send(ctx, "手环显示昨晚睡了413分钟，今天想散步")
        self.assertEqual(len(seen), 2)

    def test_provider_cannot_invent_refusals_or_lift_them_by_omission(self):
        calls = []

        def fake(body):
            if "tools" in body:
                calls.append(body)
                return intent(
                    "plan_activity",
                    activity="swim",
                    avoid=["run", "music"],
                    use=["forecast_energy"],
                    evidence={"avoid": "别安排跑步和游泳", "activity": "游泳"},
                )
            info = json.loads(body["messages"][-1]["content"])
            return response(
                {
                    "id": info["id"],
                    "text": "可以{主选}，用{时长}，{返回}回来。{依据}。也可{备选}，{备返}回来。",
                }
            )

        self.c["settings"]["online"] = True
        self.bot = Assistant(provider=DeepSeek(transport=fake))
        t = self.say("17:00到19:00，别安排跑步和游泳，我想听歌")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.c["facts"]["avoid"], ["run", "swim"])
        self.assertIn("avoid", t["remote"]["rejected"])
        self.assertEqual(t["plan"]["first"]["kind"], "music")

    def test_reports_and_conditional_impossibility_are_not_refusals(self):
        for s, title, other in (
            (
                "我不想打篮球和羽毛球，也别安排跑步，我想听歌",
                "music",
                {"badminton", "basketball", "run"},
            ),
            ("想听歌，跑步、打篮球、打羽毛球都不要", "music", {"run", "badminton", "basketball"}),
            ("游泳不行就散步", "swim", set()),
            ("我想散步，天气不好就在室内听音乐", "walk", set()),
            ("室友觉得我应该游泳，我想看书", "read", set()),
            ("小王想游泳，我想看书", "read", set()),
            ("刚刚跑步回来，想听歌", "music", set()),
        ):
            with self.subTest(s=s):
                c = workspace()
                t = self.bot.send(c, "下午五点到七点，" + s)
                self.assertEqual(family(t["plan"]["first"]["kind"]), title)
                self.assertEqual(set(c["facts"].get("avoid", ())), other)

    def test_mood_cues_are_first_person_current_and_distinct_from_exertion(self):
        for statement in ("最近心里堵得慌", "我有些沮丧", "我现在心情很糟"):
            with self.subTest(statement):
                c = workspace()
                t = self.bot.send(c, statement + "，17点到18点想听歌")
                self.assertEqual(t["trace"][-1]["params"].get("mood"), "down")
                self.assertNotIn("feeling", c["facts"])
        for statement in ("我室友最近有点沮丧", "昨天很沮丧", "我已经不沮丧了"):
            c = workspace()
            self.bot.send(c, statement + "，17点到18点想听歌")
            self.assertNotEqual(c["facts"].get("mood"), "down")

    def test_short_refusals_and_duration_are_not_names_or_wrong_weather_scopes(self):
        for negation in (
            "别排跑步或游泳",
            "不要排跑步和游泳",
            "跑步和游泳都别排",
            "不想去跑步，也不要去游泳",
        ):
            with self.subTest(negation):
                c = workspace()
                t = self.bot.send(c, "17点到19点，" + negation + "，想听歌")
                self.assertEqual(t["plan"]["first"]["kind"], "music")
                self.assertEqual(set(c["facts"].get("avoid", ())), {"run", "swim"})
        t = self.say("只剩1小时想散步")
        self.assertEqual((t["plan"]["start"], t["plan"]["end"]), ("16:30", "17:30"))
        for text in (
            "下雨就室内看书，不下雨就走走",
            "要是不下雨就散步，雨天就看书",
            "如果有雨就看书，否则去操场走走",
        ):
            for source, goal in (("rain", "read"), ("clear", "walk")):
                c = workspace()
                c["settings"]["source"] = source
                with self.subTest(text=text, source=source):
                    t = self.bot.send(c, "下午5点到6点，" + text)
                    self.assertEqual(family(t["plan"]["first"]["kind"]), goal)
                    self.assertIsNotNone(t["weather"])

    def test_now_deadline_same_window_and_cross_midnight_updates(self):
        t = self.say("现在到17点前，能散步吗？")
        self.assertEqual((t["plan"]["start"], t["plan"]["end"]), ("16:30", "17:00"))
        before = self.c["current"]
        for text in (
            "22点有3小时去看书",
            "现在有九个小时，想跑步",
            "现在有八百分钟的空档",
            "23:70到23:59，想歇会",
        ):
            with self.subTest(text):
                t = self.say(text)
                self.assertEqual(t["kind"], "clarify")
                self.assertFalse(t["trace"])
                self.assertEqual(self.c["current"], before)
        self.say("17点下课，17:40到18点组会，散会后想看书，18:40前回来")
        t = self.say("明天同一时段想散步")
        self.assertEqual((t["plan"]["start"], t["plan"]["end"]), ("17:00", "18:40"))
        self.assertNotEqual(t["plan"]["day"], self.c["day"])
        self.assertNotIn("agenda", t["plan"])

    def test_short_outdoor_optout_and_an_explicit_alternative(self):
        for text in ("别排户外", "不要给我排室外", "不用安排户外活动", "我不想出门"):
            with self.subTest(text):
                t = self.bot.send(workspace(), "17点到18点，" + text + "，想散步，不行就看书")
                self.assertFalse(t["weather"])
                self.assertFalse([r for r in t["plan"]["options"] if r["outside"]])
                self.assertEqual(family(t["plan"]["first"]["kind"]), "read")
        for source, selected in (("rain", "read"), ("clear", "walk")):
            c = workspace()
            c["settings"]["source"] = source
            t = self.bot.send(c, "17点到18点，天晴才散步，不然在室内看书")
            self.assertEqual(family(t["plan"]["first"]["kind"]), selected)
            self.assertIsNotNone(t["weather"])

    def test_unrecognized_device_spelling_stays_in_local_turn(self):
        requests = []

        def recorder(body):
            requests.append(body)
            return intent("plan_activity", use=[])

        bot = Assistant(provider=DeepSeek(transport=recorder))
        for phrase in (
            "昨晚只睡了5.5个小时",
            "我睡了六个半小时",
            "昨晚睡5h",
            "今天走了八千步",
            "可穿戴设备显示静息心跳为每分钟64次",
            "今天的HRV是40毫秒",
        ):
            with self.subTest(phrase):
                c = workspace()
                c["settings"]["online"] = True
                requests.clear()
                t = bot.send(c, phrase + "，17点到18点想休息")
                self.assertEqual(len(requests), 0)
                self.assertNotIn(phrase, t["question"])
                self.assertEqual(t["kind"], "plan")
                self.assertEqual(t["plan"]["first"]["kind"], "rest")

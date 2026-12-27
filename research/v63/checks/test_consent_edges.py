"""All providers are replaced. No user data or remote calls."""

import unittest
from unittest.mock import Mock, patch
from campuspause.agent import Assistant, workspace
from campuspause.guard import redact


class ConsentEdges(unittest.TestCase):
    def setUp(self):
        self.ctx = workspace()
        self.ctx["settings"]["online"] = True
        self.bot = Assistant(provider=Mock())
        self.bot.provider.attempt.return_value = None

    def say(self, s):
        return self.bot.send(self.ctx, s)

    # Use the same time and ids in both runs. A random tool id can contain
    # the room digits by chance, so compare *all* fields to a second run.
    @patch("campuspause.agent.code", new=lambda prefix: prefix + "-29513f09f5")
    @patch("campuspause.agent.perf_counter", new=lambda: 0.0)
    @patch("campuspause.agent.stamp", new=lambda: "2026-12-24T10:00:00+08:00")
    @patch("campuspause.weather.stamp", new=lambda: "2026-12-24T10:00:00+08:00")
    def test_location_removed_and_private_context_does_not_leave_device(self):
        for place in (
            "宿舍号：513",
            "寝室513室",
            "我在宿舍楼 3 栋 513 室",
            "宿舍3号楼513",
            "房间号是B-513",
            "宿舍在北区3栋513室",
            "宿舍楼3栋 A513",
            "宿舍号 ５１３",
            "楼栋3号楼513室",
            "我住在3号楼513",
            "宿舍 3-513",
            "寝室五号楼513",
            "宿舍 A 座 513",
        ):
            with self.subTest(place=place):
                turns = []
                other = place.replace("513", "627").replace("５１３", "６２７")
                self.assertNotEqual(place, other)
                for location in (place, other):
                    self.setUp()
                    text = location + "，16点到17点想散步21分钟。"
                    masked = redact(text)
                    self.assertNotRegex(masked, "513|627|５１３|６２７")
                    t = self.say(text)
                    # Also catch a stale, identical disclosure in both runs.
                    # Only the deliberately colliding test id is exempt.
                    self.assertNotRegex(str(t).replace("-29513f09f5", ""), "513|627|５１３|６２７")
                    self.assertEqual(t["question"], masked)
                    self.assertIn("已隐藏", masked)
                    self.assertFalse(self.bot.provider.mock_calls)
                    self.assertEqual(t["plan"]["first"]["duration"], 21)
                    turns.append(t)
                self.assertEqual(turns[0], turns[1])

    def test_context_marker_on_early_return_prevents_forwarding(self):
        for s in (
            "去程8分钟，回程11分钟，先听我说",
            "过去8分钟，回来11分钟，我只想聊聊",
            "过去八分钟，回来十一分钟，我只想聊聊",
            "跑前热身八分钟，跑后拉伸十一分钟，先听我说",
            "跑前热身8分钟，跑后拉伸11分钟，先听我说",
            "我先要填写表格13分钟，先听我说",
            "去程 8 分钟，17点到18点散步",
            "操场回宿舍需11分钟。只想说说。",
            "组会要到17:30，18:30回来，想散步",
            "我的项目组会还没结束，先听我说",
            "还有一个实验报告得交，陪我聊聊",
        ):
            with self.subTest(s=s):
                self.setUp()
                self.say(s)
                self.assertFalse(self.bot.provider.mock_calls)

    def test_spaced_route_does_not_become_a_room_number(self):
        for place in ("寝室", "宿舍", "宿舍楼"):
            for time in (
                " 13 分钟",
                " 13分钟",
                "13 分钟",
                "13　分钟",
                "13分钟",
                "1 个 小时",
                " 1个半小时",
                "1 小 时",
            ):
                phrase = "操场回" + place + time
                self.assertNotIn("已隐藏", redact(phrase))
        t = self.say("16点到17点散步，教室去操场 7 分钟，操场回宿舍 13 分钟。")
        self.assertEqual(t["plan"]["first"]["travel"], 20)
        self.assertFalse(self.bot.provider.mock_calls)

    def test_dorm_is_not_a_room_number_when_giving_travel_minutes(self):
        for verb in ("需要", "需", "要走", "大约", "大概需要", "需要走", "用时", "走", ""):
            self.setUp()
            t = self.say(f"16点到17点散步21分钟，宿舍去操场{verb}8分钟，操场回宿舍{verb}11分钟。")
            with self.subTest(verb=verb):
                self.assertEqual(t["plan"]["first"]["travel"], 19)
                self.assertFalse(self.bot.provider.mock_calls)

    def test_tool_opt_out_applies_even_when_it_is_a_separate_sentence(self):
        for phrase, key, tool in [
            ("跳过天气", "skip_weather", "get_weather"),
            ("天气查询先跳过", "skip_weather", "get_weather"),
            ("跳过预测", "skip_forecast", "forecast_energy"),
            ("请不要读日记", "skip_forecast", "forecast_energy"),
            ("别读取我的日记", "skip_forecast", "forecast_energy"),
            ("禁止使用模型。假设提前10分钟返回", "skip_forecast", "forecast_energy"),
            ("假设有雨。别查天气", "skip_weather", "get_weather"),
            ("跳过天气预报，试算下雨", "skip_weather", "get_weather"),
            ("不许读我昨天的日记，假设很累", "skip_forecast", "forecast_energy"),
        ]:
            with self.subTest(phrase=phrase):
                self.setUp()
                for txt in (phrase, "今天17点到18点想散步", "改成17点半回来"):
                    t = self.say(txt)
                    self.assertTrue(self.ctx["facts"].get(key))
                    self.assertNotIn(tool, [a["tool"] for a in t["trace"]])

    def test_compound_permissions(self):
        for statement, energy in [
            ("今天跳过日记、评分和天气", False),
            ("跳过评分和天气查询", True),
            ("我拒绝精力评分和天气预报", True),
            ("别查日记、评分和天气", False),
            ("天气和日记也都不要使用", False),
            ("天气和预测都请跳过", False),
            ("请勿联网、查天气和预测", False),
            ("天气预报和精力预测都请别调", False),
        ]:
            with self.subTest(statement=statement):
                self.setUp()
                self.say(statement)
                t = self.say("16点到17点想散步")
                self.assertIsNone(t["weather"])
                self.assertEqual(bool(t["energy"]), energy)

    def test_decline_score_without_revoking_future_prediction(self):
        for s in ("我拒绝精力评分", "精力评分这次跳过", "评分先跳过"):
            self.setUp()
            t = self.say(s)
            self.assertFalse(t["trace"] or self.bot.provider.mock_calls)
            self.assertTrue(self.say("16点到17点散步")["energy"])

    def test_hypothetical_only_is_distinct_from_separate_instruction(self):
        for s in (
            "试算一下下雨，先不要联网",
            "假设小雨，你先不要用预测",
            "假设晚点，先不查天气",
            "试算一下下雨，我先不要查天气",
        ):
            self.say(s)
            self.assertTrue(self.ctx["settings"]["online"])
            self.assertFalse(self.ctx["facts"].get("skip_forecast"))
            self.assertFalse(self.ctx["facts"].get("skip_weather"))

    def test_hypothetical_alone_does_not_revoke_access(self):
        self.say("17点到18点想散步")
        self.assertEqual(self.say("如果不使用预测呢？")["kind"], "preview")
        self.assertFalse(self.ctx["facts"].get("skip_forecast"))
        self.assertTrue(self.say("改成17点半回来")["energy"])

    def test_decline_rating_with_particles_never_writes_or_replans(self):
        self.ctx["settings"]["online"] = False
        active = self.say("16点到17点散步")["plan"]["id"]
        self.ctx["settings"]["online"] = True
        for part in (
            "哦",
            "哈",
            "这条",
            "这个分数",
            "啊！",
            "了吧。",
            "这条哦",
            "这条信息",
            "到本地",
        ):
            with self.subTest(part=part):
                t = self.say("今天精力3分，不要记录" + part)
                self.assertEqual(t["kind"], "listen")
                self.assertNotIn("draft", t)
                self.assertEqual(t["trace"], [])
                self.assertEqual(active, self.ctx["current"])
                self.assertFalse(self.bot.provider.mock_calls)

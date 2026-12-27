"""Regression variants for explicit constraints, references and edit boundaries."""

from copy import deepcopy
from unittest.mock import Mock
import unittest

from campuspause.agent import Assistant, workspace
from campuspause.planning import family


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.bot = Assistant()
        self.ctx = workspace("steady")

    def send(self, text):
        return self.bot.send(self.ctx, text)

    def test_refuse_each_variant_without_offering_it_as_a_backup(self):
        for refusal in (
            "大圈就算了",
            "不想绕大圈",
            "大圈还是不走了",
            "原先的大圈就不去了",
            "大圈我不考虑",
        ):
            with self.subTest(refusal=refusal):
                self.ctx = workspace("steady")
                p = self.send(f"今天17点到18点只想在室外散步，{refusal}，想走小圈。")["plan"]
                self.assertEqual([o["kind"] for o in p["options"]], ["short_walk"])
                p = self.send("改主意了，这回只走大圈，小圈不要了。")["plan"]
                self.assertEqual([o["kind"] for o in p["options"]], ["long_walk"])

    def test_hard_constraint_outweighs_rejected_location_change(self):
        for refusal in ("不想改成室内活动", "别给我换成室内", "室内的就算了", "不要推荐室内"):
            with self.subTest(refusal=refusal):
                self.ctx = workspace()
                self.ctx["settings"]["source"] = "rain"
                t = self.send(f"今天16点到17点只接受室外散步。哪怕下雨，{refusal}。")
                self.assertIsNotNone(t["weather"])
                self.assertFalse(t["plan"]["options"])
                self.assertIsNone(self.ctx["current"])
                self.assertIn("降水", t["reply"])

    def test_indoor_location_alone_does_not_exclude_alternative_indoor_activities(self):
        self.assertFalse(
            self.send("16点到17点想游泳，时间不够也只考虑室内")["plan"].get("exclusive")
        )
        self.assertTrue(self.ctx["current"])

    def test_exclusive_pool_shift_fixed_costs_and_hard_shortage(self):
        for goal in ("只去室内泳池，游泳", "只想室内游泳", "只在室内游泳", "只安排室内游泳"):
            for cost in ("换衣收尾", "换洗及准备共", "换衣和冲洗一共", "更衣和洗澡共"):
                with self.subTest(goal=goal, cost=cost):
                    self.ctx = workspace()
                    p = self.send(f"18:20到19:20，{goal}30分钟，往返10分钟，{cost}10分钟。")["plan"]
                    self.assertEqual([o["kind"] for o in p["options"]], ["swim"])
                    self.assertEqual(p["first"]["return_at"], "19:10")
                    t = self.send("社团开会提前了20分钟，得早些回去")
                    self.assertIn("还差 10 分钟", t["reply"])
                    self.assertFalse(t["plan"]["options"])
                    t = self.send("从刚才算，截止往后推10分钟")
                    self.assertEqual(t["plan"]["first"]["return_at"], "19:10")
                    self.assertEqual(t["plan"]["first"]["spare"], 0)

    def test_fixed_project_time_and_separate_costs(self):
        t = self.send(
            "明天15:40到16:40我只在室内自习，专心做图30分钟，往返10分钟，准备5分钟，预留15分钟交图"
        )
        self.assertEqual(t["plan"]["first"]["duration"], 30)
        self.assertEqual(t["plan"]["first"]["return_at"], "16:25")
        self.assertIsNone(t["plan"]["backup"])
        self.assertFalse(t["weather"])
        self.assertFalse(self.send("回来时间往前挪5分钟")["plan"]["first"])
        self.assertEqual(self.send("截止再往后延一刻钟")["plan"]["end"], "16:50")

    def test_separate_fallback_duration_and_venue(self):
        for clause in (
            "去不了就在室内阅读15分钟",
            "室内阅读15分钟作备选",
            "备选是室内阅读15分钟",
            "换不了就室内阅读15分钟",
        ):
            with self.subTest(clause=clause):
                self.ctx = workspace()
                p = self.send(f"14:20到15:40，想游泳25分钟，{clause}。")["plan"]
                self.assertEqual(p["first"]["duration"], 25)
                self.assertEqual(p["backup"]["kind"], "read")
                self.assertEqual(p["backup"]["total"], 15)
                t = self.send("泳池今天没开。先换成备选，先别保存执行反馈。")
                self.assertEqual(t["plan"]["first"]["kind"], "read")
                self.assertEqual(t["plan"]["first"]["duration"], 15)
                self.assertFalse(self.ctx["feedback"])

    def test_postposed_fallback_does_not_move_the_primary_indoors(self):
        for tag in ("作备选", "作为备选", "当备选", "是备选方案"):
            self.ctx = workspace()
            t = self.send(f"16点到17点想去操场散步，室内自习{tag}。")
            self.assertTrue(t["weather"]["ok"])
            self.assertEqual(family(t["plan"]["first"]["kind"]), "walk")
            self.assertEqual(family(t["plan"]["backup"]["kind"]), "study")
            t = self.send("就选备选吧")
            self.assertEqual(family(t["plan"]["first"]["kind"]), "study")

    def test_no_edit_wins_over_completed_story_and_keeps_reference(self):
        self.send("14点到15点，想自习半小时，备选阅读")
        self.ctx["settings"]["online"] = True
        self.bot.provider = Mock()
        for text in (
            "我试的是备选阅读。先别提交反馈，也不用重新安排。",
            "我这回没去，不需要重排，也别记录。",
            "这次试了备选，先不要调整计划",
        ):
            snap = deepcopy(self.ctx)
            t = self.send(text)
            self.assertIsNone(t["plan"])
            self.assertFalse(t["trace"])
            self.assertNotEqual(t["kind"], "confirm")
            self.assertEqual(
                {k: v for k, v in self.ctx.items() if k != "turns"},
                {k: v for k, v in snap.items() if k != "turns"},
            )
        self.assertFalse(self.bot.provider.mock_calls)

    def test_do_not_write_diary_does_not_swallow_a_plan_update(self):
        self.send("14点到15点，只在室内阅读。")
        self.ctx["settings"]["online"] = True
        self.bot.provider = Mock()
        for refusal in ("别把这句话记进日记", "不要记日记", "不要写进我的日记", "请勿保存到日记里"):
            snap = deepcopy(self.ctx["diary"])
            t = self.send("读不进去，给我换成短版阅读，" + refusal)
            self.assertEqual(t["plan"]["first"]["kind"], "short_read")
            self.assertEqual(self.ctx["diary"], snap)
            self.assertFalse(t.get("draft"))
            self.assertFalse(self.bot.provider.mock_calls)

    def test_switch_to_backup_preserves_its_own_budget_and_only_that_budget(self):
        self.send("14点到16点，游泳45分钟，准备10分钟，备选散步12分钟，往返6分钟。")
        t = self.send("改用备选方案")
        self.assertEqual(t["plan"]["first"]["kind"], "walk_fixed")
        self.assertEqual(t["plan"]["first"]["total"], 18)
        self.assertNotIn("prep", self.ctx["facts"])
        self.assertEqual(t["plan"]["first"]["return_at"], "14:18")

    def test_activity_cost_qualifier_does_not_become_window_length(self):
        self.send("15:00到16:00，去图书馆阅读20分钟")
        for text in ("来回一共12分钟", "往返单程6分钟", "来回各6分钟"):
            t = self.send(text)
            self.assertEqual((t["plan"]["available"], t["plan"]["first"]["travel"]), (60, 12))
            self.assertEqual(t["plan"]["first"]["return_at"], "15:32")
        self.assertEqual(self.send("时间变了，现在只有一共35分钟")["plan"]["available"], 35)

    def test_separate_preparation_costs_are_cumulative_within_one_option(self):
        t = self.send(
            "15点到16点，游泳25分钟，换衣5分钟，冲洗8分钟，来回10分钟。不行就室内自习，准备3分钟。"
        )
        self.assertEqual(t["plan"]["first"]["prep"], 13)
        self.assertEqual(t["plan"]["backup"]["prep"], 3)
        t = self.send("改为泳池往返20分钟，换衣服和冲洗共12分钟")
        self.assertEqual(t["plan"]["first"]["total"], 57)

    def test_library_times_are_explicitly_conditional_without_a_trip(self):
        for goal in ("去图书馆看书", "在图书馆自习", "只在图书馆阅读"):
            with self.subTest(goal=goal):
                self.ctx = workspace("steady")
                t = self.send("17点到18点，" + goal + "20分钟")
                self.assertIn("未计往返", t["reply"])
                t = self.send("最晚17:50回来")
                self.assertIn("未计往返", t["reply"])
                t = self.send("来回16分钟")
                self.assertNotIn("未计往返", t["reply"])
                self.assertEqual(t["plan"]["first"]["total"], 36)
                t = self.send("不去了，改为原地休息")
                self.assertNotIn("未计往返", t["reply"])

    def test_explicit_rejected_backup_has_its_own_explanation(self):
        self.ctx["settings"]["source"] = "rain"
        t = self.send("15:00到16:00，想自习，备选散步。")
        self.assertIn("备选", t["reply"])
        self.assertIn("降水", t["reply"])
        self.assertEqual(family(t["plan"]["first"]["kind"]), "study")
        self.assertNotEqual(family(t["plan"]["backup"]["kind"]), "walk")
        t = self.send("备选改成阅读")
        self.assertNotIn("降水", t["reply"])
        self.assertEqual(family(t["plan"]["backup"]["kind"]), "read")
        self.assertEqual(family(t["plan"]["first"]["kind"]), "study")

    def test_time_edit_protects_hard_and_slot_scoped_constraints(self):
        self.send("15点到16点，想游泳，泳池没开，别用日记")
        t = self.bot.arrange(self.ctx, dict(start="15:00", end="17:00", activity="swim"))
        self.assertFalse(any(o["kind"] == "swim" for o in t["plan"]["options"]))
        self.assertIsNone(t["energy"])
        self.assertEqual(self.send("泳池已经确认开放")["plan"]["first"]["kind"], "swim")

    def test_refused_feedback_cannot_select_an_old_backup(self):
        self.send("14点到15点，散步，备选阅读")
        self.send("取消当前计划")
        t = self.send("就选备选方案")
        self.assertFalse(t["trace"])
        self.assertEqual(t["kind"], "clarify")
        self.assertIsNone(self.ctx["current"])
        self.assertFalse(self.ctx["feedback"])

    def test_deny_writing_diary_in_same_sentence_never_reaches_provider(self):
        self.ctx["settings"]["online"] = True
        self.bot.provider = Mock()
        prior = deepcopy(self.ctx["diary"])
        for text in (
            "我昨天身体精力3分，别写日记。",
            "不要记日记，今天我很累。",
            "不需要保存进我的日记",
        ):
            t = self.send(text)
            self.assertFalse(t.get("draft"))
            self.assertFalse(self.bot.provider.mock_calls)
            self.assertEqual(self.ctx["diary"], prior)
            self.assertNotIn("3分", t["question"])

    def test_two_named_indoor_goals_do_not_trigger_a_third_weather_candidate(self):
        for activity in ("游泳", "打羽毛球", "健身"):
            self.ctx = workspace()
            t = self.send(f"15点到17点想{activity}，不行就去室内自习")
            self.assertFalse(t["weather"])
            self.assertFalse(any(o["outside"] for o in t["plan"]["options"]))
        self.assertTrue(self.send("备选还是换成散步")["weather"])

    def test_elapsed_hint_requests_an_updated_departure(self):
        self.send("15:00到16:00，室内阅读")
        t = self.send("已经读了一会儿了，换成短版阅读")
        self.assertEqual(t["plan"]["first"]["kind"], "short_read")
        self.assertIn("原时段", t["reply"])
        self.assertIn("开始时间", t["reply"])
        t = self.send("现在15:30开始，再改为短版阅读")
        self.assertNotIn("原时段", t["reply"])

    def test_forbidden_replacement_and_explicit_correction(self):
        for phrase in ("别改成自习", "不要换成自习", "不想改为自习", "自习就算了"):
            with self.subTest(phrase=phrase):
                self.ctx = workspace()
                t = self.send("14点到16点，我只想游泳，" + phrase)
                self.assertEqual(t["plan"]["first"]["kind"], "swim")
                self.assertNotIn("study", [family(o["kind"]) for o in t["plan"]["options"]])
                t = self.send("说反了，不是游泳，是自习")
                self.assertEqual(family(t["plan"]["first"]["kind"]), "study")
                self.assertFalse(any(o["kind"] == "swim" for o in t["plan"]["options"]))
                t = self.send("别改成阅读")
                self.assertEqual(family(t["plan"]["first"]["kind"]), "study")

    def test_edit_just_one_cost_on_a_named_backup(self):
        self.send("14点到16点，游泳45分钟，准备10分钟，备选散步12分钟，往返6分钟")
        for text, duration, travel, prep in (
            ("备选的往返改成8分钟", 12, 8, 0),
            ("备选散步往返改成10分钟", 12, 10, 0),
            ("备选散步改成15分钟", 15, 10, 0),
            ("备选准备改为3分钟", 15, 10, 3),
            ("备选改成室内阅读25分钟", 25, 0, 0),
            ("备选活动的时长改为30分钟", 30, 0, 0),
        ):
            with self.subTest(text=text):
                t = self.send(text)
                first = t["plan"]["first"]
                backup = t["plan"]["backup"]
                self.assertEqual((first["duration"], first["travel"], first["prep"]), (45, 20, 10))
                self.assertEqual(
                    (backup["duration"], backup["travel"], backup["prep"]), (duration, travel, prep)
                )
        self.ctx = workspace()
        self.assertEqual(self.send("备选的路程改为15分钟")["kind"], "clarify")
        self.assertNotIn("travel", self.ctx["facts"])

    def test_stop_displaying_a_backup_and_restore_on_request(self):
        for text in (
            "只在室内自习，不要备选",
            "只给一个建议，我想自习",
            "自习不要备选",
            "自习，别给我推荐备选",
        ):
            with self.subTest(text=text):
                self.ctx = workspace("low")
                p = self.send("14点到16点，" + text)["plan"]
                self.assertEqual(family(p["first"]["kind"]), "study")
                self.assertFalse(p["backup"])
                self.assertFalse(self.send("提前10分钟结束")["plan"]["backup"])
                p = self.send("这次可以给我备选，备选是阅读")["plan"]
                self.assertEqual(family(p["backup"]["kind"]), "read")

    def test_choose_one_by_weather_then_replace_the_chosen_activity(self):
        for phrase in ("帮我选一个", "帮我看天气选一个", "替我挑一个就好", "二选一"):
            for src, wanted in (("rain", "read"), ("clear", "run")):
                with self.subTest(phrase=phrase, src=src):
                    self.ctx = workspace()
                    self.ctx["settings"]["source"] = src
                    t = self.send(
                        "16点到17点有空，下雨就看书25分钟，没雨就慢跑20分钟，" + phrase + "。"
                    )
                    self.assertEqual(t["plan"]["first"]["kind"], wanted)
                    self.assertIsNone(t["plan"]["backup"])
                    p = self.send("改为室内休息15分钟，别再排阅读了")["plan"]
                    self.assertEqual(p["first"]["kind"], "rest")
                    self.assertFalse(p["backup"])
                    self.assertTrue(self.send("再给我一个备选，备选听音乐")["plan"]["backup"])

    def test_choose_in_a_second_turn_and_reopen_alternatives(self):
        for weather, kind, minutes in (("rain", "read", 25), ("clear", "run", 20)):
            for joint in (False, True):
                for invite in (
                    "备选是听音乐10分钟。",
                    "再给我一个备选。",
                    "也可以给一个备选方案。",
                ):
                    with self.subTest(weather=weather, joint=joint, invite=invite):
                        self.ctx = workspace()
                        self.ctx["settings"]["source"] = weather
                        request = "下午3点到4点，没雨就慢跑20分钟，下雨就阅读25分钟。"
                        decision = "帮我看天气选一个。"
                        if not joint:
                            self.send(request)
                        p = self.send((request if joint else "") + decision)["plan"]
                        self.assertTrue(p and p["first"])
                        self.assertEqual(
                            (p["first"]["kind"], p["first"]["duration"]), (kind, minutes)
                        )
                        self.assertFalse(p["backup"])
                        p = self.send(invite)["plan"]
                        self.assertTrue(p and p["backup"])
                        self.assertEqual(
                            (p["first"]["kind"], p["first"]["duration"]), (kind, minutes)
                        )
                        if "音乐" in invite:
                            self.assertEqual(
                                (p["backup"]["kind"], p["backup"]["duration"]), ("music", 10)
                            )
                        last = self.send("不再给我备选")["plan"]
                        self.assertFalse(last["backup"])
                        self.assertEqual(last["first"]["kind"], kind)

    def test_choose_one_conversational_edits(self):
        for weather, kind in (("rain", "read"), ("clear", "run")):
            for choose, extra, cancel, resume in (
                ("帮我看天气选一个吧。", "听音乐10分钟作为备选。", "把备选去掉。", "恢复备选。"),
                (
                    "那就选一个吧。",
                    "另外安排听音乐10分钟作为备选。",
                    "备选删掉。",
                    "帮我加一个备选。",
                ),
            ):
                with self.subTest(weather=weather, choose=choose):
                    self.ctx = workspace()
                    self.ctx["settings"]["source"] = weather
                    self.send("下午3点到4点，没雨就慢跑20分钟，下雨就阅读25分钟。")
                    for phrase, backup in (
                        (choose, False),
                        (extra, True),
                        (cancel, False),
                        (resume, True),
                    ):
                        p = self.send(phrase)["plan"]
                        self.assertTrue(p and p["first"], phrase)
                        self.assertEqual(p["first"]["kind"], kind, phrase)
                        self.assertEqual(bool(p["backup"]), backup, phrase)
                        if phrase == extra:
                            self.assertEqual(p["backup"]["kind"], "music")
                            self.assertEqual(p["backup"]["duration"], 10)

    def test_backup_request_is_not_a_new_primary(self):
        for choose in ("直接帮我选一个活动", "看天气帮我选一项", "只要一个", "只保留主选"):
            with self.subTest(choose=choose):
                self.ctx = workspace()
                self.ctx["settings"]["source"] = "rain"
                self.send("下午3点到4点，没雨就慢跑20分钟，下雨就阅读25分钟。")
                p = self.send(choose)["plan"]
                self.assertTrue(p and p["first"])
                self.assertEqual(p["first"]["kind"], "read")
                self.assertFalse(p["backup"])
                for extra in (
                    "那再加个听音乐10分钟的备选吧。",
                    "帮我添加一个听音乐15分钟的备选方案。",
                ):
                    p = self.send(extra)["plan"]
                    self.assertEqual(p["first"]["kind"], "read")
                    self.assertEqual(p["backup"]["kind"], "music")
                    self.assertEqual(p["backup"]["duration"], 15 if "15" in extra else 10)
                for add in ("能再给我个备选吗", "我想再要一个备选"):
                    self.assertFalse(self.send("只保留主选")["plan"]["backup"])
                    self.assertTrue(self.send(add)["plan"]["backup"])

    def test_deny_a_named_backup(self):
        for refusal in ("别把听音乐作为备选", "不要将听音乐作为备选", "不要听音乐作为备选"):
            with self.subTest(refusal=refusal):
                self.ctx = workspace()
                self.send("下午3点到4点，室内自习30分钟，备选听音乐10分钟。")
                plan = self.send(refusal)["plan"]
                self.assertEqual(plan["first"]["kind"], "study")
                self.assertNotIn("music", [o["kind"] for o in plan["options"]])

    def test_track_trip_stays_with_the_named_location(self):
        self.ctx["settings"]["source"] = "clear"
        t = self.send(
            "17:30到18:15有空。下雨就看书25分钟，没雨就去慢跑20分钟。进出操场不用花时间。帮我看天气选一个。"
        )
        self.assertEqual(t["plan"]["first"]["kind"], "run")
        self.assertEqual(t["plan"]["first"]["total"], 30)
        self.assertNotIn("travel", self.ctx["facts"]["alternative_costs"])
        self.ctx = workspace()
        self.ctx["settings"]["source"] = "rain"
        p = self.send("15点到16点没雨就慢跑20分钟，下雨就看书25分钟。帮我选一个。")["plan"]
        self.assertEqual(p["first"]["kind"], "read")
        self.ctx["settings"]["source"] = "clear"
        self.assertEqual(self.send("重新查天气，重排一下")["plan"]["first"]["kind"], "run")

    def test_weather_refusal_in_a_budget_edit_does_not_erase_other_edits(self):
        self.send("14点到16点，想游泳")
        t = self.send("只有30分钟，泳池没开，别查天气")
        self.assertFalse(t["weather"])
        self.assertEqual(t["kind"], "plan")
        self.assertEqual(t["plan"]["end"], "14:30")
        self.assertEqual(self.ctx["facts"]["pool"], "closed")
        self.assertNotEqual(t["plan"]["first"]["kind"], "swim")
        self.assertFalse(self.send("那改为散步")["weather"])
        self.assertEqual(self.send("明天15点到16点的天气怎么样")["kind"], "weather")

    def test_endpoint_only_edits_keep_the_opposite_bound(self):
        self.send("14点到16点想自习")
        for edit, start, end in (
            ("结束时间改为15:40", "14:00", "15:40"),
            ("开始改到14:15", "14:15", "15:40"),
            ("15:30就要回去", "14:15", "15:30"),
            ("下课推迟了十分钟", "14:25", "15:30"),
        ):
            with self.subTest(edit=edit):
                t = self.send(edit)
                self.assertEqual((t["plan"]["start"], t["plan"]["end"]), (start, end))

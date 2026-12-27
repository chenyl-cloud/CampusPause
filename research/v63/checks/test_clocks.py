"""Natural-language calendar boundaries, distinct from availability and travel."""

from unittest import TestCase
from campuspause.agent import Assistant, workspace


class CalendarDialogue(TestCase):
    def setUp(self):
        self.ctx = workspace("low")
        self.ctx["settings"].update(source="clear", mode="full")
        self.agent = Assistant()

    def ask(self, text):
        return self.agent.send(self.ctx, text, now="10:00")

    def test_pending_event_keeps_activity_and_window(self):
        for response in ("活动中有个线上例会，必须参加。", "还得参加一次班会。"):
            self.setUp()
            t = self.ask("14点到15点有空，想连续自习25分钟。" + response)
            self.assertEqual((t["kind"], t["trace"]), ("clarify", []))
            self.assertIn("开始", t["reply"])
            t = self.ask("14:20到14:40")
            p = t["plan"]
            self.assertEqual((p["start"], p["end"], p["available"]), ("14:00", "15:00", 20))
            self.assertIsNone(p["first"])
            self.assertIn("还差 5", t["reply"])
            t = self.ask("会改成14:28到14:45了")
            self.assertEqual(t["plan"]["first"]["return_at"], "14:25")
            self.assertEqual(len(t["plan"]["agenda"]["blocks"]), 1)

    def test_submit_then_move(self):
        t = self.ask(
            "14:10至15:50，14:50到15:10得在座位上开个线上会。还得用25分钟把申请表填完，会前就要交。想连续阅读30分钟。"
        )
        a = t["plan"]["agenda"]
        self.assertEqual((a["task"]["name"], a["task"]["end"]), ("填写表格", "14:35"))
        self.assertEqual(t["plan"]["first"]["return_at"], "15:40")
        t = self.ask("表格已经提前提交了，想改成会前阅读。")
        self.assertIsNone(t["plan"]["agenda"]["task"])
        self.assertEqual(t["plan"]["first"]["return_at"], "14:40")
        t = self.ask("会又提前到14:30开，14:55散，阅读放不下就排到会后。")
        self.assertEqual(t["plan"]["first"]["return_at"], "15:25")
        self.assertEqual(t["plan"]["agenda"]["blocks"][0]["start"], "14:30")

    def test_event_and_task_costs_never_become_activity(self):
        p = self.ask(
            "14点到15点20分。得先把今天的实验记录补完，必须连续写35分钟，写完才能休息。我想休息20分钟。"
        )["plan"]
        self.assertEqual(p["agenda"]["task"]["name"], "补实验记录")
        self.assertEqual(p["first"]["return_at"], "14:55")
        p = self.ask("实验记录已经补完了。")["plan"]
        self.assertNotIn("agenda", p)
        self.assertEqual(p["first"]["return_at"], "14:20")

    def test_task_revised_in_place(self):
        p = self.ask("14点到15点20分，阅读30分钟，先做完一份必须交的作业，估计要40分钟。")["plan"]
        self.assertEqual(p["agenda"]["task"]["duration"], 40)
        self.assertEqual(p["first"]["return_at"], "15:10")
        p = self.ask("作业得做45分钟。")["plan"]
        self.assertEqual(p["first"]["return_at"], "15:15")
        self.assertEqual(p["first"]["kind"], "read")
        self.assertEqual(p["agenda"]["task"]["duration"], 45)

    def test_unambiguous_calendar_endpoint(self):
        self.ask("17点到18点，我想连续自习65分钟。")
        p = self.ask("我能把离开时间推到18:25，自习时长不变。")["plan"]
        self.assertEqual(
            (p["start"], p["end"], p["first"]["return_at"]), ("17:00", "18:25", "18:05")
        )
        p = self.ask("18:15就得还钥匙，得提前6分钟收拾。")["plan"]
        self.assertEqual((p["start"], p["end"], p["available"]), ("17:00", "18:15", 69))
        p = self.ask("还钥匙时间改成18:06，收拾要留6分钟。")["plan"]
        self.assertEqual(p["available"], 60)
        self.assertIsNone(p["first"])

    def test_pending_position_and_period(self):
        for reply in ("15:00到15:30", "15点开始，15点半结束", "下午3点到3点半"):
            self.setUp()
            self.ask("14点到16点，中间有个组会，想会后连续看书30分钟，留10分钟。")
            p = self.ask(reply)["plan"]
            self.assertEqual(p["available"], 20)
            self.assertIsNone(p["first"])
            self.assertTrue(p["agenda"]["after"])
        self.setUp()
        self.ask("晚上七点到十点有空，想连续阅读60分钟。还有个例会。")
        p = self.ask("八点到九点。")["plan"]
        self.assertEqual(p["agenda"]["blocks"][0]["start"], "20:00")
        self.assertEqual(p["available"], 60)
        p = self.ask("会取消了")["plan"]
        self.assertNotIn("agenda", p)

    def test_known_meeting_is_not_pending(self):
        for clause in ("15:00到15:30要开会", "15点到15点半有个会议", "15点到15点半要开组会"):
            self.setUp()
            self.ask("14:00到16:00有空，想连续阅读25分钟，留10分钟")
            t = self.ask(clause)
            self.assertEqual(t["kind"], "plan")
            self.assertEqual(t["plan"]["available"], 60)
            self.assertEqual(t["plan"]["start"], "14:00")
            self.assertFalse(self.ctx["facts"].get("pending_event"))

    def test_partial_and_completed_adjustments(self):
        for response, expected in (
            ("报告已完成一半，还要15分钟", 15),
            ("报告还需要15分钟", 15),
            ("报告写完了", None),
            ("我刚把报告写完了", None),
            ("报告还没写完", 25),
        ):
            self.setUp()
            self.ask(
                "14点到16点有空，先写报告25分钟，14:40到15:00组会，会后想连续看书35分钟，留10分钟。"
            )
            p = self.ask(response + "，改会前阅读。")["plan"]
            self.assertEqual((p["agenda"]["task"] or {}).get("duration"), expected, response)
            self.assertEqual(bool(p["first"]), expected is None)
        for answer in ("大约20分钟", "报告要20分钟", "20分钟左右"):
            self.setUp()
            self.ask("14到16点，先写报告，14:40到15:00组会，会后想看书35分钟。")
            t = self.ask(answer)
            self.assertEqual(t["plan"]["agenda"]["task"]["duration"], 20)

    def test_undo_even_if_previous_was_infeasible(self):
        self.ask("14点到15点，想连续阅读65分钟。")
        self.assertIsNotNone(self.ask("截止改成15:15")["plan"]["first"])
        t = self.ask("取消改约")
        self.assertEqual(t["plan"]["end"], "15:00")
        self.assertIsNone(t["plan"]["first"])

    def test_meeting_facts_do_not_replace_the_day(self):
        for name in ("还得开个会", "有个线上会", "中间有个会议"):
            self.setUp()
            t = self.ask("14点到16点，想连续阅读25分钟，" + name)
            self.assertEqual(t["kind"], "clarify", name)
            p = self.ask("14点35到15点10，想会后看。")["plan"]
            self.assertEqual((p["start"], p["available"]), ("14:00", 50))
        for name in ("要参加组会", "得开个会", "有个会"):
            self.setUp()
            self.ask("14点到16点想看书")
            p = self.ask("15:00到15:30" + name)["plan"]
            self.assertEqual((p["start"], p["available"]), ("14:00", 60))
        self.setUp()
        self.ask("14点到16点，想连续阅读25分钟，中间有个组会。")
        self.assertEqual(self.ask("15点开始")["kind"], "clarify")
        p = self.ask("15点半结束")["plan"]
        self.assertEqual((p["start"], p["available"]), ("14:00", 60))

    def test_shift_not_deadline_and_conditional_position(self):
        for op in ("组会顺延10分钟", "会推后10分钟", "组会改成从14:50到15:10"):
            self.setUp()
            self.ask("14到16点有空，14:40到15:00组会，想会后连续看书35分钟，留10分钟。")
            p = self.ask(op)["plan"]
            self.assertEqual((p["end"], p["available"]), ("16:00", 40), op)
        for n, end in ((5, "14:25"), (6, "15:09")):
            self.setUp()
            self.ask("14点到16点有空，14:30到14:50组会，会前想连续看书25分钟，留10分钟。")
            p = self.ask(f"会提前{n}分钟，阅读放不下就排到会后。")["plan"]
            self.assertEqual(p["first"]["return_at"], end)
        self.setUp()
        self.ask("14点到16点有空，14:40到15:00组会，想会后连续看书35分钟，留10分钟。")
        p = self.ask("组会改到14:50，15:20结束。")["plan"]
        self.assertEqual(p["available"], 30)
        self.assertIsNone(p["first"])

    def test_pending_meeting_clear_and_day_change(self):
        self.ask("今天14点到16点有空，先写报告15分钟，14:40到15:00组会，阅读35分钟。")
        self.assertEqual(self.ask("还有一个例会。")["kind"], "clarify")
        self.assertIsNotNone(self.ask("例会取消了")["plan"])
        self.assertEqual(self.ask("还有一个组会。")["kind"], "clarify")
        p = self.ask("15:40到15:55")["plan"]
        self.assertEqual(len(p["agenda"]["blocks"]), 2)
        p = self.ask("明天14点到16点，想会后连续阅读35分钟，15点到15点半班会")["plan"]
        self.assertIsNone(p["agenda"]["task"])
        self.assertEqual(len(p["agenda"]["blocks"]), 1)

    def test_distinguish_pending_known_and_negated(self):
        self.ask("14点到16点有空，14:30到14:50组会，想连续看书25分钟。")
        self.ask("还有一个例会")
        self.assertEqual(self.ask("不要取消例会")["kind"], "clarify")
        self.assertEqual(self.ask("组会取消了")["kind"], "clarify")
        p = self.ask("15:05到15:25")["plan"]
        self.assertEqual([b["name"] for b in p["agenda"]["blocks"]], ["例会"])
        self.setUp()
        self.ask("14点到16点有空，想连续阅读25分钟，留10分钟。有一个线上组会。")
        self.ask("15点开始")
        t = self.ask("15点半结束，改会后阅读")
        self.assertEqual(t["plan"]["available"], 20)

    def test_future_completion_is_not_past(self):
        for phrase, end in (
            ("我必须把报告写完", False),
            ("等报告写完", False),
            ("我已经写完报告了", True),
        ):
            self.setUp()
            self.ask(
                "14点到16点有空，先写报告25分钟，14:40到15:00组会，会后想连续看书35分钟，留10分钟。"
            )
            t = self.ask(phrase + "，改会前阅读。")
            self.assertEqual(bool(t["plan"]["first"]), end, phrase)

    def test_late_meeting_scope(self):
        self.ask("晚上七点到十点有空，想会后连续阅读60分钟。还有个例会。")
        self.ask("八点到九点")
        self.assertEqual(self.ask("会改到八点半")["plan"]["available"], 30)
        self.assertEqual(self.ask("会提前到七点半开，八点半散会")["plan"]["available"], 90)
        self.assertEqual(self.ask("会延长到九点半")["plan"]["available"], 30)
        self.setUp()
        p = self.ask("14点到16点，组会15点开始，开半小时，之后想阅读。")["plan"]
        self.assertEqual(p["agenda"]["blocks"][0]["end"], "15:30")
        self.assertEqual(self.ask("最晚16:10离开，留15分钟收拾")["plan"]["end"], "16:10")

    def test_ambiguous_update_cannot_drop_a_meeting(self):
        self.ask("15:00到17:00有空，15:30到16:00组会，16:15到16:25班会。想阅读。")
        t = self.ask("会改成15:20到15:50。")
        self.assertEqual(t["kind"], "clarify")
        self.assertEqual(len(self.ctx["facts"]["agenda"]["blocks"]), 2)

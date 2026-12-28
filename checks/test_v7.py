"""Comprehensive offline tests for CampusPause V7 core contracts."""

import json
from datetime import datetime, timedelta
from pathlib import Path

from campuspause import actions, drafts, facts, guard, protocol, runtime
from campuspause.clock import ZONE
from campuspause.service import Service
from checks.support64 import Dialogue, call


class V7CoreFlow(Dialogue):
    def test_section1_backfill_f6_reproduction_and_replan(self):
        """V7 Section 1 table: backfill yesterday today -> 41.79% (10m); Q5=3 -> 38.22% (20m after replan)."""
        # 1. Fill 4 basic items today (backfilling yesterday 2026-12-23)
        self.op("consent", enabled=True)
        self.op(
            "diary_save",
            day="yesterday",
            values=dict(q4=2, q2=3, q6_7=2, q6_6=3),
        )
        self.assertTrue(self.view["diary_yesterday"]["basic_complete"])
        self.assertFalse(self.view["diary_yesterday"]["complete"])
        self.assertIsNone(self.view["forecast"])

        # 2. Same-batch [update_diary, plan_activity]: fills Q3=2, Q5=2 (dialogue) -> F6 41.79% -> 10m read
        self.http.queue.extend(
            [
                [
                    call(
                        "update_diary",
                        uid="u1",
                        day="yesterday",
                        q3=2,
                        q5=2,
                        inferred_fields=["q3", "q5"],
                    ),
                    call(
                        "plan_activity",
                        uid="p1",
                        action="create",
                        day="today",
                        start="17:00",
                        end="18:00",
                        activity="read",
                        buffer=10,
                        no_backup=True,
                    ),
                ],
                "已补齐昨天专注和情绪并按六题精力预测安排 10 分钟短时阅读，17:10 返回。",
            ]
        )
        self.op("chat", text="昨天赶报告老走神、心情低落。今天下午五点到六点想读会儿书，留10分钟，不要备选。")
        self.assertTrue(self.view["diary_yesterday"]["complete"])
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 41.79, delta=0.05)
        self.assertTrue(self.view["forecast"]["retrospective"])
        self.assertEqual(self.view["forecast"]["dialogue_fields"], ["q3", "q5"])
        self.assertEqual(self.view["current"]["plan"]["first"]["duration"], 10)
        self.assertTrue(self.view["current"]["changed_by_forecast"])
        self.assertIsNotNone(self.view["turns"][-1].get("diary_change"))

        # 3. Change Q5 to 3 -> F6 immediately refreshes to 38.22%, existing plan stays 10m!
        self.http.queue.extend(
            [
                call("update_diary", uid="u2", day="yesterday", q5=3),
                "已把昨天情绪改为 3 分，低精力概率更新为 38.2%，当前安排先保留。",
            ]
        )
        self.op("chat", text="其实昨天情绪有 3 分")
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 38.22, delta=0.05)
        self.assertEqual(self.view["current"]["plan"]["first"]["duration"], 10)
        self.assertTrue(self.view["plan_forecast_stale"])

        # 4. Ask to replan -> edit WITHOUT base_id -> reads fresh 38.22% (NOT old 41.79%) -> 20m!
        self.http.queue.extend(
            [
                call("plan_activity", uid="p2", action="edit"),
                "已按最新状态重排为 20 分钟阅读，17:20 返回。",
            ]
        )
        self.op("chat", text="按这个重新帮我排")
        self.assertEqual(self.view["current"]["plan"]["first"]["duration"], 20)
        self.assertAlmostEqual(
            self.view["current"]["energy"]["probability"] * 100, 38.22, delta=0.05
        )
        self.assertFalse(self.view["plan_forecast_stale"])

    def test_chat_first_then_fill_basic_four_merges_cleanly(self):
        """Chatting Q3/Q5 BEFORE filling Q4/basic 4 retains chat scores and triggers F6 once 4 basic arrive."""
        self.op("consent", enabled=True)
        self.http.queue.extend(
            [
                call(
                    "update_diary",
                    day="yesterday",
                    q3=2,
                    q5=2,
                    inferred_fields=["q3", "q5"],
                ),
                "先把昨天的专注和情绪记下来了，补齐基础四项就能预测今天状态。",
            ]
        )
        self.op("chat", text="昨天赶稿一直分心，情绪也不高。")
        self.assertEqual(self.view["diary_yesterday"]["answers"], {"q3": 2, "q5": 2})
        self.assertEqual(self.view["diary_yesterday"]["origins"], {"q3": "dialogue", "q5": "dialogue"})
        self.assertIsNone(self.view["forecast"])

        # Now user fills the 4 basic items via quick form
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q6_7=2, q6_6=3))
        self.assertEqual(self.view["diary_yesterday"]["filled_count"], 6)
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 41.79, delta=0.05)

    def test_user_explicit_score_protected_from_dialogue_overwrite_and_undo_works(self):
        self.op("remember", enabled=True)
        self.op("consent", enabled=True)
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q6_7=2, q6_6=3, q5=4))
        self.http.queue.extend(
            [
                call(
                    "update_diary",
                    day="yesterday",
                    q3=2,
                    q5=1,
                    inferred_fields=["q3", "q5"],
                ),
                "记下专注 2 分，情绪保持你之前给的 4 分。",
            ]
        )
        self.op("chat", text="昨天确实老走神，心情有点烦")
        self.assertEqual(self.view["diary_yesterday"]["answers"]["q5"], 4)
        self.assertEqual(self.view["diary_yesterday"]["answers"]["q3"], 2)
        self.assertEqual(self.view["diary_yesterday"]["origins"]["q5"], "manual")
        self.assertEqual(self.view["diary_yesterday"]["origins"]["q3"], "dialogue")

        # Verify SQLite persistence after chat diary update when remember=True
        reloaded = Service(self.tmp.name, clock=lambda: datetime(2026, 12, 24, 9, 0, tzinfo=ZONE)).read(
            self.owner, "personal"
        )
        self.assertEqual(reloaded["diary_yesterday"]["answers"]["q3"], 2)

        # Undo last diary update restores q3 to empty and clears forecast
        change_id = self.view["last_diary_change"]["id"]
        self.op("diary_undo", id=change_id, day="2026-12-23")
        self.assertNotIn("q3", self.view["diary_yesterday"]["answers"])
        self.assertIsNone(self.view["forecast"])

    def test_today_partial_dialogue_does_not_block_today_forecast(self):
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 41.79, delta=0.05)
        self.op("consent", enabled=True)
        self.http.queue.extend(
            [
                call("update_diary", day="today", q3=4, q5=4, inferred_fields=["q3", "q5"]),
                "今天状态不错，先帮你记上。",
            ]
        )
        self.op("chat", text="今天上午挺专注，心情也不错。")
        self.assertEqual(self.view["diary_today"]["answers"], {"q3": 4, "q5": 4})
        self.assertIsNotNone(self.view["forecast"])
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 41.79, delta=0.05)

    def test_same_turn_multiple_diary_and_preview_calls_allowed(self):
        # Multiple update_diary calls in one turn (yesterday + today)
        t1 = self.send(
            "昨天睡得差2分，今天精力挺好4分。",
            [
                call("update_diary", uid="d1", day="yesterday", q2=2),
                call("update_diary", uid="d2", day="today", q4=4),
            ],
            "昨天和今天的记录都更新好了。",
        )
        self.assertEqual([r["status"] for r in t1["trace"]], ["ok", "ok"])
        self.assertEqual(drafts.row_for(self.ctx, "2026-12-23")["q2"], 2)
        self.assertEqual(drafts.row_for(self.ctx, "2026-12-24")["q4"], 4)

        # Multiple preview_change calls in one turn without base_id
        self.send(
            "今天12:00到13:30教室自习，12:20到12:40有讲座，备选读书。",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="12:00",
                end="13:30",
                activity="study",
                alternative="read",
                agenda=dict(blocks=[dict(name="讲座", start="12:20", end="12:40")], after=True),
            ),
            "安排好了。",
        )
        t2 = self.send(
            "帮我分别试算讲座拖堂10分钟和提前20分钟走会怎样。",
            [
                call("preview_change", params=dict(change="meeting", name="讲座", minutes=10), uid="v1"),
                call("preview_change", params=dict(change="deadline", minutes=20), uid="v2"),
            ],
            "两种假设都帮你试算好了。",
        )
        self.assertEqual([r["status"] for r in t2["trace"]], ["ok", "ok"])

    def test_top_level_route_venue_normalization_and_optional_base_id_undo(self):
        # Top-level pool / legs accepted without rigid nested path error
        t1 = self.send(
            "下午两点到四点游泳，泳池开了，去程10分回程15分，准备20分收尾10分，留10分钟。",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="14:00",
                end="16:00",
                activity="swim",
                pool="open",
                legs=dict(outbound=10, inbound=15, before=20, after=10),
                buffer=10,
                no_backup=True,
                latest="leave",
            ),
            "游泳安排好了。",
        )
        self.assertEqual(t1["trace"][0]["status"], "ok")
        self.assertEqual(self.ctx["current"]["plan"]["first"]["latest_leave"], "15:35")
        # Edit without base_id, then feedback without base_id, then undo without base_id
        t2 = self.send(
            "改成去散步吧",
            call("plan_activity", action="edit", activity="walk", clear=["route.legs", "venue.pool"]),
            "改成校园散步了。",
        )
        self.assertEqual(t2["trace"][0]["status"], "ok")
        t3 = self.send(
            "走完感觉好多了",
            call("propose_feedback", choice="first", reason="done", feeling="good"),
            "你可以点卡片确认记录反馈。",
        )
        self.assertEqual(t3["trace"][0]["status"], "ok")
        self.assertIsNotNone(self.ctx["feedback_card"])
        t4 = self.send("撤回刚才改的", call("plan_activity", action="undo"), "已恢复游泳计划。")
        self.assertEqual(t4["trace"][0]["status"], "ok")
        self.assertEqual(self.ctx["current"]["plan"]["first"]["kind"], "swim")

    def test_plan_turn_atomic_self_repair_and_single_undo(self):
        self.send(
            "17:00到18:00读几页书",
            call("plan_activity", action="create", day="today", start="17:00", end="18:00", activity="read"),
            "已安排阅读。",
        )
        # In one turn model mistakenly edits to study, sees result, repairs to review -> single undo returns to read!
        self.send(
            "帮我改成整理笔记",
            call("plan_activity", uid="e1", action="edit", activity="study"),
            call("plan_activity", uid="e2", action="edit", activity="review"),
            "已改成整理笔记。",
        )
        self.assertEqual(self.ctx["current"]["plan"]["first"]["kind"], "review")
        actions.undo(self.ctx)
        self.assertEqual(self.ctx["current"]["plan"]["first"]["kind"], "read")

    def test_private_turn_shows_suggestion_without_persisting_history_or_diary(self):
        self.op("consent", enabled=True)
        self.http.queue.append("好的，先记住你喜欢安静。")
        self.op("chat", text="平时我比较喜欢安静的地方。")
        self.assertEqual(self.view["history_count"], 1)

        # Task 16 style private turn: reply & suggested indoor plan shown, no diary/history added, prior history preserved!
        self.http.queue.extend(
            [
                [
                    call("update_diary", uid="d_skip", day="today", q3=2, inferred_fields=["q3"]),
                    call(
                        "plan_activity",
                        uid="p_priv",
                        action="create",
                        day="today",
                        start="15:00",
                        end="16:00",
                        activity="stretch",
                        place="inside",
                        weather_use="omit_turn",
                    ),
                ],
                "好的，这段不记入回顾也不查天气，推荐在室内舒展 10 分钟。",
            ]
        )
        res = self.op("chat", text="这段别记，也别查天气，帮我想个室内活动。")
        self.assertTrue(res["turns"][-1]["private"])
        self.assertIn("室内舒展", res["turns"][-1]["reply"])
        self.assertIsNotNone(res["current"])
        self.assertEqual(res["history_count"], 1)
        self.assertEqual(res["diary"], [])
        # Reloading state confirms private turn & ephemeral plan were never retained
        fresh = self.service.read(self.owner, "personal")
        self.assertEqual(fresh["history_count"], 1)
        self.assertIsNone(fresh["current"])
        self.assertEqual(len(fresh["turns"]), 1)

    def test_summary_for_reply_and_no_chinese_prose_policing(self):
        self.send(
            "17:00到18:00读几页书，末尾留10分钟",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="17:00",
                end="18:00",
                activity="read",
                buffer=10,
            ),
            "安排好了，17:10 或 17:20 都能从容回来，不赶时间。",
        )
        # facts.check must NOT reject ordinary conversational prose
        self.assertIsNone(facts.check(self.ctx, "已经安排好啦，大约五点二十前就能回来。", self.ctx["turns"][-1]))
        self.assertIsNotNone(facts.check(self.ctx, "这是我的密钥 sk-1234567890abcdef", self.ctx["turns"][-1]))
        self.assertIsNotNone(facts.check(self.ctx, "<｜DSML｜function_calls>", self.ctx["turns"][-1]))
        # Tool result carries clear summary_for_reply distinguishing end vs finish_by
        view = self.service.read(self.owner, "personal")
        summary = self.ctx["current"]["plan"]["end"]
        self.assertEqual(summary, "18:00")
        from campuspause.context import plan_view

        pv = plan_view(self.ctx["current"])
        self.assertIn("硬截止 18:00", pv["summary_for_reply"])
        self.assertIn("最迟 17:50", pv["summary_for_reply"])

    def test_diary_minutes_and_adjust_and_clear(self):
        t = self.send(
            "昨天社交90分钟，运动30分钟。",
            call("update_diary", day="yesterday", q6_6_minutes=90, q6_7_minutes=30),
            "记好了。",
        )
        self.assertEqual(t["trace"][0]["status"], "ok")
        row = drafts.row_for(self.ctx, "2026-12-23")
        self.assertEqual((row["q6_6"], row["q6_7"]), (3, 2))
        t2 = self.send(
            "运动再加一档，社交先清空",
            call("update_diary", day="yesterday", adjust={"q6_7": 1}, clear_fields=["q6_6"]),
            "改好了。",
        )
        self.assertEqual(t2["trace"][0]["status"], "ok")
        row2 = drafts.row_for(self.ctx, "2026-12-23")
        self.assertEqual(row2["q6_7"], 3)
        self.assertNotIn("q6_6", row2)

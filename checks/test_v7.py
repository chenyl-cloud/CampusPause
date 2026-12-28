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

        # Also create an existing formal plan to verify private turn does NOT overwrite it
        self.op("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        formal_id = self.view["current"]["id"]

        # Task 16 style private turn: reply & ephemeral indoor plan shown separately, formal plan/diary/history untouched!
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
        self.assertEqual(res["current"]["id"], formal_id)
        self.assertIsNotNone(res.get("ephemeral_plan"))
        self.assertEqual(res["ephemeral_plan"]["plan"]["first"]["kind"], "stretch")
        self.assertEqual(res["history_count"], 1)
        self.assertEqual(res["diary"], [])
        # Reloading state confirms private turn & ephemeral plan were never retained
        fresh = self.service.read(self.owner, "personal")
        self.assertEqual(fresh["history_count"], 1)
        self.assertEqual(fresh["current"]["id"], formal_id)
        self.assertNotIn("ephemeral_plan", fresh)
        self.assertEqual(len(fresh["turns"]), 2)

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

    def test_per_field_undo_preserves_later_manual_and_explicit_edits(self):
        """Plan A 1.1: undoing an earlier chat write keeps later manual 4 basic & later explicit score."""
        self.op("remember", enabled=True)
        self.op("consent", enabled=True)
        # 1. Chat estimates Q3=2, Q5=2 first
        self.http.queue.extend(
            [
                call("update_diary", uid="u1", day="yesterday", q3=2, q5=2, inferred_fields=["q3", "q5"]),
                "已记下专注 2 分和情绪 2 分。",
            ]
        )
        self.op("chat", text="昨天分心又低落")
        chat_undo_id = self.view["turns"][-1]["diary_change"]["id"]
        # 2. User fills basic 4 via form -> 6/6 + forecast 41.79%
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q6_7=2, q6_6=3))
        self.assertEqual(self.view["diary_yesterday"]["filled_count"], 6)
        self.assertAlmostEqual(self.view["forecast"]["probability"] * 100, 41.79, delta=0.05)
        # 3. User explicitly changes Q5 to 3 -> 38.22%
        self.http.queue.extend(
            [
                call("update_diary", uid="u2", day="yesterday", q5=3),
                "情绪改成 3 分了。",
            ]
        )
        self.op("chat", text="情绪改成 3 分吧")
        q5_undo_id = self.view["turns"][-1]["diary_change"]["id"]
        self.assertEqual(self.view["diary_yesterday"]["answers"]["q5"], 3)
        self.assertEqual(self.view["diary_yesterday"]["origins"]["q5"], "explicit")
        # 4. Undo the EARLIER chat write (Q3=2, Q5=2): MUST keep basic 4 AND keep later explicit Q5=3, removing only Q3!
        self.op("diary_undo", id=chat_undo_id, day="2026-12-23")
        ans = self.view["diary_yesterday"]["answers"]
        orig = self.view["diary_yesterday"]["origins"]
        self.assertEqual(ans, dict(q4=2, q2=3, q6_7=2, q6_6=3, q5=3))
        self.assertEqual(orig["q5"], "explicit")
        self.assertNotIn("q3", ans)
        self.assertNotIn("q3", orig)
        self.assertIsNone(self.view["forecast"])
        # Verify SQLite persistence matches view
        reloaded = Service(self.tmp.name, clock=lambda: datetime(2026, 12, 24, 9, 0, tzinfo=ZONE)).read(
            self.owner, "personal"
        )
        self.assertEqual(reloaded["diary_yesterday"]["answers"], ans)
        # 5. Now undo Q5=3 -> chain passed None before_val, so Q5 is cleanly removed (NOT restored to deleted 2!)
        self.op("diary_undo", id=q5_undo_id, day="2026-12-23")
        self.assertEqual(self.view["diary_yesterday"]["answers"], dict(q4=2, q2=3, q6_7=2, q6_6=3))
        self.assertNotIn("q5", self.view["diary_yesterday"]["origins"])

    def test_undo_last_field_cleans_empty_day_row_and_metadata(self):
        self.op("consent", enabled=True)
        self.http.queue.extend([call("update_diary", day="yesterday", q3=2, inferred_fields=["q3"]), "记下了。"])
        self.op("chat", text="昨天老走神")
        uid = self.view["turns"][-1]["diary_change"]["id"]
        self.op("diary_undo", id=uid, day="2026-12-23")
        self.assertEqual(self.view["diary"], [])
        self.assertNotIn("2026-12-23", self.view["origins"])
        self.assertEqual(self.view["diary_yesterday"]["filled_count"], 0)

    def test_f6_sensitivity_top_drivers_and_frozen_inputs_snapshot(self):
        """Plan A 2.1 & 2.2: sensitivity top_drivers (-4.58pp q4, -3.57pp q5), nested forecast summary, frozen inputs."""
        from campuspause.context import energy_view, result_summary

        self.op("consent", enabled=True)
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q6_7=2, q6_6=3))
        self.http.queue.extend(
            [
                call("update_diary", uid="u1", day="yesterday", q3=2, q5=2, inferred_fields=["q3", "q5"]),
                "补齐了。",
            ]
        )
        self.op("chat", text="昨天专注和情绪都 2 分")
        # 1. Nested forecast summary preserved in trace!
        trace_row = self.view["turns"][-1]["trace"][0]
        self.assertEqual(trace_row["summary"]["forecast"]["status"], "ok")
        self.assertAlmostEqual(trace_row["summary"]["forecast"]["probability"] * 100, 41.79, delta=0.05)
        # 2. Frozen inputs and exact top_drivers
        fc = self.view["forecast"]
        self.assertEqual(fc["inputs"], dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        ev = energy_view(fc)
        self.assertEqual(len(ev["top_drivers"]), 2)
        self.assertEqual(ev["top_drivers"][0]["field"], "q4")
        self.assertAlmostEqual(ev["top_drivers"][0]["delta_pp"], -4.58, delta=0.02)
        self.assertTrue(ev["top_drivers"][0]["crosses_threshold"])
        self.assertEqual(ev["top_drivers"][1]["field"], "q5")
        self.assertAlmostEqual(ev["top_drivers"][1]["delta_pp"], -3.57, delta=0.02)
        self.assertIn("preference=auto", ev["summary_for_reply"])
        # 3. Create plan, then change q5=3: old plan keeps original frozen inputs & id!
        self.op("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        old_energy = self.view["current"]["energy"]
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q3=2, q5=3, q6_7=2, q6_6=3))
        self.assertTrue(self.view["plan_forecast_stale"])
        self.assertEqual(self.view["current"]["energy"]["id"], old_energy["id"])
        self.assertEqual(self.view["current"]["energy"]["inputs"]["q5"], 2)
        self.assertEqual(self.view["forecast"]["inputs"]["q5"], 3)

    def test_preference_scope_ranking_vs_chat_and_pause_not_consumed_by_snapshot(self):
        """Plan A 3.1: scope='ranking' hidden from chat, scope='chat' included, preference_pause preserved for ranking."""
        from campuspause import context as ctx_mod

        self.op("preference", action="choose", field="company", value="solo", scope="ranking")
        self.op("preference", action="confirm", confirmed=True, scope="ranking")
        self.assertEqual(self.view["preferences"]["company"]["scope"], "ranking")
        self.op("consent", enabled=True)
        self.http.queue.append("好的。")
        self.op("chat", text="聊聊天")
        snap1 = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"]
        self.assertNotIn("chat_preferences", snap1)

        # Toggle to scope="chat" -> now visible in snapshot
        self.op("preference", action="scope", field="company", scope="chat")
        self.assertEqual(self.view["preferences"]["company"]["scope"], "chat")
        self.http.queue.append("记住你平时偏向独处。")
        self.op("chat", text="帮我想想安排")
        snap2 = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"]
        self.assertEqual(snap2["chat_preferences"]["company"]["value"], "solo")

        # Pause preferences for next turn: snapshot hides them WITHOUT consuming preference_pause
        self.op("preference", action="pause")
        self.http.queue.append("这次先不参考。")
        self.op("chat", text="这次随便聊聊")
        snap3 = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"]
        self.assertNotIn("chat_preferences", snap3)
        # Next arrange still observes and consumes the pause, after which chat_preferences reappears
        self.op("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        self.http.queue.append("又恢复参考了。")
        self.op("chat", text="再聊一句")
        snap4 = json.loads(self.http.payloads[-1]["messages"][-1]["content"])["state"]
        self.assertEqual(snap4["chat_preferences"]["company"]["value"], "solo")

    def test_v06_summary_for_reply_swim_leave_vs_walk_return(self):
        """Plan A 5.2: swim summary mentions '离馆', walk fallback mentions '返回' without '离馆'."""
        from campuspause.context import plan_view

        self.send(
            "今天17:00到18:40游泳，泳池开着，去回各10分，换洗各15分，游40分，留10分，最晚几点离馆，来不及改散步。",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="17:00",
                end="18:40",
                activity="swim",
                alternative="walk",
                duration=40,
                buffer=10,
                latest="leave",
                route=dict(legs=dict(outbound=10, inbound=10, before=15, after=15)),
                venue=dict(pool="open"),
            ),
            "安排游泳。",
        )
        pv1 = plan_view(self.ctx["current"])
        self.assertEqual(pv1["first"]["latest_leave"], "18:20")
        self.assertIn("最晚 18:20 离馆", pv1["summary_for_reply"])

        self.send(
            "组会提前20分钟，18:20就要到，预留不变，帮我改一下。",
            call("plan_activity", action="edit", end="18:20"),
            "改成散步了。",
        )
        pv2 = plan_view(self.ctx["current"])
        self.assertIn("walk", pv2["first"]["kind"])
        self.assertEqual(pv2["first"]["return_at"], "17:30")
        self.assertNotIn("离馆", pv2["summary_for_reply"])
        self.assertIn("17:30 返回", pv2["summary_for_reply"])

    def test_cross_day_undo_restores_entered_date_and_incomplete_note_is_accurate(self):
        """Codex verification fixes #2 & #3: cross-day undo restores entered[day], clearing field reports no new forecast."""
        day1 = datetime(2026, 12, 28, 20, 0, tzinfo=ZONE)
        day2 = datetime(2026, 12, 29, 9, 0, tzinfo=ZONE)
        clock = [day1]
        svc = Service(self.tmp.name, assistant=self.bot, clock=lambda: clock[0])
        st = svc.read(self.owner, "personal")

        def run(op, **kw):
            nonlocal st
            st = svc.change(self.owner, dict(space="personal", revision=st["revision"], op=op, **kw))
            return st

        run("remember", enabled=True)
        run("diary_save", day="today", values=dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        # Advance to day 2 and reload from SQLite
        clock[0] = day2
        svc2 = Service(self.tmp.name, assistant=self.bot, clock=lambda: clock[0])
        st = svc2.read(self.owner, "personal")

        def run2(op, **kw):
            nonlocal st
            st = svc2.change(self.owner, dict(space="personal", revision=st["revision"], op=op, **kw))
            return st

        self.assertFalse(st["forecast"]["retrospective"])
        run2("consent", enabled=True)
        self.http.queue.extend([call("update_diary", day="yesterday", q5=3), "情绪改 3 分。"])
        run2("chat", text="把昨天情绪改成 3 分")
        uid = st["turns"][-1]["diary_change"]["id"]
        self.assertTrue(st["forecast"]["retrospective"])
        # Undo day-2 edit -> entered restores to 2026-12-28 and retrospective returns to False!
        run2("diary_undo", id=uid, day="2026-12-28")
        self.assertFalse(st["forecast"]["retrospective"])
        self.assertAlmostEqual(st["forecast"]["probability"] * 100, 41.79, delta=0.05)
        # Restart service and verify persisted entered date remains 2026-12-28 (retrospective=False)
        reopened = Service(self.tmp.name, clock=lambda: day2).read(self.owner, "personal")
        self.assertFalse(reopened["forecast"]["retrospective"])

        # Fix #2: with active plan, clearing a diary field returns '暂无新预测' note (not '精力估计已更新')
        run2("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        self.http.queue.extend([call("update_diary", day="yesterday", clear_fields=["q5"]), "已清空情绪。"])
        run2("chat", text="清空昨天的情绪分")
        tool_msg = json.loads(self.http.payloads[-1]["messages"][-1]["content"])
        self.assertIn("暂无新预测", tool_msg["plan_unchanged_note"])
        self.assertNotIn("精力估计已更新", tool_msg["plan_unchanged_note"])

    def test_guard_redact_keeps_ordinary_chat_and_still_hides_real_pii(self):
        """Codex 586561a audit #1: narrow redact rules never eat ordinary daily phrases, still hide real PII."""
        benign = [
            "室友发微信说组会提前到17:40了，帮我改一下。",
            "室友发来微信：组会提前到17:40了，帮我改一下。",
            "刚跟同学在微信上吵了一架，先听我说。",
            "我想给妈妈打电话聊十分钟。",
            "电话：先别过来了，我马上回去。",
            "我叫个同学一起去图书馆。",
            "宿舍2个人都在写作业。",
            "校园卡密码忘了，下午去补办。",
            "图书馆地址在哪？",
        ]
        for text in benign:
            with self.subTest(benign=text):
                out = guard.redact(text)
                self.assertEqual(out, text.replace("：", ":"))
                self.assertNotIn("〔已隐藏〕", out)

        sensitive = [
            ("手机号13812345678", "13812345678"),
            ("电话：021-65432100", "65432100"),
            ("微信号 testuser_2026", "testuser_2026"),
            ("微信号：alice_2026", "alice_2026"),
            ("微信：alice_2026", "alice_2026"),
            ("微信号是alice_2026", "alice_2026"),
            ("姓名：王小明", "王小明"),
            ("我名叫张小明", "张小明"),
            ("邮箱 test@campus.edu.cn", "test@campus.edu.cn"),
            ("学号 2023123456", "2023123456"),
            ("我住在东区3号楼402室", "402"),
            ("宿舍502", "502"),
        ]
        for text, secret in sensitive:
            with self.subTest(sensitive=text):
                out = guard.redact(text)
                self.assertNotIn(secret, out)
                self.assertIn("〔已隐藏〕", out)

    def test_already_reviewed_today_does_not_claim_yesterday_incomplete(self):
        """Codex 586561a audit #2: filling today's q4 after planning does not misreport yesterday incomplete."""
        self.op("consent", enabled=True)
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        self.op("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        self.assertFalse(self.view["plan_forecast_stale"])

        # Now user reviews today's physical energy via chat (yesterday is still 6/6!)
        self.http.queue.extend(
            [
                call("update_diary", day="today", q4=4, q2=4, q3=4, q5=4, q6_7=2, q6_6=3),
                "今天状态记好了。",
            ]
        )
        self.op("chat", text="今天体力4分睡眠4分专注4分情绪4分运动半小时社交一个半小时")
        self.assertFalse(self.view["plan_forecast_stale"])
        tool_msg = json.loads(self.http.payloads[-1]["messages"][-1]["content"])
        self.assertIn("今天已有本人体力自评", tool_msg["plan_unchanged_note"])
        self.assertNotIn("尚未齐备", tool_msg["plan_unchanged_note"])

        # Legacy dead keys/commands are cleanly retired
        self.assertNotIn("drafts", self.ctx)
        with self.assertRaises(ValueError):
            self.op("refresh", id="legacy")

    def test_skip_forecast_same_batch_update_diary_does_not_claim_incomplete(self):
        """Codex 969496c audit #3: omitting forecast in same batch does not falsely claim yesterday incomplete."""
        self.op("consent", enabled=True)
        self.op("diary_save", day="yesterday", values=dict(q4=2, q2=3, q3=2, q5=2, q6_7=2, q6_6=3))
        self.op("arrange", values=dict(day="today", activity="read", start="17:00", end="18:00"))
        self.http.queue.extend(
            [
                [
                    call("update_diary", uid="u_skip", day="yesterday", q5=3),
                    call("plan_activity", uid="p_skip", action="edit", activity="walk", forecast_use="omit_turn"),
                ],
                "已把昨天情绪改为 3 分，并按你要求不用预测改成散步。",
            ]
        )
        self.op("chat", text="把昨天情绪改成 3 分，这轮不用预测，帮我改去散步。")
        diary_tool_msg = json.loads(self.http.payloads[-1]["messages"][-2]["content"])
        self.assertIn("本次未生成新预测", diary_tool_msg["plan_unchanged_note"])
        self.assertNotIn("尚未齐备", diary_tool_msg["plan_unchanged_note"])

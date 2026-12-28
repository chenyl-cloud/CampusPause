"""Only the latest effective proposal can be published once."""

import json
from copy import deepcopy
from unittest.mock import patch

from campuspause import actions
from checks.support64 import Dialogue, call

P = "plan_activity"
TEXT = "麻烦排阅读，今天下午三点到四点半，选常规版。"


def schedule(**kw):
    return call(
        P,
        dict(
            dict(
                action="create",
                activity="read",
                day="today",
                start="15:00",
                end="16:30",
                evidence=TEXT,
            ),
            **kw,
        ),
        uid="p0",
    )


def patch_latest(uid, action="edit", evidence=TEXT, **kw):
    def build(payload):
        previous = json.loads(payload["messages"][-1]["content"])
        return call(P, action=action, base_id=previous["id"], evidence=evidence, uid=uid, **kw)

    return build


class Transaction(Dialogue):
    def test_undo_after_multiple_revisions_uses_original(self):
        self.send(TEXT, schedule(preference="short"), "可以。")
        original = deepcopy(self.ctx["current"])
        first = call(
            P, action="edit", base_id=original["id"], activity="study", evidence=TEXT, uid="p1"
        )

        def amend(payload):
            self.assertEqual(self.ctx["current"], original)
            preview = json.loads(payload["messages"][-1]["content"])
            self.assertNotIn("tentative", preview)
            self.assertTrue(preview["will_publish"])
            self.assertIs(preview["requires_confirmation"], False)
            return patch_latest("p2", activity="read", preference="long")(payload)

        with patch.object(actions, "promote", wraps=actions.promote) as publish:
            t = self.send(TEXT, first, amend, "换成常规版了。")
            self.assertEqual(publish.call_count, 1)
        p = self.ctx["current"]
        self.assertEqual(p["plan"]["first"]["duration"], 20)
        self.assertEqual(p["last_change"]["before"]["duration"], 10)
        self.assertEqual(self.ctx["previous"], original)
        self.assertEqual(t["publication"]["id"], p["id"])
        self.assertTrue(t["trace"][0]["summary"]["tentative"])
        self.assertFalse(t["trace"][0].get("committed"))
        self.assertTrue(t["trace"][1]["committed"])
        self.send("撤销", call(P, action="undo", base_id=p["id"], evidence="撤销"), "恢复了。")
        self.assertEqual(self.ctx["current"]["facts"], original["facts"])
        self.assertIsNone(self.ctx["previous"])

    def test_first_create_withdrawn_then_user_can_undo_first_publish(self):
        t = self.send(TEXT, schedule(), patch_latest("drop", "undo"), "先不动。")
        self.assertIsNone(self.ctx["current"])
        self.assertFalse(t.get("publication"))
        self.assertIsNone(self.ctx["previous"])
        self.op("consent", enabled=True)
        self.http.queue.extend([schedule(), "好。"])
        view = self.op("chat", text=TEXT)
        self.assertTrue(view["can_undo"])
        end = self.op("undo", id=view["current"]["id"])
        self.assertIsNone(end["current"])
        self.assertFalse(end["can_undo"])

    def test_bad_amendment_cannot_publish_wrong_first_try_or_drop_independent_diary(self):
        self.send(TEXT, schedule(preference="short"), "好的。")
        original = deepcopy(self.ctx["current"])
        for bad in [
            patch_latest("late", end="14:00"),
            patch_latest("shape", task="读"),
            patch_latest("no", evidence="我没说过"),
            patch_latest("miss", activity="swim", venue=dict(pool="open"), duration=1000),
            call(P, action="edit", base_id="not_there", evidence=TEXT, uid="missing"),
        ]:
            t = self.send(
                TEXT + "今天睡眠四分。",
                [
                    call(
                        P,
                        action="edit",
                        base_id=original["id"],
                        activity="study",
                        evidence=TEXT,
                        uid="first",
                    ),
                ],
                bad,
                call(
                    "update_diary_draft",
                    day="today",
                    base_version=(self.ctx["drafts"].get(self.ctx["day"]) or {}).get(
                        "version", "d0"
                    ),
                    operations=[dict(op="set", field="q2", value=4, evidence="今天睡眠四分")],
                ),
                "暂时没改。",
            )
            self.assertEqual(self.ctx["current"], original)
            self.assertFalse(t.get("publication"))
            self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"]["q2"], 4)

    def test_same_effect_preserves_version_and_withdrawals(self):
        self.send(TEXT, schedule(preference="long"), "好。")
        p = deepcopy(self.ctx["current"])
        t = self.send(
            TEXT,
            call(P, action="edit", base_id=p["id"], preference="long", evidence=TEXT),
            "已经是常规版。",
        )
        self.assertFalse(t.get("publication"))
        self.assertEqual(self.ctx["current"], p)
        self.assertIsNone(self.ctx["previous"])

    def test_same_batch_data_requires_a_read_before_authorized_change(self):
        self.ctx["diary"] = [dict(day="2026-12-23", q2=3, q3=2, q4=2, q5=1, q6_6=3, q6_7=2)]
        t = self.send(
            TEXT,
            [call("forecast_energy", target_day="today"), schedule()],
            call(P, uid="p1", **json.loads(schedule()["function"]["arguments"])),
            "好。",
        )
        self.assertEqual([r["status"] for r in t["trace"]], ["ok", "needs_tool", "ok"])
        self.assertTrue(t["trace"][0]["delivered"])
        self.assertTrue(self.ctx["current"]["forecast_used"])
        self.assertTrue(t["trace"][-1]["committed"])

    def test_dependent_proposal_in_new_clock_slot_cannot_publish(self):
        from datetime import timedelta
        from checks.support64 import NOW
        from campuspause.service import Conflict

        self.op("consent", enabled=True)

        def late(payload):
            self.service.clock = lambda: NOW + timedelta(hours=8)
            return "排好了。"

        self.http.queue.extend([schedule(), late])
        with self.assertRaises(Conflict):
            self.op("chat", text=TEXT)
        self.assertIsNone(self.service.read(self.owner, "personal")["current"])

    def test_lost_final_reply_then_old_id_retry_and_duplicate_request(self):
        self.op("consent", enabled=True)
        self.http.queue.extend(
            [
                schedule(activity="study"),
                patch_latest("amend", activity="read"),
                TimeoutError(),
                TimeoutError(),
            ]
        )
        request = dict(
            op="chat",
            text=TEXT,
            space="personal",
            revision=self.view["revision"],
            request_id="once123456789",
        )
        self.view = self.service.change(self.owner, request)
        p = self.view["current"]
        self.assertEqual(p["facts"]["activity"], "read")
        self.assertTrue(self.view["can_retry"])
        self.assertEqual(self.service.change(self.owner, request), self.view)
        self.http.queue.append("已安排好阅读。")
        view = self.op("retry")
        self.assertEqual(view["current"], p)
        self.assertFalse(view["turns"][-1]["trace"])
        self.assertEqual(self.http.payloads[-1]["tool_choice"], "none")
        self.assertFalse(view["can_retry"])

    def test_no_automatic_release_after_failed_second_try(self):
        self.ctx["settings"]["source"] = "clear"
        for patch_values in (
            dict(activity="walk"),
            dict(activity="swim", duration=150, exclusive=True),
        ):
            self.send(
                TEXT, schedule(activity="study"), patch_latest("p2", **patch_values), "暂不改。"
            )
            self.assertIsNone(self.ctx["current"])
            self.assertIsNone(self.ctx["pending"])

    def test_changing_a_proposal_drops_dependent_trial_and_rejects_old_ids(self):
        def trial(payload):
            temp = json.loads(payload["messages"][-1]["content"])["id"]
            self.temp = temp
            return call("preview_change", base_id=temp, change="deadline", minutes=5)

        def repair(_):
            return call(
                P, base_id=self.temp, action="edit", activity="read", evidence=TEXT, uid="fix"
            )

        t = self.send(TEXT, schedule(activity="study"), trial, repair, "好。")
        self.assertEqual([r["status"] for r in t["trace"]], ["ok", "ok", "ok"])
        self.assertIsNone(self.ctx["preview"])
        self.assertNotEqual(self.temp, self.ctx["current"]["id"])
        self.assertEqual(self.ctx["current"]["facts"]["activity"], "read")


class FactClaims(Dialogue):
    def test_previous_card_and_preview_are_not_evidence_of_a_change(self):
        self.send(TEXT, schedule(), "好。")
        initial = deepcopy(self.ctx["current"])
        for msg in ("已帮你改好计划。", "已经把结束时间改成16:30。", "阅读安排好了。"):
            result = self.send("原来是几点？", msg, "原安排仍然在。")
            self.assertEqual(result["reply"], "原安排仍然在。")
            self.assertFalse(result["trace"])
            self.assertEqual(self.ctx["current"], initial)
        result = self.send(
            "提前5分钟呢",
            call("preview_change", base_id=initial["id"], change="deadline", minutes=5),
            "已经帮你安排好了。",
            "只是试算。",
        )
        self.assertEqual(result["reply"], "只是试算。")
        self.assertEqual(self.ctx["current"], initial)

    def test_uncommitted_or_unchanged_cannot_back_claim_but_quoted_text_is_allowed(self):
        t = self.send(
            TEXT, schedule(), patch_latest("drop", "undo"), "已帮你改好计划。", "先不改。"
        )
        self.assertEqual(t["reply"], "先不改。")
        self.send(TEXT, schedule(), "安排好了。")
        p = self.ctx["current"]
        t = self.send(
            TEXT,
            call(P, action="edit", base_id=p["id"], end="16:30", evidence=TEXT),
            "已完成排程。",
            "原本就是这个时间。",
        )
        self.assertEqual(t["reply"], "原本就是这个时间。")
        message = "他回复“已帮你改好计划”，但我没要求改。"
        self.assertEqual(self.send(message, message)["reply"], message)
        self.ctx["diary"] = [dict(day=self.ctx["day"], q4=3)]
        t = self.send("这份呢？", "已保存日记，日期是" + self.ctx["day"], "先确认。")
        self.assertEqual(t["reply"], "先确认。")

    def test_forecast_and_weather_ownership_and_unrelated_numbers(self):
        from campuspause.context import workspace

        self.ctx = workspace("low")
        self.ctx["settings"]["online"] = True
        calls = [
            call("forecast_energy", target_day="today"),
            call("get_weather", day="today", city="上海", start="15:00", end="16:00"),
        ]
        t = self.send(
            "帮我看看体力和天气。",
            calls,
            "精力偏低的概率是20%，最高降水概率为44%。",
            "偏低概率约44%，模拟天气详见卡片。",
        )
        self.assertTrue(t.get("corrected"))
        t = self.send("之前的值？", "今天身体精力偏低的预测概率是40%。", "预测约为44.25%。")
        self.assertTrue(t.get("corrected"))
        t = self.send("再查一次", calls, "刚刚重新预测了精力。", "沿用已有结果。")
        self.assertTrue(t.get("corrected"))
        self.assertTrue(all(r.get("cached") for r in t["trace"]))
        for phrase in ("已查到天气。", "实时天气显示降雨。", "我刚查过上海天气。"):
            self.assertEqual(
                self.send("下雨吗？", phrase, "仅有模拟结果。")["reply"], "仅有模拟结果。"
            )
        text = "天气预报和精力预测都按卡片来。社团那张海报我再帮你缩到80%。"
        self.assertEqual(self.send("海报呢？", text)["reply"], text)


class Retry(Dialogue):
    def test_retry_is_built_from_surviving_state_only(self):
        self.op("consent", enabled=True)
        self.http.queue.extend(
            [
                schedule(activity="study"),
                patch_latest("fix", activity="read"),
                TimeoutError(),
                TimeoutError(),
            ]
        )
        v = self.op("chat", text=TEXT)
        self.http.queue.append("阅读已经安排好了。")
        self.op("retry")
        last = self.http.payloads[-1]
        self.assertEqual(last["tool_choice"], "none")
        self.assertIn(v["current"]["id"], str(last["messages"]))
        self.assertNotIn(v["turns"][-1]["trace"][0]["summary"]["id"], str(last["messages"]))
        self.assertFalse(any(m["role"] == "tool" for m in last["messages"]))
        self.assertEqual(self.view["turns"][-1]["status"], "ok")

    def test_same_create_after_different_intermediate_candidate_is_not_a_stale_cache_hit(self):
        first = schedule()
        self.send(
            TEXT, first, patch_latest("mistake", activity="study"), dict(first, id="p3"), "好。"
        )
        self.assertEqual(self.ctx["current"]["facts"]["activity"], "read")

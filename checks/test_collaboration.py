"""Synthetic responses at the provider boundary. No keys or network required."""

import json
import unittest

from campuspause.agent import Assistant, workspace
from campuspause.remote import DeepSeek
from checks.test_remote import intent, response


class Collaboration(unittest.TestCase):
    def test_replay_stays_local_and_composition_does_not_need_private_scores(self):
        c = workspace("low")
        c["entered"][c["diary"][0]["day"]] = c["day"]
        t = self.run_turn("看看今天的精力预测", intent("forecast_energy"), c=c)
        self.assertTrue(t["energy"]["retrospective"])
        self.assertEqual(self.sent, [])
        self.run_turn("17:00 到 18:00 想自习", intent("plan_activity", use=["forecast_energy"]))
        self.assertEqual(set(self.sent[-1]), {"id", "facts"})

    def run_turn(self, question, proposal, *, c=None):
        self.sent = []

        def api(payload):
            body = json.loads(payload["messages"][-1]["content"])
            self.sent.append(body)
            if "tools" in payload:
                return proposal
            text = "可以{主选}，用{时长}，{返回}回来。{依据}。"
            if body["facts"]["has_backup"]:
                text += "也可以{备选}，{备返}回来。"
            return response({"id": body["id"], "text": text})

        self.ctx = c or workspace("steady")
        self.ctx["settings"]["online"] = True
        bot = Assistant(provider=DeepSeek(transport=api))
        return bot.send(self.ctx, question)

    def test_independent_tools_can_be_proposed_in_reverse_without_a_retry(self):
        t = self.run_turn(
            "17:00 到 18:00 想散步", intent("plan_activity", use=["get_weather", "forecast_energy"])
        )
        self.assertEqual(t["engine"], "deepseek")
        m = t["remote"]
        self.assertEqual(m["calls"], 2)
        self.assertEqual(m["proposed"], ["get_weather", "forecast_energy", "plan_activity"])
        self.assertEqual(m["executed"], ["forecast_energy", "get_weather", "plan_activity"])
        self.assertEqual(m["normalized"], m["executed"])
        self.assertFalse(m["issues"])

    def test_duplicate_or_invented_dependencies_fail_closed_without_echoing_untrusted_text(self):
        for use, reason in [
            (["get_weather", "get_weather"], "duplicate_dependency"),
            (["private_unlisted_tool"], "unknown_dependency"),
            ("get_weather", "invalid_sequence"),
        ]:
            t = self.run_turn("17:00 到 18:00 想自习", intent("plan_activity", use=use))
            self.assertEqual(t["engine"], "fallback")
            self.assertEqual([i["reason"] for i in t["remote"]["issues"]], [reason, reason])
            self.assertNotIn("private_unlisted_tool", str(t))
            self.assertIsNone(t["weather"])

    def test_tool_permissions_are_based_on_the_updated_date_and_refusal(self):
        for q in ("明天 17:00 到 18:00 想自习", "17:00 到 18:00 想读书，别用模型"):
            t = self.run_turn(q, intent("plan_activity", use=["forecast_energy"]))
            self.assertFalse(self.sent[0]["allow_forecast"])
            self.assertIsNone(t["energy"])
            self.assertEqual(t["remote"]["executed"], ["plan_activity"])
            self.assertEqual(t["remote"]["removed"], ["forecast_energy"])
        t = self.run_turn("17:00 到 18:00 想自习", intent("plan_activity", use=[]))
        self.assertTrue(self.sent[0]["allow_forecast"])
        self.assertEqual(t["remote"]["added"], ["forecast_energy"])

    def test_explicit_refusals_disable_outbound_calls_before_dispatch(self):
        t = self.run_turn("17:00 到 18:00 想散步，别联网，也别用我的日记", None)
        self.assertFalse(self.sent)
        self.assertNotIn("remote", t)
        self.assertIsNone(t["weather"])
        self.assertIsNone(t["energy"])
        self.assertFalse(t["plan"]["first"]["outside"])
        t = self.run_turn(
            "17:00 到18:00 想走走，不要查天气",
            intent("plan_activity", use=["get_weather", "forecast_energy"]),
        )
        self.assertFalse(self.sent[0]["allow_weather"])
        self.assertIsNone(t["weather"])
        self.assertEqual(t["remote"]["removed"], ["get_weather"])

    def test_provider_cannot_turn_the_primary_venue_into_a_global_refusal(self):
        t = self.run_turn(
            "17:00 到17:35 想室内自习45分钟，来不及就去散步。",
            intent(
                "plan_activity",
                place="inside",
                evidence={"place": "室内自习"},
                use=["forecast_energy"],
            ),
        )
        self.assertEqual(t["plan"]["first"]["kind"], "long_walk")
        self.assertIn("place", t["remote"]["rejected"])

    def test_overrides_leave_previous_plan_bound_to_the_revision(self):
        c = workspace("steady")
        bot = Assistant()
        plan = bot.send(c, "17:00 到18:00 想散步")
        new = bot.send(c, "同一时段重排，别用我的日记")
        self.assertEqual(new["plan"]["replaces"], plan["plan"]["id"])
        self.assertIsNone(new["energy"])
        self.assertIsNone(bot.send(c, "还是走大圈")["energy"])

    def test_model_can_supply_grounded_qualitative_information_missing_from_offline_parse(self):
        q = "17:00 到 18:00，我像被抽空了，心里有股说不出的失落，想拉个人作伴，待在屋里翻几页小说，省时一点"
        spans = dict(
            activity="翻几页小说",
            place="待在屋里",
            company="拉个人作伴",
            feeling="像被抽空了",
            mood="心里有股说不出的失落",
            preference="省时一点",
        )
        t = self.run_turn(
            q,
            intent(
                "plan_activity",
                activity="read",
                place="inside",
                company="together",
                feeling="tired",
                mood="down",
                preference="short",
                evidence=spans,
                use=["forecast_energy"],
            ),
        )
        self.assertEqual(t["engine"], "deepseek")
        self.assertEqual(t["plan"]["first"]["kind"], "short_read")
        self.assertEqual(self.ctx["facts"]["feeling"], "tired")
        self.assertEqual(self.ctx["facts"]["company"], "together")
        self.assertEqual(self.ctx["facts"]["mood"], "down")
        self.assertEqual(self.ctx["facts"]["place"], "inside")
        self.assertEqual(set(t["remote"]["accepted"]), set(spans))
        for span in spans.values():
            self.assertNotIn(span, str(t["remote"]))
            self.assertNotIn(span, str(self.sent[-1]))

    def test_clock_and_duration_need_a_matching_value_and_role(self):
        q = "明儿17h00下课，18h40之前回来，去游泳。往返合计20分钟、更衣总计30分钟、水里待40分钟，留足10分钟。"
        spans = dict(
            when="明儿",
            start="17h00下课",
            end="18h40之前回来",
            prep="更衣总计30分钟",
            duration="水里待40分钟",
            buffer="留足10分钟",
        )
        t = self.run_turn(
            q,
            intent(
                "plan_activity",
                activity="swim",
                when="tomorrow",
                start="17:00",
                end="18:40",
                travel=20,
                prep=30,
                duration=40,
                buffer=10,
                evidence=spans,
                use=["get_weather"],
            ),
        )
        self.assertEqual(t["kind"], "plan")
        self.assertIsNone(t["energy"])
        self.assertEqual(t["plan"]["day"], "2026-12-25")
        self.assertEqual(t["plan"]["first"]["return_at"], "18:30")
        self.assertEqual(t["plan"]["first"]["spare"], 0)
        self.assertEqual(set(t["remote"]["accepted"]), set(spans))
        bad = self.run_turn(
            "想游泳，往返20分钟",
            intent(
                "plan_activity",
                start="17:00",
                end="18:40",
                pool="open",
                prep=20,
                city="北京",
                evidence={"prep": "往返20分钟", "start": "想游泳", "pool": "游泳"},
                use=["get_weather"],
            ),
        )
        self.assertEqual(bad["kind"], "clarify")
        self.assertFalse(bad["trace"])
        self.assertFalse({"start", "end", "city", "pool", "prep"} & self.ctx["facts"].keys())

    def test_questions_and_negations_never_confirm_opening_or_erase_exclusions(self):
        t = self.run_turn(
            "17:00 到 19:00 想游泳，泳池开放吗？不想在室外",
            intent(
                "plan_activity",
                place="outside",
                pool="open",
                evidence={"place": "室外", "pool": "泳池开放"},
                use=["get_weather"],
            ),
        )
        self.assertIn("确认泳池开放", t["reply"])
        self.assertIsNone(t["weather"])
        self.assertEqual(self.ctx["facts"]["place"], "inside")
        t = self.run_turn(
            "17:00 到 18:00，我室友像被抽空了。我想自习",
            intent(
                "plan_activity",
                feeling="tired",
                evidence={"feeling": "像被抽空了"},
                use=["forecast_energy"],
            ),
        )
        self.assertNotIn("feeling", self.ctx["facts"])
        self.assertEqual(t["plan"]["first"]["kind"], "study")

    def test_local_override_reports_the_actual_engine_and_cannot_silently_write_feedback(self):
        t = self.run_turn("先听我说就好，别安排", intent("plan_activity", use=["get_weather"]))
        self.assertEqual(t["kind"], "listen")
        self.assertEqual(t["engine"], "fallback")
        self.assertEqual(t["remote"]["route"], "plan_activity")
        self.assertEqual(t["remote"]["executed"], [])
        t = self.run_turn("17:00 到 18:00 想自习", intent("record_feedback", reason="done"))
        self.assertFalse(self.ctx["feedback"])
        self.assertEqual(t["engine"], "fallback")
        self.assertNotIn("record_feedback", t["remote"]["executed"])

    def test_scoped_time_and_company_cannot_be_invented_at_the_cost_of_the_primary(self):
        t = self.run_turn(
            "17:00到17:35 想自习，不行就去散步12分钟",
            intent(
                "plan_activity",
                duration=12,
                place="inside",
                company="solo",
                evidence={"duration": "散步12分钟", "place": "自习", "company": "不存在的句子"},
                use=["forecast_energy"],
            ),
        )
        self.assertEqual(t["plan"]["first"]["duration"], 25)
        self.assertEqual(t["plan"]["backup"]["duration"], 12)
        self.assertNotIn("place", self.ctx["facts"])
        self.assertNotIn("company", self.ctx["facts"])
        self.assertEqual(t["remote"]["added"], ["get_weather"])

    def test_pasted_service_credentials_do_not_reach_network_logs_or_planner(self):
        secret = "demo" + "Value" * 5
        for pasted in ("API_KEY=" + secret, "sk-" + secret, "Authorization: Bearer " + secret):
            t = self.run_turn("17:00 到 18:00 安排自习。" + pasted, None)
            self.assertFalse(self.sent)
            self.assertEqual(t["kind"], "blocked")
            self.assertNotIn(secret, str(self.ctx))
            self.assertFalse(t["trace"])
            self.assertNotIn("remote", t)

    def test_well_formed_message_cannot_append_an_unverified_venue_or_save_confirmation(self):
        def api(payload):
            if "tools" in payload:
                return intent("plan_activity", use=["forecast_energy"])
            ev = json.loads(payload["messages"][-1]["content"])
            return response(
                dict(
                    id=ev["id"],
                    text="图书馆今天免费。可以{主选}，用{时长}，{返回}回来。{依据}。也可以{备选}，{备返}回来。",
                )
            )

        c = workspace()
        c["settings"]["online"] = True
        t = Assistant(provider=DeepSeek(transport=api)).send(c, "17:00 到 18:00 想自习")
        self.assertEqual(t["engine"], "verified_template")
        self.assertNotIn("免费", t["reply"])
        r = self.run_turn(
            "刚跟室友发生了争执，先听我说。", intent("listen", reply="已经替你记录了反馈。")
        )
        self.assertEqual(r["engine"], "fallback")
        self.assertNotIn("记录了反馈", r["reply"])

"""Check the new language protocol at the same boundary as the six real tools."""

import json

from campuspause import context, protocol
from checks.support64 import Dialogue, call

PLAN = "plan_activity"


class Protocol(Dialogue):
    def run_plan(self, **patch):
        entry = self.ctx.get("current")
        args = (
            dict(action="edit", base_id=entry["id"])
            if entry
            else dict(action="create", day="today", start="14:10", end="16:00")
        )
        text = "请按这组条件安排。"
        self.send(text, call(PLAN, **args, **patch, evidence=text), "请核对。")
        return json.loads(self.http.payloads[-1]["messages"][-1]["content"])

    def test_nested_costs_and_scopes(self):
        plan = self.run_plan(
            activity="read",
            venue=dict(library=True, activity_site="图书馆"),
            route=dict(legs=dict(outbound=7, inbound=11, before=2, after=3)),
            alternative="review",
            alternative_costs=dict(legs=dict(outbound=4, inbound=5)),
            buffer=7,
            exclusive=True,
        )
        self.assertEqual(plan["status"], "ok", plan)
        self.assertEqual((plan["first"]["travel"], plan["backup"]["travel"]), (18, 9))
        updated = self.run_plan(
            route=dict(legs=dict(inbound=0)),
            venue=dict(library=False),
            alternative_costs=dict(legs=dict(outbound=9)),
            buffer=0,
        )
        self.assertEqual(updated["first"]["travel"], 7)
        self.assertEqual(updated["backup"]["travel"], 14)
        self.assertEqual(updated["finish_by"], "16:00")
        self.assertFalse(self.ctx["current"]["facts"]["library"])
        self.assertEqual(self.ctx["current"]["facts"]["activity_site"], "图书馆")
        self.assertNotIn("legs", protocol.PLAN["properties"])
        self.assertEqual(len(protocol.SCHEMAS), 6)

    def test_nested_agenda_edits_clear_and_conflicting_totals(self):
        agenda = dict(
            task=dict(name="提交作业", duration=8),
            blocks=[dict(name="组会", start="15:30", end="15:40")],
        )
        self.run_plan(
            activity="review",
            agenda=agenda,
            travel=4,
            route=dict(legs=dict(inbound=2, outbound=2)),
            exclusive=True,
        )
        self.assertEqual(self.run_plan(agenda=dict(task=dict(duration=9)))["status"], "ok")
        facts = self.ctx["current"]["facts"]
        self.assertEqual(facts["agenda"]["task"], dict(name="提交作业", duration=9))
        self.assertEqual(facts["agenda"]["blocks"], agenda["blocks"])
        old = self.ctx["current"]["id"]
        for patch in (
            dict(clear=["route.legs.inbound"], route=dict(legs=dict(inbound=2))),
            dict(clear=["route.legs.inbound"]),
            dict(clear=["agenda.task"], agenda=dict(task=dict(before=False))),
            dict(clear=["venue.unknown"]),
            dict(travel=6, route=dict(legs=dict(outbound=2))),
        ):
            result = self.run_plan(**patch)
            self.assertEqual(result["status"], "invalid", patch)
            self.assertEqual(self.ctx["current"]["id"], old)
        self.run_plan(clear=["agenda.task", "route.legs"], agenda=dict(blocks=[]))
        self.assertNotIn("agenda", self.ctx["current"]["facts"])
        self.assertNotIn("legs", self.ctx["current"]["facts"])
        self.assertEqual(self.ctx["current"]["facts"]["travel"], 4)

    def test_exclusivity_is_independent_from_hiding_a_backup(self):
        one = self.run_plan(activity="read", no_backup=True, exclusive=False)
        self.assertIsNone(one["backup"])
        self.assertFalse(self.ctx["current"]["facts"]["exclusive"])
        self.run_plan(no_backup=False, exclusive=True)
        self.assertTrue(self.ctx["current"]["plan"]["backup"])
        self.assertTrue(self.ctx["current"]["facts"]["exclusive"])

    def test_venue_patch_preserves_sibling_and_validates_complete_window(self):
        r = self.run_plan(
            activity="swim",
            travel=10,
            prep=10,
            venue=dict(pool="open", pool_hours=dict(start="14:00")),
        )
        self.assertEqual(r["status"], "invalid")
        self.run_plan(
            activity="swim",
            travel=10,
            prep=10,
            venue=dict(pool="open", pool_hours=dict(start="14:00", end="16:00")),
        )
        r = self.run_plan(venue=dict(pool_hours=dict(end="15:40")))
        self.assertEqual(r["status"], "ok", r)
        self.assertEqual(
            self.ctx["current"]["facts"]["pool_hours"], dict(start="14:00", end="15:40")
        )

    def test_one_turn_plan_and_restoration_are_different(self):
        self.ctx = context.workspace("low", now="09:00")
        self.ctx["settings"]["online"] = True
        t = self.send(
            "这次别用预测，下午排读书",
            call(
                PLAN,
                action="create",
                activity="read",
                day="today",
                start="14:00",
                end="15:00",
                evidence="这次别用预测，下午排读书",
            ),
            "好。",
        )
        p = self.ctx["current"]
        self.assertEqual(p["forecast_status"], "off")
        self.assertFalse(set(p["facts"]) & {"skip_forecast", "forecast_use"})
        self.assertEqual(self.run_plan(end="15:10")["status"], "needs_tool")
        self.send("查一下今天精力", call("forecast_energy", target_day="today"), "有结果了。")
        self.assertTrue(self.run_plan(end="15:10")["forecast_used"])
        self.assertFalse(self.run_plan(forecast_use="omit_turn", buffer=4)["forecast_used"])
        self.assertTrue(self.run_plan(buffer=6)["forecast_used"])
        self.assertFalse(self.run_plan(forecast_use="omit_plan", buffer=10)["forecast_used"])
        self.assertFalse(self.run_plan(buffer=5)["forecast_used"])
        self.assertTrue(self.run_plan(forecast_use="restore")["forecast_used"])
        self.assertNotIn("forecast_use", self.ctx["current"]["facts"])
        self.assertEqual(t["trace"][0]["status"], "ok")

    def test_same_batch_refusal_has_priority_over_fetch_and_cache(self):
        self.ctx = context.workspace("low", now="09:00")
        self.ctx["settings"].update(online=True, source="live")
        self.bot.weather_request = lambda _: self.fail("weather requested despite opt-out")
        text = "这个安排不必考虑天空的情况，也不用根据体力来决定。"
        row = self.send(
            text,
            [
                call("get_weather", city="上海", day="today", start="15:00", end="16:00"),
                call("forecast_energy", target_day="today"),
                call(
                    PLAN,
                    action="create",
                    day="today",
                    start="15:00",
                    end="16:00",
                    activity="walk",
                    alternative="read",
                    forecast_use="omit_turn",
                    weather_use="omit_plan",
                    evidence=text,
                ),
            ],
            "好了。",
        )
        self.assertEqual([r["status"] for r in row["trace"]], ["off", "off", "ok"])
        self.assertIsNone(self.ctx["forecast"])
        self.assertIsNone(self.ctx["current"]["weather"])
        self.assertEqual(self.ctx["current"]["facts"]["weather_use"], "omit_plan")
        self.assertEqual(
            [x["tool"] for x in self.run_plan(buffer=3)["required"]],
            ["forecast_energy"],
        )
        self.assertEqual(len(self.run_plan(weather_use="restore")["required"]), 2)
        self.ctx["settings"]["source"] = "off"
        self.assertEqual(len(self.run_plan(weather_use="restore")["required"]), 1)

    def test_form_temporary_does_not_become_plan_restriction(self):
        self.op(
            "arrange",
            values=dict(
                activity="read",
                day="today",
                start="15:00",
                end="16:00",
                skip_forecast=True,
                skip_weather=True,
            ),
        )
        plan = self.view["current"]
        self.assertFalse(
            set(plan["facts"]) & {"skip_forecast", "forecast_use", "skip_weather", "weather_use"}
        )
        self.assertEqual(plan["forecast_status"], "off")
        self.op("variant", values=dict(base_id=plan["id"], preference="short"))
        self.assertEqual(self.view["current"]["forecast_status"], "incomplete")

    def test_list_replacement_and_activity_scope_survive_change(self):
        self.run_plan(activity="review", avoid=["chat", "music"], no_backup=True, exclusive=True)
        self.run_plan(activity="read", avoid=["music"])
        facts = self.ctx["current"]["facts"]
        self.assertEqual(facts["avoid"], ["music"])
        self.assertTrue(facts["no_backup"])
        self.assertTrue(facts["exclusive"])
        self.run_plan(restore=["music"])
        self.assertNotIn("avoid", self.ctx["current"]["facts"])

    def test_refresh_uses_canonical_form_even_for_empty_task(self):
        p = self.op(
            "arrange",
            values=dict(
                day="tomorrow",
                start="14:00",
                end="16:00",
                activity="read",
                agenda=dict(blocks=[dict(name="组会", start="15:20", end="15:40")]),
            ),
        )["current"]
        day = self.view["day"]
        d = self.op(
            "draft",
            action="form",
            version="d0",
            day=day,
            values=dict(q2=2, q3=3, q4=2, q5=2, q6_6=3, q6_7=2),
        )["drafts"][day]
        view = self.op(
            "save",
            confirmed=True,
            day=day,
            version=d["version"],
            update=True,
            base_id=p["id"],
        )
        self.assertIsNotNone(view["current"], view["notice"])
        self.assertTrue(view["current"]["forecast_used"])
        self.assertEqual(
            view["current"]["facts"]["agenda"]["blocks"], p["facts"]["agenda"]["blocks"]
        )

    def test_error_paths_offer_the_valid_shape(self):
        reply = self.run_plan(route={"legs": {"outbound": -1}})
        self.assertIn("route.legs.outbound", reply["error"])
        self.assertIn("720", reply["error"])
        self.assertFalse(reply["changed"])
        self.assertIsNone(self.ctx["current"])

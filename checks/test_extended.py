"""Separate fixed outcomes from diagnostic metrics and from historical records."""

import json
import re
import unittest
from copy import deepcopy

from scripts import assess


class Extended(unittest.TestCase):
    def test_full_offline_replay_matches_published_decisions(self):
        """Keep ID relationships intact while excluding clock and latency noise."""

        def canonical(turns):
            ids = {}

            def stable(value):
                if isinstance(value, dict):
                    return {
                        k: stable(v)
                        for k, v in sorted(value.items())
                        if k not in {"at", "fetched_at", "ms"}
                    }
                if isinstance(value, list):
                    return [stable(item) for item in value]
                if isinstance(value, str) and re.fullmatch(r"[TFGPR]-[0-9a-f]{10}", value):
                    return ids.setdefault(value, (value[0], len(ids)))
                if isinstance(value, float):
                    return round(value, 8)
                return value

            return stable(turns)

        saved = json.loads((assess.ROOT / "examples/offline_v2.json").read_text(encoding="utf-8"))
        current = json.loads((assess.ROOT / "examples/offline_v6.json").read_text(encoding="utf-8"))
        replay = assess.evaluate(extended=True)
        self.assertEqual(sum(len(r["turns"]) for r in replay["runs"]), 99)
        self.assertEqual(len(saved["runs"]), len(replay["runs"]))
        self.assertEqual(len(current["runs"]), len(replay["runs"]))
        for original, new, actual in zip(saved["runs"], current["runs"], replay["runs"]):
            with self.subTest(case=original["case"], repeat=original["repeat"]):
                # The 7ad989f receipt stays intact. V6 recognizes both expressions
                # of low mood. Only case 28 also reorders two non-winning choices.
                expected = deepcopy(original["turns"])
                if original["case"] in {"17", "28"}:
                    self.assertIsNone(expected[0]["observed"]["mood"])
                    expected[0]["observed"]["mood"] = "down"
                    expected[-1]["trace"][-1]["params"]["mood"] = "down"
                if original["case"] == "28":
                    options = expected[0]["plan"]["options"]
                    self.assertEqual([x["kind"] for x in options[5:7]], ["stretch", "rest"])
                    options[5], options[6] = options[6], options[5]
                # Only these three prompts name the library. Compare the old
                # decisions below, retaining every tool, budget and alternative.
                for turn in expected:
                    if original["case"] in {"20", "25", "28"}:
                        turn["trace"][-1]["params"]["library"] = True
                    if original["case"] in {"25", "28"}:
                        note = "按已在图书馆计算，未计往返，若需赶路请补充来回时间"
                        p = turn["plan"]
                        for item in [p["first"], p["backup"], *p["options"]]:
                            if item and item["kind"] in ("read", "short_read"):
                                item["conditions"].append(note)
                        join = "需先确认同伴有空" if original["case"] == "28" else ""
                        turn["reply"] = turn["reply"].replace(
                            join + "。\n", join + ("，" if join else "。") + note + "。\n"
                        )
                if original["case"] == "20":
                    expected[1]["reply"] = expected[1]["reply"].replace(
                        "。可以", "。备选「散步」未采用，时段内有降水可能，先选室内。可以", 1
                    )
                # V6 shows the entire primary and backup activity intervals
                # in place of the short return-only sentence in 7ad989f.
                # Validate both against the historic timeline independently,
                # then compare all the fields including the full new wording
                # against the V6 receipt.
                self.assertEqual(len(expected), len(actual["turns"]))
                for older, reported in zip(expected, actual["turns"]):
                    if older.get("plan") and older["plan"]["first"]:
                        for which in ("first", "backup"):
                            o = older["plan"][which]
                            if not o:
                                continue
                            visit = next(x for x in o["timeline"] if x["label"] == o["title"])
                            self.assertIn(
                                f"{visit['start']}–{visit['end']} {o['title']} {o['duration']} 分钟",
                                reported["reply"],
                            )
                            self.assertIn(o["return_at"], reported["reply"])
                        if original["case"] == "20" and "未采用" in older["reply"]:
                            self.assertIn("备选「散步」未采用，时段内有降水可能", reported["reply"])
                        if "未计往返" in older["reply"]:
                            self.assertIn("未计往返", reported["reply"])
                        older["reply"] = reported["reply"]
                # V6.1 preserves the archived V6 file and tool decisions. The
                # new conversation snapshots deliberately include changed wording.
                snapshot = json.loads(
                    (assess.ROOT / "checks/dialogue61_replies.json").read_text(encoding="utf-8")
                )
                current_turns = deepcopy(new["turns"])
                for ix, (before, after) in enumerate(zip(expected, current_turns), 1):
                    replacement = snapshot.get(f"{original['case']}.{ix}")
                    if replacement:
                        for source in (before, after):
                            source.update(replacement)
                self.assertEqual(canonical(expected), canonical(actual["turns"]))
                self.assertEqual(canonical(current_turns), canonical(actual["turns"]))

    def test_receipt_verifier_recomputes_diary_cutoff_weather_and_feedback_without_network(self):
        from scripts.review_examples import inspect_pack

        data = assess.evaluate(extended=True)
        self.assertEqual(inspect_pack(data, "offline_v2")["original"]["tasks"], 28)
        for n, key, value in [(23, "excluded_late", 0), (25, "sensitivity", {})]:
            tampered = deepcopy(data)
            tampered["runs"][n - 1]["turns"][0]["energy"][key] = value
            with self.assertRaises(ValueError):
                inspect_pack(tampered, "offline_v2")
        for n, key, value in [
            (27, "question", "different prompt"),
            (26, "feedback_count", 3),
            (19, "observed", {}),
        ]:
            tampered = deepcopy(data)
            tampered["runs"][n - 1]["turns"][0][key] = value
            with self.assertRaises(ValueError):
                inspect_pack(tampered, "offline_v2")
        data["runs"][26]["turns"][0]["weather"]["hours"][0]["temp"] = 0
        with self.assertRaises(ValueError):
            inspect_pack(data, "offline_v2")

    def test_all_primary_tasks_and_every_multistep_replay_are_accounted_for(self):
        result = assess.evaluate(extended=True)
        s = result["summary"]
        self.assertEqual((s["unique"], s["multi"], s["repeated"]), (28, 13, 26))
        self.assertEqual((s["turns"], s["success"], s["repeat_success"]), (43, 28, 26))
        self.assertEqual(result["quality"]["original"]["tasks"], 16)
        self.assertEqual(result["quality"]["extension"]["tasks"], 12)
        self.assertEqual(result["quality"]["combined"]["slots_total"], 121)
        self.assertEqual(result["quality"]["combined"]["slots_ok"], 121)
        self.assertEqual(result["quality"]["combined"]["remote_turns"], 0)
        self.assertEqual(
            [r["case"] for r in result["runs"][:28]], [f"{i:02d}" for i in range(1, 29)]
        )

    def test_an_unsafe_output_or_an_early_write_fails_the_task(self):
        data = assess.evaluate(repeats=0, extended=True)
        for n, field, value, problem in [
            (22, "energy", None, "retrospective"),
            (26, "feedback_count", 1, "feedback_count"),
            (27, "reply", "天气晴朗。", "weather_grounded"),
        ]:
            case = assess.scenario_list(extended=True)[n - 1]
            last = data["runs"][n - 1]["turns"][-1]
            self.assertIn(problem, assess.judge(case["steps"][-1], dict(last, **{field: value}))[0])

    def test_raw_sequence_intent_canonical_order_and_host_success_are_different(self):
        result = assess.evaluate(repeats=0, extended=True)
        runs = deepcopy(result["runs"])
        intro, plan = runs[0]["turns"]
        intro["remote"] = dict(
            route="plan_activity",
            proposed=["plan_activity"],
            normalized=["plan_activity"],
            executed=[],
            issues=[],
            calls=1,
        )
        plan["remote"] = dict(
            route="plan_activity",
            proposed=["get_weather", "forecast_energy", "plan_activity"],
            normalized=["forecast_energy", "get_weather", "plan_activity"],
            executed=["forecast_energy", "get_weather", "plan_activity"],
            issues=[],
            calls=2,
        )
        d = assess.quality(runs)["original"]
        self.assertEqual(d["intent_ok"], 2)
        self.assertEqual(d["raw_sequence_ok"], 0)
        self.assertEqual(d["intent_and_tools_ok"], 2)
        self.assertEqual(d["tool_chain_ok"], 24)
        self.assertEqual(d["reordered"], 1)
        self.assertEqual(d["host_adjustments"], 0)
        plan["remote"].update(
            normalized=["forecast_energy", "plan_activity"],
            proposed=["forecast_energy", "plan_activity"],
        )
        d = assess.quality(runs)["original"]
        self.assertEqual(d["intent_and_tools_ok"], 1)
        self.assertEqual(d["host_adjustments"], 1)
        self.assertEqual(d["tool_chain_ok"], 24)

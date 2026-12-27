"""Planning properties independent of any particular language model response."""

import random
import unittest

from campuspause.clock import clock, minutes
from campuspause.planning import ACTIVITIES, plan


class PlannerProperties(unittest.TestCase):
    def test_time_and_priority_grid(self):
        rng = random.Random(409)
        for i in range(2400):
            a = rng.randrange(0, 23 * 60)
            b = rng.randint(a + 1, min(1439, a + 240))
            wet = rng.choice([None, False, True])
            args = dict(
                activity=rng.choice(ACTIVITIES),
                start=clock(a),
                end=clock(b),
                place=rng.choice(["inside", "any", "outside", "outside_only"]),
                company=rng.choice(["solo", "together", "any"]),
                buffer=rng.randrange(0, 40),
                pool=rng.choice(["closed", "unknown", "open"]),
            )
            if i % 2:
                args.update(travel=rng.randrange(40), prep=rng.randrange(40))
            if i % 3 == 0:
                args["duration"] = rng.randint(1, 120)
            w = {"wet": wet}
            high = plan(args, {"short_first": True}, w)
            low = plan(args, {"short_first": False}, w)

            def get(p):
                return [o["kind"] for o in p["options"]]

            self.assertCountEqual(get(high), get(low))
            self.assertEqual(get(low), get(plan(args, None, w)))
            self.assertEqual(
                get(plan(dict(args, feeling="good"), {"short_first": True}, w)),
                get(low),
            )
            self.assertFalse(low["changed_by_model"])
            for o in high["options"]:
                self.assertLessEqual(minutes(o["return_at"]) + args["buffer"], b)
                self.assertEqual(minutes(o["return_at"]), a + o["total"])
                self.assertEqual(sum(v["minutes"] for v in o["timeline"]), o["total"])
                self.assertEqual(o["total"], o["prep"] + o["travel"] + o["duration"])
                self.assertFalse(
                    o["outside"] and (wet is not False or args["place"] == "inside")
                )
                self.assertFalse(not o["outside"] and args["place"] == "outside_only")
                self.assertFalse(o["group"] and args["company"] == "solo")
                self.assertFalse(o["kind"] == "swim" and args["pool"] == "closed")

    def test_random_timeline_uses_each_minute_at_most_once(self):
        from random import Random

        from campuspause.clock import clock, minutes
        from campuspause.planning import plan

        rng = Random(42)
        for i in range(1200):
            begin = 600
            end = begin + rng.randrange(45, 210)
            events = []
            for _ in range(rng.randrange(1, 6)):
                start = rng.randrange(begin, end)
                events.append(
                    dict(
                        name="组会",
                        start=clock(start),
                        end=clock(start + rng.randrange(1, 65)),
                    )
                )
            facts = dict(
                start=clock(begin),
                end=clock(end),
                activity="walk",
                alternative="read",
                buffer=rng.randrange(0, 20),
                agenda=dict(
                    blocks=events,
                    after=bool(i % 2),
                    task=dict(
                        name="写报告", duration=rng.randrange(1, 45), before=bool(i % 3)
                    ),
                ),
            )
            p = plan(facts, None, dict(wet=False))
            a = p["agenda"]
            cursor = begin
            for seg in a["segments"]:
                self.assertEqual(minutes(seg["start"]), cursor)
                cursor += seg["minutes"]
                self.assertEqual(minutes(seg["end"]), cursor)
            self.assertEqual(cursor, end)
            if a["issue"]:
                self.assertFalse(p["options"])
            for o in p["options"]:
                start = minutes(o["timeline"][0]["start"])
                back = minutes(o["return_at"])
                self.assertLessEqual(back + facts["buffer"], end)
                self.assertEqual(back - start, o["total"])
                self.assertGreaterEqual(start, minutes(a["task"]["end"]))
                for b in events:
                    self.assertTrue(
                        back <= minutes(b["start"]) or start >= minutes(b["end"])
                    )

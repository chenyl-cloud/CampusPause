"""Planning properties independent of any particular language model response."""

import random
import unittest

from campuspause.agent import Assistant, workspace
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
                get(plan(dict(args, feeling="good"), {"short_first": True}, w)), get(low)
            )
            self.assertFalse(low["changed_by_model"])
            for o in high["options"]:
                self.assertLessEqual(minutes(o["return_at"]) + args["buffer"], b)
                self.assertEqual(minutes(o["return_at"]), a + o["total"])
                self.assertEqual(sum(v["minutes"] for v in o["timeline"]), o["total"])
                self.assertEqual(o["total"], o["prep"] + o["travel"] + o["duration"])
                self.assertFalse(o["outside"] and (wet is not False or args["place"] == "inside"))
                self.assertFalse(not o["outside"] and args["place"] == "outside_only")
                self.assertFalse(o["group"] and args["company"] == "solo")
                self.assertFalse(o["kind"] == "swim" and args["pool"] == "closed")

    def test_personal_city_never_silently_replaced_by_a_default_in_weather_queries(self):
        c = workspace()
        b = Assistant()
        t = b.send(c, "我现在在泉州市，17:00 到 18:00 天气如何？")
        self.assertEqual(t["kind"], "clarify")
        self.assertFalse(t["trace"])
        self.assertNotIn("上海", t["reply"])
        t = b.send(c, "我在宿舍，17:00 到 19:00 想休息")
        self.assertEqual(t["kind"], "plan")

    def test_replanning_after_change_of_day_does_not_reuse_prior_slot_or_weather(self):
        c = workspace("low")
        a = Assistant()
        a.send(c, "今天 17:00 到 18:40 想游泳，泳池确认开放。")
        t = a.send(c, "明天想去散步")
        self.assertEqual(t["kind"], "clarify")
        self.assertFalse(t["trace"])
        r = a.send(c, "跟刚才一样，15:00 到 16:00。")
        self.assertEqual(r["plan"]["day"], "2026-12-25")
        self.assertNotIn("pool", c["facts"])
        self.assertIsNone(r["energy"])

    def test_duration_only_facts_require_an_activity_and_new_priority_is_honored(self):
        c = workspace()
        b = Assistant()
        p = b.send(c, "17:00 到 18:00，想在校园走走。")
        self.assertEqual(p["plan"]["first"]["kind"], "long_walk")
        p = b.send(c, "我想改成整理笔记，留10分钟。")
        self.assertEqual(p["plan"]["first"]["kind"], "review")
        self.assertEqual(p["plan"]["buffer"], 10)
        self.assertEqual(p["plan"]["first"]["return_at"], "17:10")
        p = b.send(c, "别给我推荐整理笔记，去听歌。")
        self.assertEqual(p["plan"]["first"]["kind"], "music")
        self.assertNotIn("review", [o["kind"] for o in p["plan"]["options"]])

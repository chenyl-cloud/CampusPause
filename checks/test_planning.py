import unittest


class Schedule(unittest.TestCase):
    def test_time_arithmetic_for_pool_includes_changing_and_return_journey(self):
        from campuspause.planning import plan

        args = dict(
            activity="swim",
            start="17:00",
            end="18:40",
            travel=20,
            prep=30,
            duration=40,
            pool="open",
        )
        ok = plan(args, None, {"wet": False})
        self.assertEqual(ok["available"], 100)
        self.assertEqual(ok["first"]["kind"], "swim")
        self.assertEqual(ok["first"]["return_at"], "18:30")
        self.assertEqual(ok["first"]["spare"], 10)
        self.assertEqual(sum(v["minutes"] for v in ok["first"]["timeline"]), 90)
        no = plan(dict(args, end="18:20"), None, {"wet": False})
        self.assertEqual(no["excluded"][0]["shortage"], 10)
        self.assertEqual(no["first"]["kind"], "long_walk")
        self.assertEqual(no["first"]["return_at"], "17:30")
        self.assertEqual(no["backup"]["return_at"], "17:20")
        self.assertEqual(
            plan(dict(args, buffer=10), None, {"wet": False})["first"]["spare"], 0
        )

    def test_real_prediction_only_reorders_equivalent_choices_and_respects_preference(
        self,
    ):
        from datetime import date, timedelta

        from campuspause.planning import plan
        from campuspause.runtime import forecast

        day = date(2026, 12, 24)
        diary = [
            dict(
                day=str(day - timedelta(days=1)), q4=2, q2=3, q3=2, q5=1, q6_6=3, q6_7=2
            )
        ]
        energy = forecast(diary, str(day))
        self.assertAlmostEqual(energy["probability"], 0.4424614486)
        regular = forecast([dict(diary[0], q5=4)], str(day))
        self.assertAlmostEqual(regular["probability"], 0.3535572484)
        a = dict(activity="walk", start="17:00", end="18:00")

        def first(e, **kw):
            return plan(dict(a, **kw), e, {"wet": False})

        self.assertEqual(first(None)["first"]["kind"], "long_walk")
        self.assertEqual(first(regular)["first"]["kind"], "long_walk")
        short = first(energy)
        self.assertTrue(short["changed_by_model"])
        self.assertEqual(short["first"]["kind"], "short_walk")
        self.assertEqual(first(energy, preference="long")["first"]["kind"], "long_walk")
        self.assertEqual(first(energy, feeling="good")["first"]["kind"], "long_walk")
        self.assertEqual(first(None, feeling="tired")["first"]["kind"], "short_walk")
        self.assertEqual(
            first(energy, activity="swim", end="20:00", pool="open")["first"]["kind"],
            "swim",
        )
        self.assertEqual(
            first(energy, activity="swim", end="20:00", pool="open")["backup"]["kind"],
            "short_walk",
        )

    def test_restrictions_unknowns_and_no_feasible_plans(self):
        from campuspause.planning import plan

        def run(wet=None, **args):
            return plan(
                dict({"activity": "walk", "start": "16:00", "end": "18:00"}, **args),
                None,
                {"wet": wet},
            )

        self.assertNotIn(
            "long_walk", [o["kind"] for o in run(False, avoid=["walk"])["options"]]
        )
        for w in (True, None):
            answer = run(w)
            self.assertFalse(answer["first"]["outside"])
            self.assertFalse(answer["backup"]["outside"])
        self.assertTrue(run(False, activity="swim")["first"]["conditions"])
        self.assertNotEqual(
            run(False, activity="swim", pool="closed")["first"]["kind"], "swim"
        )
        self.assertEqual(
            run(False, activity="study", duration=35)["first"]["duration"], 35
        )
        self.assertFalse(run(False, activity="chat", company="solo")["first"]["group"])
        self.assertIsNone(run(False, end="16:04")["first"])
        self.assertEqual(
            run(False, activity="rest", place="inside")["first"]["kind"], "rest"
        )
        with self.assertRaises(ValueError):
            run(False, end="15:50")
        with self.assertRaises(ValueError):
            run(False, travel=-1)

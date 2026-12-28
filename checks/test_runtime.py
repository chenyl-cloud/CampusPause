import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from campuspause import runtime

DAY = "2022-03-20"
LAST = dict(day="2022-03-19", q4=3, q2=4, q6_7=2, q3=3, q5=3, q6_6=2)
SAMPLE = [dict(day="2022-03-16", q4=2), dict(day="2022-03-18", q4=4), LAST]


class Forecast(unittest.TestCase):
    def test_only_verified_full_and_explicit_off(self):
        self.assertAlmostEqual(
            runtime.forecast(SAMPLE, DAY)["probability"], 0.3604884293999359, places=6
        )
        for mode in ("auto", "light", None):
            with self.assertRaises(ValueError):
                runtime.forecast([], DAY, mode)
            with self.assertRaises(ValueError):
                runtime.load_network(mode)
        self.assertIsNone(runtime.forecast(SAMPLE, DAY, "off"))

    def test_online_backfill_and_strict_prospective_modes(self):
        # Online mode allows same-day backfill of yesterday and tags retrospective=True.
        online = runtime.forecast(SAMPLE, DAY, entered={LAST["day"]: DAY})
        self.assertIsNotNone(online)
        self.assertTrue(online["retrospective"])
        self.assertAlmostEqual(online["probability"], 0.3604884293999359, places=6)
        # Strict offline prospective mode still returns None on same-day backfill.
        self.assertIsNone(
            runtime.forecast(
                SAMPLE, DAY, entered={LAST["day"]: DAY}, allow_retrospective=False
            )
        )
        # Partial q3/q5 on target day (without q4) does not falsely trigger already_reviewed.
        self.assertEqual(
            runtime.eligibility(SAMPLE + [{"day": DAY, "q3": 2, "q5": 3}], DAY),
            "ok",
        )
        self.assertEqual(
            runtime.eligibility(SAMPLE + [{"day": DAY, "q4": 5}], DAY),
            "already_reviewed",
        )

    def test_eligibility_before_loading_weights(self):
        with TemporaryDirectory() as root:
            for key in ("q2", "q3", "q5", "q6_6", "q6_7"):
                partial = [{k: v for k, v in LAST.items() if k != key}]
                self.assertIsNone(runtime.forecast(partial, DAY, folder=Path(root)))
            self.assertIsNone(runtime.forecast(SAMPLE[:-1], DAY))
            self.assertIsNone(runtime.forecast(SAMPLE + [{"day": DAY, "q4": 5}], DAY))
        for invalid in ({"q4": True}, {"q4": 0}, {"q4": 3, "pid": "stranger"}, {}):
            with self.assertRaises(ValueError):
                runtime.forecast([dict(invalid, day="2022-03-19")], DAY)

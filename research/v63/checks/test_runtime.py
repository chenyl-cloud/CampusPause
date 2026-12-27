"""Frozen forecasts on synthetic, public diary inputs."""

import unittest

SAMPLE = [
    {"day": "2022-03-16", "q4": 2},
    {"day": "2022-03-18", "q4": 4},
    {"day": "2022-03-19", "q4": 3, "q2": 4, "q6_7": 2, "q3": 3, "q5": 3, "q6_6": 2},
]


class Forecast(unittest.TestCase):
    def test_cpu_only_runtime_reproduces_the_two_torch_reference_probabilities(self):
        from campuspause.runtime import forecast

        for version, expected in [("light", 0.3507952522348246), ("full", 0.3604884293999359)]:
            value = forecast(SAMPLE, "2022-03-20", version)
            self.assertAlmostEqual(value["probability"], expected, places=6)
            self.assertEqual(value["observations"], 2)
            self.assertEqual(value["mode"], version)
            self.assertFalse(value["short_first"])

    def test_missing_yesterday_and_explicit_refusal_have_no_score(self):
        from campuspause.runtime import forecast

        self.assertIsNone(forecast(SAMPLE[:-1], "2022-03-20", "full"))
        self.assertIsNone(forecast(SAMPLE, "2022-03-20", "off"))
        last = [{"day": "2022-03-19", "q4": 2}]
        light = forecast(last, "2022-03-20")
        simple = forecast(last + [{"day": "2022-03-20", "q4": 5}], "2022-03-20", "full")
        self.assertEqual(simple["mode"], "light")
        self.assertEqual(simple["probability"], light["probability"])
        self.assertTrue(simple["fallback"])
        for invalid in ({"q4": True}, {"q4": 0}, {"q4": 3, "pid": "stranger"}):
            with self.assertRaises(ValueError):
                forecast([dict(invalid, day="2022-03-19")], "2022-03-20")

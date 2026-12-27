"""The pre-release scoring route is rehearsed only with generated records."""

import unittest
from unittest.mock import patch


class FinalScoring(unittest.TestCase):
    def test_synthetic_entry_never_opens_cohort_or_contacts_upstream(self):
        from energy.v6.rehearsal import rehearsal

        with (
            patch("energy.source._request", side_effect=AssertionError("network")),
            patch("energy.source.verify_dev", side_effect=AssertionError("actual surveys")),
        ):
            result = rehearsal()
        self.assertEqual(result["input"], "synthetic")
        self.assertEqual(result["people"], 4)
        self.assertEqual(result["paired_days"], 4 * 34)
        self.assertEqual(result["onsets"], 4 * 8)
        self.assertEqual(result["models"], ["constant", "rule28", "light", "full"])
        self.assertTrue(result["future_rows_ignored"])
        self.assertEqual(result["threshold"], 0.40)
        self.assertNotIn("accuracy", str(result))

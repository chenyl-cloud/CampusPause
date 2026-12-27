"""Check transitions and actual portable fallback paths, using invented data only."""

from datetime import date, timedelta
import unittest

import numpy as np
import pandas as pd


class Audits(unittest.TestCase):
    def test_threshold_movements_are_paired_and_use_the_same_target(self):
        from energy.v6.audit import movement

        y = np.array([1, 1, 1, 1, 0, 0])
        onset = np.array([True, True, True, False, False, False])
        a = np.array([0.5, 0.3, 0.1, 0.6, 0.2, 0.9])
        b = np.array([0.3, 0.4, 0.2, 0.5, 0.8, 0.2])
        row = movement(y, onset, a, b)
        self.assertEqual(row["gained"], 1)
        self.assertEqual(row["lost"], 1)
        self.assertEqual(row["still_missed"], 1)
        self.assertEqual(row["other_gained"], 0)
        self.assertEqual(row["new_fp"], 1)
        self.assertEqual(row["old_fp_removed"], 1)
        self.assertEqual(row["below_0_40_within_0_03"], 0)
        with self.assertRaises(ValueError):
            movement(y, onset, a, b[:3])
        with self.assertRaises(ValueError):
            movement(y, np.ones(6, bool), a, b)

    def test_sparse_histories_are_compared_to_single_entry_and_complete_diaries(self):
        from energy.v6.audit import simulate

        days = pd.DataFrame(
            [
                dict(
                    pid="test",
                    day=pd.Timestamp(date(2022, 3, 1) + timedelta(days=j)),
                    q4=2,
                    q2=4,
                    q3=5,
                    q5=4,
                    q6_6=6,
                    q6_7=1,
                )
                for j in (1, 3, 4, 5)
            ]
        )
        keys = days[["pid", "day"]].copy()
        keys["day"] += pd.Timedelta(days=1)
        r = simulate(days, keys)
        self.assertEqual(r["rows"], 4)
        self.assertEqual(r["all_light_to_full"], 4)
        self.assertEqual(r["only_latest_full"], 4)
        self.assertEqual(r["missing_yesterday"], 4)
        self.assertEqual(r["sparse_prior"], 3)
        self.assertEqual(r["gaps"], 4)
        self.assertEqual(r["max_abs"], 0.0)

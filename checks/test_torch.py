import importlib.util
import unittest

from campuspause.runtime import forecast
from checks.test_runtime import DAY, SAMPLE


@unittest.skipUnless(importlib.util.find_spec("torch"), "optional Torch backend")
class TorchParity(unittest.TestCase):
    def test_frozen_f6(self):
        for score in range(1, 6):
            rows = [*SAMPLE[:-1], dict(SAMPLE[-1], q5=score)]
            a = forecast(rows, DAY)
            b = forecast(rows, DAY, backend="torch")
            self.assertAlmostEqual(a["probability"], b["probability"], places=6)
            self.assertEqual(a["short_first"], b["short_first"])
        self.assertIsNone(forecast(SAMPLE[:-1], DAY, backend="torch"))

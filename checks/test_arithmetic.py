"""Structured replay. No language model, Q1 weights, or old routing at runtime."""

import hashlib
import json
import unittest

from campuspause.planning import plan
from campuspause.runtime import ROOT


def pin(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def load(path):
    return json.loads((ROOT / path).read_bytes())


class Solver(unittest.TestCase):
    def test_public_inputs_and_preexisting_time_constraints(self):
        entries = load("checks/calculations.json")
        sources = {
            "v61": load("scripts/v61/sealed.json")["cases"],
            "extended": load("checks/scenarios.json") + load("checks/extension.json"),
            **{
                k: load(f"checks/challenges/{k}_inputs.json")["cases"]
                for k in ("blind", "fresh")
            },
        }
        self.assertEqual(list(map(len, sources.values())), [12, 28, 24, 18])
        self.assertEqual(len(entries), 82)
        total = 0
        for tag, group in sources.items():
            for task in group:
                key = tag + "/" + task.get("case", task.get("id"))
                with self.subTest(key=key):
                    record = entries[key]
                    self.assertEqual(pin(task), record["input_sha256"])
                    for sample in record["examples"]:
                        self.assertEqual(pin(plan(*sample["args"])), sample["expected"])
                        total += 1
        self.assertGreater(total, 70)

"""Fixed demo records are examples, never new evaluation items."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.dialogue_demo import run, verify


class Demo(unittest.TestCase):
    def test_generated_diary_and_preference(self):
        def unexpected(url):
            self.fail("Unexpected network call")

        data = run(weather_request=unexpected)
        self.assertEqual(data["request"], "offline")
        self.assertTrue(data["verified"])
        self.assertNotIn("remote", data["turns"][0])
        for mutate in (
            lambda r: r.update(reply=r["reply"].replace("还剩 40", "还剩 90")),
            lambda r: r.update(reply=r["reply"].replace("含往返共 20", "含往返共 80")),
            lambda r: r["trace"][0]["params"].update(day="wrong"),
            lambda r: r["trace"][1]["params"].update(end="18:05"),
            lambda r: r["trace"][2]["params"].update(buffer=48),
            lambda r: r["plan"]["backup"].update(travel=8, prep=2),
            lambda r: r["weather"].update(start="13:00"),
        ):
            changed = deepcopy(data)
            mutate(changed["turns"][0])
            self.assertFalse(verify(changed))
        data["turns"][1]["plan"]["energy_id"] = "unlinked"
        self.assertFalse(verify(data))

    def test_committed_demo(self):
        data = json.loads(
            (Path(__file__).resolve().parents[1] / "results/v61/coordination.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertTrue(verify(data))
        self.assertEqual(data["request"], "live")
        for mutate in (
            lambda r: r["trace"][-1]["params"].update(energy_id="broken"),
            lambda r: r.update(reply=r["reply"].replace("10 分钟", "30 分钟")),
            lambda r: r["plan"]["backup"].update(total=71),
            lambda r: r["weather"]["hours"][0].update(time="15:00"),
            lambda r: r["remote"]["proposed"].insert(0, "forecast_energy"),
            lambda r: r["plan"]["first"]["timeline"][0].pop("label"),
        ):
            changed = deepcopy(data)
            mutate(changed["turns"][0])
            self.assertFalse(verify(changed))
        for key in ("first", "backup", "reply", "proposal"):
            changed = deepcopy(data)
            t = changed["turns"][0]
            if key == "reply":
                t["reply"] = t["reply"].replace("16:10", "16:50")
            elif key == "proposal":
                t["remote"]["proposed"] = ["plan_activity"]
            else:
                t["plan"][key]["return_at"] = "16:49"
            self.assertFalse(verify(changed), key)
        for r in data["turns"]:
            self.assertEqual(len(r["remote"]["durations_ms"]), r["remote"]["calls"])
            self.assertEqual(r["remote"]["executed"], [t["tool"] for t in r["trace"]])
            self.assertNotIn("diary", r)
            self.assertEqual(r["weather"]["hours"][0]["time"], "16:00")
            self.assertEqual(r["weather"]["hours"][0]["until"], "17:00")
            self.assertTrue(r["remote"]["compose"]["valid"])

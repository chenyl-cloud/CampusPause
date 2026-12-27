"""Isolated teaching view. Only two synthetic histories can enter this endpoint."""

from functools import lru_cache
import json

from .agent import workspace
from .planning import plan
from .runtime import ROOT, FIELDS, forecast, load_network, validate_diary


@lru_cache(maxsize=1)
def control_table():
    return json.loads((ROOT / "models/comparison/three_on_synthetic.json").read_bytes())


def compare(inputs):
    if not isinstance(inputs, dict) or set(inputs) - {"activity"} != {"profile", *FIELDS}:
        raise ValueError("请完整填入虚构的六项记录")
    activity = inputs.get("activity", "walk")
    if activity not in ("walk", "study", "read"):
        raise ValueError("对照仅支持散步、自习或阅读")
    profile = inputs["profile"]
    if profile not in ("low", "steady"):
        raise ValueError("只能使用固定示例")
    ctx = workspace(profile)
    day, rows = ctx["day"], ctx["diary"]
    yesterday = rows[0]
    yesterday.update({k: inputs[k] for k in FIELDS})
    validate_diary(rows)
    rate = load_network("light")[0]["preprocess"]["rate"]
    smooth = (sum(r["q4"] <= 2 for r in rows[:7]) + 3 * rate) / (len(rows[:7]) + 3)
    key = f"{profile}-{yesterday['q4']}-{yesterday['q2']}-{yesterday['q6_7']}"
    probabilities = dict(
        off=None,
        smooth=smooth,
        light=forecast(rows, day, "light")["probability"],
        three=control_table()["cases"][key],
        full=forecast(rows, day, "full")["probability"],
    )
    base = dict(start="17:00", end="18:00", activity=activity)
    result = {"q4": [r["q4"] for r in reversed(rows)]}
    for mode, p in probabilities.items():
        energy = dict(short_first=p >= 0.4, probability=p) if p is not None else None
        plans = {}
        for scenario in ("first", "override", "tired", "wet"):
            facts = base.copy()
            if scenario == "override":
                facts["feeling"] = "good"
            elif scenario == "tired":
                facts["feeling"] = "tired"
            sky = dict(wet=scenario == "wet") if activity == "walk" else None
            plans[scenario] = plan(facts, energy, sky)["first"]
        result[mode] = dict(
            p=round(p, 8) if p is not None else None,
            returns={s: r["return_at"] for s, r in plans.items()},
            **{s: r["kind"] for s, r in plans.items()},
        )
    return result

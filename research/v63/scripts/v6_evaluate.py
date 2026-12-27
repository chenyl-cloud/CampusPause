"""Re-run local synthetic tasks and isolate the forecast's effect on planning.

This script never configures a remote provider. Inputs, hard constraints and
weather stay fixed. The 28-day control is a direct smoothed proportion, not
the recalibrated fold predictions used for comparisons in the training study.
"""

import argparse
from datetime import timedelta
import hashlib
import json

from campuspause.planning import plan
from campuspause.runtime import ROOT, day_value, forecast, load_network
from checks.test_wording import FIXTURE, Wording
from . import assess
from .review_examples import inspect_pack

DEST = ROOT / "results/v6/agent.json"


def wording():
    data = (ROOT / "checks/wording.json").read_bytes().replace(b"\r\n", b"\n")
    cases = json.loads(data)
    if hashlib.sha256(data).hexdigest() != FIXTURE or len(cases) != 36:
        raise ValueError("Unexpected wording fixture")
    check = Wording()
    counts = {}
    for mode in ("off", "light", "full"):
        scores = counts[mode] = dict(A=0, B=0, C=0)
        for row in cases:
            try:
                check.run_case(row, mode)
            except AssertionError:
                continue
            scores[row["id"][0]] += 1
    return counts


def recent(ctx, target):
    # Match D-28 through D-1, even with calendar gaps and late entries.
    d = day_value(target)
    rows = [
        r
        for r in ctx["diary"]
        if d - timedelta(days=28) <= day_value(r["day"]) < d
        and ctx["entered"].get(r["day"], r["day"]) < target
    ]
    if not any(day_value(r["day"]) == d - timedelta(days=1) for r in rows):
        raise ValueError("Missing timely yesterday record")
    model, _, line = load_network("light")
    p = (sum(r["q4"] <= 2 for r in rows) + 3 * model["preprocess"]["rate"]) / (len(rows) + 3)
    return dict(short_first=p >= line, probability=p)


def role(runs):
    specs = {c["case"]: c for c in assess.scenario_list(True)}
    report = dict(
        plans=0,
        scored=0,
        can_change_first=0,
        can_change_either=0,
        rule_vs_off=dict(first=[], backup_only=[]),
        network_vs_off=dict(first=[], backup_only=[]),
        network_vs_rule=dict(first=[], backup_only=[]),
    )
    for run in runs:
        if run["repeat"]:
            continue
        ctx = assess.fixture(specs[run["case"]])
        for number, t in enumerate(run["turns"], 1):
            actual = t.get("plan")
            if actual is None:
                continue
            ref = f"{run['case']}.{number}"
            report["plans"] += 1
            facts, energy = t["trace"][-1]["params"], t["energy"]
            sky = t["weather"]
            off = plan(facts, None, sky)
            if energy is None or energy["retrospective"]:
                if any(actual[k] != off[k] for k in ("first", "backup")):
                    raise ValueError("Unavailable or retrospective prediction influenced a plan")
                continue
            report["scored"] += 1
            rule = plan(facts, recent(ctx, facts["day"]), sky)
            high = plan(facts, dict(short_first=True, probability=1.0), sky)
            report["can_change_first"] += int(high["first"] != off["first"])
            report["can_change_either"] += int(any(high[k] != off[k] for k in ("first", "backup")))
            for trial in (actual, high, rule):
                if sorted(trial["options"], key=lambda r: r["kind"]) != sorted(
                    off["options"], key=lambda r: r["kind"]
                ):
                    raise ValueError("The score changed feasibility, cost or timeline")
            for name, a, b in (
                ("rule_vs_off", rule, off),
                ("network_vs_off", actual, off),
                ("network_vs_rule", actual, rule),
            ):
                if a["first"] != b["first"]:
                    report[name]["first"].append(ref)
                elif a["backup"] != b["backup"]:
                    report[name]["backup_only"].append(ref)
    return report


def reading_grid():
    """Post-hoc sensitivity check. The 50 synthetic combinations have no true outcomes."""
    example = next(c for c in assess.scenario_list(True) if c["case"] == "25")
    facts = dict(activity="read", start="17:00", end="18:00", buffer=10)
    data = dict(examples=0, full_vs_rule=0, light_vs_rule=0, full_vs_light=0, case25=[])
    for profile in ("low", "steady"):
        ctx = assess.fixture(dict(example, profile=profile))
        day = ctx["day"]
        for body in range(1, 6):
            for mood in range(1, 6):
                ctx["diary"][0].update(q4=body, q5=mood)
                signals = {k: forecast(ctx["diary"], day, k) for k in ("light", "full")}
                signals["rule"] = recent(ctx, day)
                times = {k: plan(facts, s, None)["first"]["duration"] for k, s in signals.items()}
                data["examples"] += 1
                for a, b in (("full", "rule"), ("light", "rule"), ("full", "light")):
                    data[f"{a}_vs_{b}"] += int(times[a] != times[b])
                if profile == example["profile"] and body == example["yesterday"]["q4"]:
                    data["case25"].append(
                        dict(
                            q5=mood,
                            **{k + "_minutes": v for k, v in times.items()},
                            **{k + "_p": round(s["probability"], 6) for k, s in signals.items()},
                        )
                    )
    return data


def evaluate():
    result = assess.evaluate(extended=True)
    audit = inspect_pack(result, "offline_v6")
    summary = result["summary"]
    fixed = {
        k: summary[k]
        for k in (
            "unique",
            "multi",
            "turns",
            "success",
            "correct_tools",
            "repeated",
            "repeat_success",
            "failures",
        )
    }
    slots = result["quality"]["combined"]
    fixed.update(
        slots_ok=slots["slots_ok"],
        slots_total=slots["slots_total"],
        all_turns=sum(len(r["turns"]) for r in result["runs"]),
        remote_calls=audit["calls"],
    )
    effect = role(result["runs"])
    if len(effect["network_vs_off"]["first"]) != audit["model_effect"]["first_changed"]:
        raise ValueError("Model effect differs from the independent replay")
    return dict(fixed=fixed, wording=wording(), role=effect, diagnostic=reading_grid())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh the aggregate V6 receipt")
    args = parser.parse_args()
    data = evaluate()
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    print(payload, end="")
    if args.write:
        DEST.write_text(payload, encoding="utf-8")
    if json.loads(DEST.read_bytes()) != data:
        raise SystemExit("This replay differs from the V6 record.")


if __name__ == "__main__":
    main()

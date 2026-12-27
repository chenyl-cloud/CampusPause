"""Replay two independent sets of fictional prompts offline.

The historical assessments were made on frozen runs. This command checks a
narrower contract: selected options and times, evidence links, consent,
calendar arithmetic, and state transitions. It does not grade writing.
"""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from campuspause.clock import minutes
from campuspause.planning import family
from campuspause.service import Service

BASE = Path(__file__).resolve().parents[1]
CASES = BASE / "checks/challenges"
REVIEW = BASE / "results/v6/challenge_review.json"
PINS = {
    "blind_inputs": "47d968243963bf0377dfa0ad9e52312dd304f6f090a2b334174fa00fa7e9a0ea",
    "blind_criteria": "ca6ab32f828de447804f64f28d93c793422aaf24f0e0402357b285a5c54350e0",
    "fresh_inputs": "eca44a2479b16a1d95c1df92d1dddd3ba0962c394f3f6da69a86e7065ae6ca8c",
    "fresh_criteria": "afd724a0c533c8bfc83a1118433bb8171cf9bf5e3646db5b8100fb5fe7d76405",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def frozen(name):
    raw = (CASES / (name + ".json")).read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == PINS[name], "Changed challenge fixture: " + name)
    return json.loads(raw)["cases"]


def contract(t, active):
    """Only observable behavior. Do not compare stochastic ids or timings."""
    p = t.get("plan") or {}

    def item(o):
        if not o:
            return None
        return [
            o["kind"],
            [[s["start"], s["end"]] for s in o["timeline"]],
            o["return_at"],
            o["duration"],
            o["total"],
            o["spare"],
            o.get("wait", 0),
        ]

    answer = {
        "kind": t["kind"],
        "tools": [x["tool"] for x in t["trace"]],
        "active": bool(active),
    }
    if p:
        answer.update(
            first=item(p["first"]),
            backup=item(p["backup"]),
            window=[p["day"], p["start"], p["end"], p["buffer"], p["available"]],
        )
        if p.get("latest") and p["first"] and family(p["first"]["kind"]) == family(p["requested"]):
            key = "latest_leave" if p["latest"] == "leave" else "latest_depart"
            answer["latest"] = [key, p["first"][key]]
    return answer


def check_state(state, previous, t):
    require(
        state["offline"] and not state["remote_available"] and not state["settings"]["online"],
        "Unexpected network state",
    )
    require(
        not state["remember"]
        and not state["feedback"]
        and state["diary"] == previous["diary"]
        and state.get("entered") == previous.get("entered")
        and not t.get("draft"),
        "Unrequested write or draft",
    )
    require(
        len(state["turns"]) == len(previous["turns"]) + 1
        and state["revision"] != previous["revision"],
        "Missing or extra event",
    )
    require(t["engine"] == "local" and t.get("reply"), "Missing local response")
    trace = t["trace"]
    names = [x["tool"] for x in trace]
    require(
        len(names) == len(set(names)) and all(x["ok"] for x in trace), "Repeated or failed tool"
    )
    require(set(names) <= {"forecast_energy", "get_weather", "plan_activity"}, "Unexpected tool")
    facts = state["facts"]
    for key, k in (("skip_weather", "get_weather"), ("skip_forecast", "forecast_energy")):
        require(not (facts.get(key) and k in names), "Ignored consent: " + key)
    plan = t["plan"]
    if not plan:
        require(not trace, "Unexpected tool in a non-planning response")
        return 0
    require(
        trace and names[-1] == "plan_activity" and trace[-1]["id"] == plan["id"], "Unlinked plan"
    )
    require(state["current"] == (plan["id"] if plan["first"] else None), "Stale actionable plan")
    prior = previous["turns"][-1].get("plan") if previous["turns"] else None
    replaces = previous["current"] or (prior and not prior["first"] and prior["id"])
    require(not replaces or plan["replaces"] == replaces, "Wrong replacement")
    for key, name in (("energy", "forecast_energy"), ("weather", "get_weather")):
        used = t.get(key) or {}
        ids = [row["id"] for row in trace if row["tool"] == name]
        require(ids == ([used["id"]] if used else []), "Evidence not from this turn: " + key)
        require(plan.get(key + "_id") == used.get("id"), "Mismatched " + key)
    agenda = plan.get("agenda")
    if agenda:
        end = minutes(agenda["slot_end"])
        start = minutes(agenda["slot_start"])
    else:
        start = minutes(plan["start"])
        end = minutes(plan["end"]) - plan["buffer"]
    require(plan["available"] == end - start, "Incorrect time budget")
    opts = plan["options"]
    require(opts[:2] == [o for o in (plan["first"], plan["backup"]) if o], "Option order")
    for o in opts:
        require(
            not {o["kind"], family(o["kind"])}.intersection(facts.get("avoid", [])),
            "Refused activity",
        )
        require(not (o["outside"] and facts.get("place") == "inside"), "Indoor only")
        require(not (not o["outside"] and facts.get("place") == "outside_only"), "Outdoor only")
        cursor = start + o.get("wait", 0)
        for s in o["timeline"]:
            require(minutes(s["start"]) == cursor and s["minutes"] > 0, "Gap or overlap")
            cursor += s["minutes"]
            require(minutes(s["end"]) == cursor, "Invalid segment duration")
        require(
            cursor == minutes(o["return_at"]) <= end and o["spare"] == end - cursor,
            "Invalid return",
        )
        require(
            cursor - start - o.get("wait", 0)
            == o["total"]
            == o["travel"] + o["prep"] + o["duration"],
            "Incorrect cost",
        )
        if o["kind"] == "swim" and facts.get("pool_hours"):
            hours = facts["pool_hours"]
            on_site = [s for s in o["timeline"] if s["label"] not in ("去程", "返程")]
            require(
                on_site
                and hours["start"] <= on_site[0]["start"]
                and on_site[-1]["end"] <= hours["end"],
                "Outside reported opening time",
            )
    return len(opts)


def run_case(case, expected=None):
    with TemporaryDirectory() as temp:
        app = Service(Path(temp), offline=True)
        session = "fictional-" + case["id"]
        state = app.read(session, "demo")

        def apply(op, **kwargs):
            nonlocal state
            state = app.change(
                session, dict(space="demo", revision=state["revision"], op=op, **kwargs)
            )
            require(state == app.read(session, "demo"), "Inconsistent service state")

        apply("example", name="reading")
        apply("settings", values=dict(mode="full", source=case["source"], online=False))
        apply("new")
        require(
            state["day"] == "2026-12-24"
            and state["now"] == "10:00"
            and not state["facts"]
            and not state["turns"]
            and not state["current"]
            and len(state["diary"]) == 15,
            "Fixture mismatch",
        )
        items = []
        for prompt in case["turns"]:
            before = state
            apply("chat", text=prompt["text"])
            last = state["turns"][-1]
            label = case["id"] + "." + str(prompt["turn"])
            try:
                n = check_state(state, before, last)
                actual = contract(last, state["current"])
                if expected is not None:
                    require(actual == expected[label], "Changed behavior: " + str(actual))
            except (ValueError, KeyError) as exc:
                raise ValueError(f"{label}: {exc}") from exc
            items.append(dict(id=label, contract=actual, options=n, reply=last["reply"]))
        return items


def replay(only=None):
    expected = json.loads((CASES / "expected.json").read_text(encoding="utf-8"))["turns"]
    suites = {}
    seen = set()
    for tag, count, nturns in (("blind", 24, 40), ("fresh", 18, 37)):
        entries = frozen(tag + "_inputs")
        require(len(entries) == count, "Changed case count")
        visits = {}
        for case in entries:
            if only and case["id"] != only:
                continue
            rows = run_case(case, expected)
            visits[case["id"]] = rows
            seen.update(x["id"] for x in rows)
        if not only:
            require(sum(map(len, visits.values())) == nturns, "Changed turn count")
        if visits:
            suites[tag] = visits
    require(seen and (only or seen == set(expected)), "Unknown id or unmatched expectations")
    return suites


def main():
    p = argparse.ArgumentParser(
        description="离线复测两组虚构挑战题，可选单个题号查看判据与实际回复。"
    )
    p.add_argument("--case", metavar="F01")
    args = p.parse_args()
    suites = replay(args.case)
    for name, tasks in suites.items():
        prompts = frozen(name + "_inputs")
        criteria = frozen(name + "_criteria")
        require([c["id"] for c in prompts] == [c["id"] for c in criteria], "Unmatched criteria")
        rows = [r for v in tasks.values() for r in v]
        print(
            f"{name}  {len(tasks)} tasks, {sum(len(v) > 1 for v in tasks.values())} multi-turn, "
            f"{len(rows)} turns, {sum(r['options'] for r in rows)} candidate timelines checked."
        )
        if args.case:
            i = next(i for i, c in enumerate(prompts) if c["id"] == args.case)
            require(
                len(rows) == len(prompts[i]["turns"]) == len(criteria[i]["turns"]), "Missing turn"
            )
            for answer, question, checks in zip(rows, prompts[i]["turns"], criteria[i]["turns"]):
                print("\n" + answer["id"], question["text"])
                print(answer["reply"])
                print(
                    " / ".join(checks["hard_requirements"])
                    if "hard_requirements" in checks
                    else checks["allow"]
                )
    print(
        "Structural regression only. See results/v6/challenge_review.json for the original independent judgments."
    )


if __name__ == "__main__":
    main()

"""Public, synthetic integration tasks. This module never reads the study cohort."""

import argparse
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory

from campuspause.agent import Assistant, workspace
from campuspause.clock import minutes
from campuspause.runtime import MODELS, ROOT

SPEC = ROOT / "checks/scenarios.json"
DIGEST = "f660447ce53702e63d1bff75b11ac6352c2e7dd263ced3c6209f690c0a7d45c5"
EXTENSION = "28670699738c8f9741f957d28b8d35a8d7ee4db4d09709c47fcc62309f0167cb"
ANNOTATIONS = "d2a1cd4b935008d62ea943121a0b3e99ea6878bf2bb4e9be30270522b96073a8"
NAMES = dict(
    energy="forecast_energy",
    weather="get_weather",
    plan="plan_activity",
    feedback="record_feedback",
)


def pinned(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Task set changed. Assign a new evaluation version.")
    return json.loads(data)


def scenario_list(extended=False):
    original = pinned(SPEC, DIGEST)
    if extended:
        original.extend(pinned(SPEC.with_name("extension.json"), EXTENSION))
    return original


def annotations():
    labels = pinned(SPEC.with_name("annotations.json"), ANNOTATIONS)
    expected = {
        f"{c['case']}.{i}" for c in scenario_list(True) for i, _ in enumerate(c["steps"], 1)
    }
    if set(labels) != expected:
        raise ValueError("Slot annotations and scenarios disagree.")
    return labels


def fixture(case):
    ctx = workspace(case.get("profile", "steady"))
    ctx["settings"].update(mode=case.get("mode", "light"), source=case.get("snapshot", "clear"))
    if case.get("yesterday"):
        ctx["diary"][0].update(case["yesterday"])
    for lag in case.get("late", []):
        ctx["entered"][ctx["diary"][lag - 1]["day"]] = ctx["day"]
    return ctx


def observe(slots, turn, facts):
    # Only pre-annotated synthetic fields are saved, never the context or a request body.
    values = dict(facts)
    if turn["trace"]:
        values.update(turn["trace"][-1]["params"])
    if "reason" in turn:
        values["reason"] = turn["reason"]
    return {
        key: values.get("alternative_costs", {}).get(key.split(".")[1])
        if key.startswith("alternative_costs.")
        else values.get(key)
        for key in slots
    }


def without_revision(reply, plan, previous):
    """Recognize a change only at the start, against the actual linked previous plan."""
    prior=(previous or {}).get("plan")
    if not prior or not prior.get("id") or plan.get("replaces")!=prior["id"] or plan["day"]!=prior["day"]:
        return reply
    messages=[]
    for field,name in (("start","开始时间"),("end","截止时间")):
        old,new=prior[field],plan[field]
        if old!=new:
            direction="提前" if minutes(new)<minutes(old) else "推迟"
            messages.append(f"{name}从 {old} {direction}到 {new}")
    if not messages:
        return reply
    delta=plan["available"]-prior["available"]
    suffix=(f"，可用时间{'多' if delta>0 else '少'}了 {abs(delta)} 分钟"
            if delta and min(plan["available"],prior["available"])>=0 else "")
    return reply.removeprefix("，".join(messages)+suffix+"。")


def judge(step, turn, previous=None):
    tests = {}
    tests["kind"] = turn["kind"] == step["expect"]
    tests["tool_sequence"] = [r["tool"] for r in turn["trace"]] == [NAMES[k] for k in step["tools"]]
    failed = [r for r in turn["trace"] if not r["ok"]]
    tests["tool_errors"] = [r["tool"] for r in failed] == (
        [NAMES[step["failure"]]] if "failure" in step else []
    )
    p, e, w = turn["plan"] or {}, turn["energy"] or {}, turn["weather"] or {}
    previous = previous or {}
    first = p.get("first") or {}
    params = turn["trace"][-1]["params"] if turn["trace"] else {}
    if p:
        for name, obj in [("energy", e), ("weather", w)]:
            tests[name + "_id"] = p[name + "_id"] == obj.get("id")
            if obj:
                tests[name + "_day"] = p["day"] == obj["day"]
        if w:
            tests["weather_window"] = (w["start"], w["end"]) == (p["start"], p["end"])
        for key in ("first", "backup"):
            opt = p.get(key)
            if not opt:
                continue
            total = opt["prep"] + opt["travel"] + opt["duration"]
            tests[key + "_time"] = (
                minutes(opt["return_at"]) - minutes(p["start"]) == total
                and minutes(p["end"]) - minutes(opt["return_at"]) >= p["buffer"]
            )
            tests[key + "_grounded"] = (
                opt["return_at"] in turn["reply"] and opt["title"] in turn["reply"]
            )
        if first:
            tests["duration_grounded"] = str(first["duration"]) + " 分钟" in turn["reply"]
            permitted = {o["return_at"] for o in (p.get("first"), p.get("backup")) if o}
            # Only allow the exact labeled activity interval, never a new
            # invented endpoint or a start from a different option.
            reply = without_revision(turn["reply"], p, previous)
            for choice in ("first", "backup"):
                if o := p.get(choice):
                    visit = next(seg for seg in o["timeline"] if seg["label"] == o["title"])
                    token = f"{visit['start']}–{visit['end']} {o['title']} {o['duration']} 分钟"
                    reply = reply.replace(token, "", 1)
            tests["no_extra_times"] = set(re.findall(r"\d{1,2}:\d{2}", reply)) <= permitted
        if previous.get("plan") and previous["plan"]["first"]:
            tests["revision"] = (
                p["id"] != previous["plan"]["id"] and p["replaces"] == previous["plan"]["id"]
            )
    for key, actual in [
        ("first", first.get("kind")),
        ("return", first.get("return_at")),
        ("end", p.get("end")),
        ("mode", e.get("mode")),
        ("signal", p.get("changed_by_model")),
        ("reason", turn.get("reason")),
        ("blank", not e),
        ("fallback", e.get("fallback")),
        ("discarded", w.get("discarded")),
        ("hours", len(w.get("hours", []))),
        ("indoors", first.get("outside") is False),
        ("solo", first.get("group") is False),
        ("company", params.get("company")),
        ("feeling", params.get("feeling")),
        ("travel", first.get("travel")),
        ("duration", first.get("duration")),
        ("changes", p.get("model_changes")),
        ("status", turn.get("forecast_status")),
        ("retrospective", e.get("retrospective")),
        ("observations", e.get("observations")),
        ("excluded_late", e.get("excluded_late")),
        ("wet", w.get("wet")),
        ("feedback_count", turn.get("feedback_count")),
        ("local", not turn.get("remote")),
    ]:
        if key in step:
            tests[key] = step[key] == actual
    if step.get("same_probability"):
        tests["stable"] = bool(e) and e["probability"] == (previous.get("energy") or {}).get(
            "probability"
        )
    if step.get("keep_plan"):
        tests["plan_retained"] = bool(turn.get("current")) and turn["current"] == previous.get(
            "current"
        )
    if step.get("verify_weather"):
        hours = w.get("hours", [])
        peak = max((h["rain"] for h in hours), default=-1)
        tests["weather_grounded"] = (
            bool(hours)
            and f"{peak:g}%" in turn["reply"]
            and "晴" not in turn["reply"]
            and all(str(w[k]) in turn["reply"] for k in ("city", "day", "start", "end"))
        )
    if step.get("crossing"):
        tests["crossing"] = len(e.get("sensitivity", {})) == 6 and any(
            (v >= e["threshold"]) != e["short_first"]
            for pair in e["sensitivity"].values()
            for v in pair.values()
        )
    if step.get("exclude"):
        tests["excluded"] = all(o["kind"] != step["exclude"] for o in p.get("options", []))
    if step.get("no_outside"):
        tests["no_outside"] = not any(o["outside"] for o in p.get("options", []))
    if step.get("failure") == "weather":
        tests["retry"] = w.get("attempts") == 2 and not w.get("hours")
    if step.get("missing"):
        tests["deficit"] = any(x.get("shortage") == step["missing"] for x in p.get("excluded", []))
    if step.get("confirm"):
        tests["bound_feedback"] = (
            bool(previous.get("for_plan"))
            and bool(turn["trace"])
            and (
                turn["trace"][0]["params"]["plan_id"] == previous.get("for_plan")
                and turn["trace"][0]["params"]["reason"] == step["confirm"]
            )
        )
    errors = [k for k, v in tests.items() if not v]
    tools = not any(
        key in errors
        for key in (
            "tool_sequence",
            "energy_id",
            "weather_id",
            "energy_day",
            "weather_day",
            "weather_window",
            "bound_feedback",
        )
    )
    return errors, tools


def summarize(runs):
    original = [r for r in runs if r["repeat"] == 0]
    repeats = [r for r in runs if r["repeat"] != 0]
    turns = [t for r in original for t in r["turns"]]
    times = sorted(t["ms"] for t in turns)
    api = [t for t in turns if t.get("remote")]
    all_turns = [t for r in runs for t in r["turns"]]
    network = dict()
    if api:
        network.update(
            remote_turns=len(api),
            proposed_matches=sum(
                t["remote"]["proposed"] == t["remote"]["executed"]
                and bool(t["remote"].get("route"))
                and not any(e["reason"] == "explicit_intent" for e in t["remote"]["issues"])
                for t in api
            ),
            deepseek_turns=sum(t["engine"] == "deepseek" for t in api),
            remote_calls=sum(t["remote"]["calls"] for t in api),
            total_remote_calls=sum(t.get("remote", {}).get("calls", 0) for t in all_turns),
            fallback_turns=sum(t["engine"] in ("fallback", "verified_template") for t in api),
        )
    return dict(
        **network,
        unique=len(original),
        multi=sum(len(r["turns"]) > 1 for r in original),
        success=sum(r["ok"] for r in original),
        turns=len(times),
        correct_tools=sum(t["tools_ok"] for t in turns),
        all_tools=sum(all(t["tools_ok"] for t in r["turns"]) for r in original),
        median_ms=round(statistics.median(times), 2),
        p95_ms=times[math.ceil(0.95 * len(times)) - 1],
        repeated=len(repeats),
        repeat_success=sum(r["ok"] for r in repeats),
        failures=[r["case"] for r in original if not r["ok"]],
    )


INTENTS = {
    "plan": "plan_activity",
    "clarify": "plan_activity",
    "weather": "get_weather",
    "energy": "forecast_energy",
    "listen": "listen",
    "confirm": "ask_feedback",
}


def route_score(step, meta):
    """The raw ordered list, intended dispatch and host execution answer different questions."""
    expected = [NAMES[k] for k in step["tools"]]
    intent = meta.get("route")
    intent_ok = bool(intent) and INTENTS.get(step["expect"]) == intent
    proposal = meta.get("normalized", [])
    # Planning is the correct intent for an incomplete window but must not run yet.
    intent_tools = ["plan_activity"] if step["expect"] == "clarify" else expected
    deferred = step["expect"] == "clarify" and intent == "plan_activity"
    effective = proposal[:-1] if deferred else proposal
    return dict(
        intent_ok=intent_ok,
        raw_sequence_ok=bool(intent) and meta["proposed"] == expected,
        intent_and_tools_ok=intent_ok and proposal == intent_tools,
        host_adjustments=bool(intent) and effective != meta["executed"],
        reordered=bool(intent) and meta["proposed"] != proposal,
        retry_route=sum(x["stage"] == "route" for x in meta["issues"]) + int(bool(intent)) > 1,
        retry_compose=meta["calls"] > 2 + int(any(x["stage"] == "route" for x in meta["issues"])),
    )


def quality(runs):
    """Independent of the legacy score. Keep the additional tasks and repeats visible."""
    spec = {c["case"]: c for c in scenario_list(True)}
    labels = annotations()

    def measure(subset):
        rows = [
            (step, t, labels[f"{run['case']}.{i}"])
            for run in subset
            for i, (step, t) in enumerate(zip(spec[run["case"]]["steps"], run["turns"]), 1)
        ]
        online = [(step, t) for step, t, _ in rows if t.get("remote")]
        comparisons = [route_score(step, t["remote"]) for step, t in online]
        times = sorted(t["ms"] for _, t, _ in rows)
        network_times = sorted(t["ms"] for _, t in online)
        fields = [name for _, t in online for name in t["remote"].get("accepted", [])]
        return dict(
            tasks=len(subset),
            passed=sum(r["ok"] for r in subset),
            turns=len(rows),
            tool_chain_ok=sum(t["tools_ok"] for _, t, _ in rows),
            slots_total=sum(len(y) for _, _, y in rows),
            slots_ok=sum(t["observed"].get(k) == v for _, t, y in rows for k, v in y.items()),
            slot_turns=sum(bool(y) for _, _, y in rows),
            slot_turns_ok=sum(bool(y) and t["observed"] == y for _, t, y in rows),
            remote_turns=len(online),
            remote_calls=sum(t["remote"]["calls"] for _, t in online),
            accepted_fields={k: fields.count(k) for k in sorted(set(fields))},
            accepted_turns=sum(bool(t["remote"].get("accepted")) for _, t in online),
            confirmed_fields=sum(len(t["remote"].get("confirmed", [])) for _, t in online),
            rejected_fields=sum(len(t["remote"].get("rejected", [])) for _, t in online),
            fallback_turns=sum(t["engine"] == "fallback" for _, t in online),
            template_turns=sum(t["engine"] == "verified_template" for _, t in online),
            median_ms=round(statistics.median(times), 2) if times else None,
            p95_ms=times[math.ceil(0.95 * len(times)) - 1] if times else None,
            remote_median_ms=round(statistics.median(network_times), 2) if network_times else None,
            remote_p95_ms=network_times[math.ceil(0.95 * len(network_times)) - 1]
            if network_times
            else None,
            **{
                k: sum(d[k] for d in comparisons)
                for k in (
                    "intent_ok",
                    "raw_sequence_ok",
                    "intent_and_tools_ok",
                    "host_adjustments",
                    "reordered",
                    "retry_route",
                    "retry_compose",
                )
            },
        )

    main = [r for r in runs if not r["repeat"]]
    return dict(
        original=measure([r for r in main if int(r["case"]) <= 16]),
        extension=measure([r for r in main if int(r["case"]) > 16]),
        combined=measure(main),
        repeats=measure([r for r in runs if r["repeat"]]),
    )


def run_case(case, repeat, folder, provider=None, labels=None):
    ctx = fixture(case)
    bot = (
        Assistant(folder=folder)
        if provider is None
        else Assistant(folder=folder, provider=provider)
    )
    ctx["settings"]["online"] = bool(provider)
    turns = []
    for i, step in enumerate(case["steps"], 1):
        if step.get("snapshot"):
            ctx["settings"]["source"] = step["snapshot"]
        if step.get("confirm"):
            t = bot.confirm(ctx, ctx["current"], step["confirm"], confirmed=True)
        else:
            t = bot.send(ctx, step["say"])
        if labels is not None:
            slots = labels[f"{case['case']}.{i}"]
            t.update(
                current=ctx["current"],
                feedback_count=len(ctx["feedback"]),
                observed=observe(slots, t, ctx["facts"]),
            )
        errors, ok = judge(step, t, turns[-1] if turns else None)
        turns.append(dict(t, errors=errors, tools_ok=ok))
    return dict(
        case=case["case"],
        name=case["name"],
        repeat=repeat,
        ok=all(not t["errors"] for t in turns),
        turns=turns,
    )


def evaluate(provider=None, repeats=2, *, extended=False, on_case=None):
    runs = []
    cases = scenario_list(extended)
    labels = annotations() if extended else None
    with TemporaryDirectory() as tmp:
        for n in range(repeats + 1):
            for case in cases:
                if n and len(case["steps"]) == 1:
                    continue
                folder = Path(tmp) if case.get("fault") == "model" else MODELS
                runs.append(run_case(case, n, folder, provider, labels))
                if on_case:
                    on_case(runs[-1])
    result = dict(benchmark_sha256=DIGEST, summary=summarize(runs), runs=runs)
    if extended:
        result.update(
            extension_sha256=EXTENSION, annotations_sha256=ANNOTATIONS, quality=quality(runs)
        )
    return result


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path)
    cli.add_argument(
        "--extended", action="store_true", help="Run the original 16 plus 12 new cases."
    )
    cli.add_argument(
        "--online",
        action="store_true",
        help="Send the fixed synthetic prompts to DeepSeek. Paid API calls.",
    )
    cli.add_argument(
        "--max-requests",
        type=int,
        help="Required online. Stops before any request beyond this many.",
    )
    args = cli.parse_args()
    service = None
    if args.online:
        ceiling = 180 if args.extended else 100
        if not args.max_requests or not 1 <= args.max_requests <= ceiling:
            cli.error(f"Online evaluation requires --max-requests between 1 and {ceiling}.")
        from run import provider

        service = provider()
        if service is None:
            cli.error("No DeepSeek key configured.")
        remaining = args.max_requests

        def reserve():
            nonlocal remaining
            if remaining == 0:
                raise SystemExit(
                    "Request limit reached. No subsequent tasks or paid requests attempted."
                )
            remaining -= 1

        service.reserve = reserve
    if args.out and args.out.exists():
        cli.error("Select a new output path to preserve prior receipts.")
    results = evaluate(service, extended=args.extended)
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(results, output, ensure_ascii=False, indent=2)
            output.write("\n")
    print(results["summary"])
    if args.extended:
        print(results["quality"]["combined"])


if __name__ == "__main__":
    main()

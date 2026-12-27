"""Offline checks for the recorded synthetic sessions. No model provider is contacted."""

import json
import math
import statistics
from datetime import timedelta
from pathlib import Path

from campuspause.clock import minutes
from campuspause.guard import redact
from campuspause.planning import plan
from campuspause.runtime import ROOT, day_value, forecast
from campuspause.weather import weather
from scripts.assess import (
    ANNOTATIONS,
    DIGEST,
    EXTENSION,
    NAMES,
    annotations,
    fixture,
    judge,
    observe,
    quality,
    scenario_list,
    summarize,
)
from scripts.chat_evidence import clocks, reference, review_ok, validated_text


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inspect_turn(t, previous=None):
    """Check factual bindings independently of task success and response style."""
    trace = t["trace"]
    ids = [event["id"] for event in trace]
    require(len(ids) == len(set(ids)), "Repeated result ID")
    for name, key in (
        ("plan_activity", "plan"),
        ("forecast_energy", "energy"),
        ("get_weather", "weather"),
    ):
        value = t.get(key)
        if value:
            require(
                any(v["id"] == value["id"] and v["tool"] == name for v in trace),
                "Unbound tool evidence",
            )
    network = t.get("remote")
    if network:
        require(network["executed"] == [r["tool"] for r in trace], "Execution list differs")
        require(network["calls"] == len(network["durations_ms"]), "Unaccounted remote request")
    p = t.get("plan")
    if not p:
        require(review_ok(t, previous), "Unbound review")
        return
    for name in ("energy", "weather"):
        require(p[name + "_id"] == (t.get(name) or {}).get("id"), "Wrong tool reference")
    expected = minutes(p["end"]) - minutes(p["start"]) - p["buffer"]
    require(p["available"] == expected, "Incorrect available time")
    allowed = set()
    remaining = validated_text(t, previous)
    for ix, key in enumerate(("first", "backup")):
        o = p[key]
        if not o:
            continue
        require(o == p["options"][ix], "Presented activity differs from ranked option")
        used = o["prep"] + o["travel"] + o["duration"]
        require(o["total"] == used and o["spare"] == expected - used >= 0, "Infeasible time budget")
        cursor = minutes(p["start"])
        for part in o["timeline"]:
            require(minutes(part["start"]) == cursor, "Gap in plan")
            cursor += part["minutes"]
            require(minutes(part["end"]) == cursor, "Incorrect segment duration")
        require(
            minutes(o["return_at"]) == cursor == minutes(p["start"]) + used, "Incorrect return time"
        )
        require(
            (key == "backup" and t.get("kept_activity"))
            or o["title"] in t["reply"]
            and o["return_at"] in t["reply"],
            "Missing title or return time",
        )
        allowed.add(o["return_at"])
        visit = next(segment for segment in o["timeline"] if segment["label"] == o["title"])
        label = f"{visit['start']}–{visit['end']} {o['title']} {o['duration']} 分钟"
        remaining = remaining.replace(label, "", 1)
        if key == "first":
            require(str(o["duration"]) + " 分钟" in t["reply"], "Stated duration differs")
    require(
        set(clocks(remaining)) <= allowed,
        "Unsupported time in reply",
    )
    if t["weather"]:
        w = t["weather"]
        require(
            w["day"] == p["day"] and (w["start"], w["end"]) == (p["start"], p["end"]),
            "Incorrect weather window",
        )
        if not w["ok"] or w["wet"]:
            require(not any(o["outside"] for o in p["options"]), "Unsafe weather gate")
    if t["energy"]:
        require(p["day"] == t["energy"]["day"], "Forecast date differs")


def replay_energy(ctx, turn, extended):
    e = turn["energy"]
    day = e["day"]
    start = str(day_value(day) - timedelta(days=29))
    yesterday = str(day_value(day) - timedelta(days=1))
    rows = [r for r in ctx["diary"] if start <= r["day"] < day]
    late = [r for r in rows if ctx["entered"].get(r["day"], r["day"]) >= day]
    replay = any(r["day"] == yesterday for r in late)
    if not replay:
        rows = [r for r in rows if r not in late]
    actual = forecast(rows, day, ctx["settings"]["mode"], explain=extended)
    require(
        actual and abs(actual["probability"] - e["probability"]) < 1e-6, "Forecast failed replay"
    )
    if not extended:
        return
    require(e["retrospective"] == replay, "Incorrect diary cutoff")
    require(
        not replay or (turn["kind"] == "energy" and not turn.get("remote")),
        "Replay influenced plan",
    )
    require(e["excluded_late"] == (0 if replay else len(late)), "Unexpected late history")
    for field in ("observations", "mode", "model", "short_first", "threshold", "fallback"):
        require(actual[field] == e[field], "Incorrect forecast " + field)
    require(math.isclose(e["prior"], actual["prior"], abs_tol=1e-9), "Personal prior differs")
    calculated = actual["sensitivity"]
    require(set(calculated) == set(e["sensitivity"]), "Missing or extra diary fields")
    for name, pair in calculated.items():
        saved = e["sensitivity"][name]
        require(set(pair) == set(saved), "Invalid diary scale boundary")
        for direction, value in pair.items():
            require(abs(saved[direction] - value) < 1e-6, "Sensitivity failed replay")


def inspect_extended_turn(turn, step, ctx, labels):
    if "say" in step:
        require(turn["question"] == redact(step["say"]), "Prompt does not match frozen input")
    require(set(labels) == set(turn["observed"]), "Different annotation keys")
    if turn["trace"] or turn.get("reason"):
        require(
            observe(labels, turn, {}) == turn["observed"], "Fields differ from executed parameters"
        )
    required = {"at", "id", "tool", "params", "ok", "summary", "ms"}
    for item in turn["trace"]:
        require(required <= set(item) and item["summary"] and item["ms"] >= 0, "Incomplete trace")
        if item["tool"] == "record_feedback":
            require(step.get("confirm") == item["params"]["reason"], "Unconfirmed feedback")
            ctx["feedback"].append(item["params"])
            ctx["current"] = None
    require(turn["feedback_count"] == len(ctx["feedback"]), "Unexpected write to feedback")
    if turn.get("remote"):
        meta = turn["remote"]
        if meta.get("route"):
            normalized = sorted(
                meta["proposed"], key=lambda n: {"forecast_energy": 0, "get_weather": 1}.get(n, 2)
            )
            require(normalized == meta["normalized"], "Unexpected normalization")
            require(
                meta["added"] == [n for n in meta["executed"] if n not in normalized],
                "Wrong additions",
            )
            require(
                meta["removed"] == [n for n in normalized if n not in meta["executed"]],
                "Wrong removals",
            )
    w = turn.get("weather")
    if w:
        # Never replay a network source, even if the saved input has been edited.
        params = next(it["params"] for it in turn["trace"] if it["tool"] == "get_weather")
        require(
            params["source"] == ctx["settings"]["source"] != "live", "Unexpected forecast source"
        )
        expected = weather(**params)
        for k, v in expected.items():
            if k != "fetched_at":
                require(w[k] == v, "Weather fixture differs at " + k)
    if turn.get("plan"):
        p = turn["plan"]
        require(p["replaces"] == ctx["current"], "Revision points to the wrong plan")
        ctx["current"] = p["id"] if p["first"] else None
        params = turn["trace"][-1]["params"]
        for key in ("day", "energy_id", "weather_id"):
            require(p[key] == params[key], "Planner argument differs from output")
        expected = plan(params, turn["energy"], w)
        require(all(v == p[k] for k, v in expected.items()), "Plan failed replay")
    require(turn["current"] == ctx["current"], "Unexplained plan change")


def inspect_series(subset, scenarios, labels=None):
    total = tools = calls = remote = correct = matched = plans = success = 0
    for entry in subset:
        case = scenarios[entry["case"]]
        require(len(case["steps"]) == len(entry["turns"]), "Incomplete session")
        ctx = fixture(case)
        valid = True
        history = []
        for i, (turn, step) in enumerate(zip(entry["turns"], case["steps"]), 1):
            total += 1
            prev = reference(turn, history)
            check, used = judge(step, turn, prev)
            require(
                check == turn["errors"] and used == turn["tools_ok"], "Stored judgement differs"
            )
            inspect_turn(turn, prev)
            if labels is not None:
                if "snapshot" in step:
                    ctx["settings"]["source"] = step["snapshot"]
                inspect_extended_turn(turn, step, ctx, labels[f"{entry['case']}.{i}"])
            if turn["energy"]:
                replay_energy(ctx, turn, labels is not None)
            history.append(turn)
            valid = valid and not check
            tools += used
            plans += int(turn["plan"] is not None)
            m = turn.get("remote")
            if m:
                remote += 1
                calls += m["calls"]
                if m.get("route"):
                    correct += m["proposed"] == [NAMES[n] for n in step["tools"]]
                    matched += m["proposed"] == m["executed"]
        require(valid == entry["ok"], "Task result differs")
        success += valid
    return dict(
        tasks=len(subset),
        task_success=success,
        turns=total,
        tools_ok=tools,
        plan_checks=plans,
        proposals_total=remote,
        proposals_expected=correct,
        proposals_executed=matched,
        calls=calls,
    )


def model_effect(runs):
    """Hold the already resolved constraints and the same weather fixed. Remove only the score."""
    total = scored = first = backup_only = 0
    changed_cases = []
    for entry in runs:
        if entry["repeat"]:
            continue
        for turn in entry["turns"]:
            actual = turn.get("plan")
            if not actual:
                continue
            total += 1
            scored += int(turn.get("energy") is not None)
            params = turn["trace"][-1]["params"]
            control = plan(params, None, turn["weather"])
            require(
                {o["kind"] for o in actual["options"]} == {o["kind"] for o in control["options"]},
                "A forecast changed feasibility",
            )
            positions = [k for k in ("first", "backup") if actual[k] != control[k]]
            require(
                positions == actual["model_changes"]
                and bool(positions) == actual["changed_by_model"],
                "Reported ranking change differs from the no-score control",
            )
            if positions:
                changed_cases.append(entry["case"])
                first += int("first" in positions)
                backup_only += int(positions == ["backup"])
    return dict(
        plans=total,
        with_prediction=scored,
        first_changed=first,
        only_backup_changed=backup_only,
        changed_cases=changed_cases,
    )


def inspect_pack(data, name):
    extended = name.endswith(("_v2", "_v6"))
    scenarios = {r["case"]: r for r in scenario_list(extended)}
    labels = annotations() if extended else None
    require(data["benchmark_sha256"] == DIGEST, "Unexpected benchmark")
    runs = data["runs"]
    require(summarize(runs) == data["summary"], "Summary is not reproducible")
    expected = [
        (r["case"], i)
        for i in range(1 if name == "online_v6" else 3)
        for r in scenarios.values()
        if (not i or len(r["steps"]) > 1) and (name != "retest" or r["case"] == "01")
    ]
    require([(r["case"], r["repeat"]) for r in runs] == expected, "Wrong task coverage")
    original = inspect_series([r for r in runs if not r["repeat"]], scenarios, labels)
    repeats = inspect_series([r for r in runs if r["repeat"]], scenarios, labels)
    calls = original["calls"] + repeats["calls"]
    result = dict(original=original, repeats=repeats, calls=calls)
    if extended:
        require(data["extension_sha256"] == EXTENSION, "Extension differs")
        require(data["annotations_sha256"] == ANNOTATIONS, "Annotations differ")
        require(data["quality"] == quality(runs), "Diagnostics are not reproducible")
        limit = {"online_v2": 180, "online_v6": 120}.get(name)
        require((0 < calls <= limit) if limit else calls == 0, "Wrong service usage")
        result["model_effect"] = model_effect(runs)
    return result


def inspect_browser(data):
    cases = {"01", "02", "04", "06", "07", "10", "13", "18", "19", "24"}
    require(
        data["mode"] == "offline" and data["cases"] == 10 and data["rounds"] == 3, "UI protocol"
    )
    expected = [
        (i, c["case"], j)
        for i in range(3)
        for c in scenario_list(True)
        if c["case"] in cases
        for j, _ in enumerate(c["steps"], 1)
    ]
    records = data["samples"]
    actual = [(r["repeat"], r["case"], r["step"]) for r in records]
    require(actual == expected, "UI task coverage differs")
    times = sorted(r["ms"] for r in records)
    require(all(math.isfinite(v) and v > 0 for v in times), "Invalid UI times")
    median = round(statistics.median(times), 3)
    p95 = times[math.ceil(0.95 * len(times)) - 1]
    require(median == data["median_ms"] and p95 == data["p95_ms"], "UI timings differ")
    return dict(turns=len(times), median_ms=median, p95_ms=p95)


def inspect_forward_weather(data):
    """Validate the archived forecast and the planner's use of it without querying again."""
    from datetime import datetime, timedelta

    from campuspause.agent import workspace
    from campuspause.clock import ZONE

    require(
        data.get("source") == "Weather by Open-Meteo (https://open-meteo.com/), CC BY 4.0"
        and data.get("synthetic")
        == "Fixed text, generated diary, actual forecast, no hosted language model"
        and data.get("transformation")
        == "City-centre hourly forecast. Temperature at start, precipitation at end of hour. Local time UTC+8.",
        "Incorrect forecast metadata",
    )
    t = data["turn"]
    require(
        t["question"] == "上海 17:00 到 18:40，有空想在校园散步。" and t["engine"] == "local",
        "Unexpected smoke input",
    )
    inspect_turn(t)
    w = t["weather"]
    issued = datetime.fromisoformat(w["fetched_at"])
    require(
        issued.utcoffset() == timedelta(hours=8)
        and t["forecast_status"] == "ready"
        and t["kind"] == "plan",
        "Invalid forecast context or timezone",
    )
    day = str(issued.astimezone(ZONE).date() + timedelta(days=1))
    require(w["day"] == t["energy"]["day"] == day, "Not a next-day forecast")
    require(
        w["source"] == "open-meteo"
        and w["ok"]
        and w["city"] == "上海"
        and w["timezone"] == "Asia/Shanghai",
        "Invalid forecast source",
    )
    require(
        [(h["time"], h["until"]) for h in w["hours"]] == [("17:00", "18:00"), ("18:00", "19:00")],
        "Invalid hourly coverage",
    )
    require(
        all(
            type(h["temp"]) in (float, int)
            and type(h["rain"]) in (float, int)
            and type(h["code"]) is int
            and -90 <= h["temp"] <= 65
            and 0 <= h["rain"] <= 100
            and 0 <= h["code"] <= 99
            for h in w["hours"]
        ),
        "Invalid hourly value",
    )
    require(
        w["wet"] == any(h["rain"] >= 50 or h["code"] >= 51 for h in w["hours"]),
        "Rain decision differs",
    )
    require(
        not t.get("remote")
        and [r["tool"] for r in t["trace"]] == ["forecast_energy", "get_weather", "plan_activity"],
        "Unexpected dependency",
    )
    require(
        t["trace"][1]["params"]
        == dict(city="上海", day=day, start="17:00", end="18:40", source="live"),
        "Request differs",
    )
    require(
        type(w["attempts"]) is int
        and w["attempts"] in (1, 2)
        and t["trace"][1]["attempts"] == w["attempts"]
        and all(row["ok"] is True and row["ms"] >= 0 for row in t["trace"]),
        "Invalid attempts or tool status",
    )
    require(
        t["trace"][0]["params"] == dict(day=day, mode="light", backend="python", replay=False),
        "Incorrect model request",
    )
    require(
        t["trace"][2]["params"]
        == dict(
            day=day,
            start="17:00",
            end="18:40",
            activity="walk",
            city="上海",
            energy_id=t["energy"]["id"],
            weather_id=w["id"],
        ),
        "Incorrect plan request",
    )
    replay_energy(workspace("steady", day=day), t, True)
    expected = plan(t["trace"][-1]["params"], t["energy"], w)
    require(all(v == t["plan"][k] for k, v in expected.items()), "Weather plan differs")
    return dict(day=day, hours=len(w["hours"]), source=w["source"], attempts=w["attempts"])


def inspect(where=ROOT / "examples"):
    result = {}
    for name in (
        "offline",
        "online",
        "retest",
        "offline_v2",
        "online_v2",
        "offline_v6",
        "online_v6",
    ):
        data = json.loads((Path(where) / (name + ".json")).read_bytes())
        result[name] = inspect_pack(data, name)
    result["browser"] = inspect_browser(
        json.loads((Path(where) / "browser_timing.json").read_bytes())
    )
    result["browser_v6"] = inspect_browser(
        json.loads((Path(where) / "browser_timing_v6.json").read_bytes())
    )
    live = json.loads((Path(where) / "weather.json").read_bytes())
    inspect_turn(live["turn"])
    result["weather_v6"] = inspect_forward_weather(
        json.loads((Path(where) / "weather_v6.json").read_bytes())
    )
    return result


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))

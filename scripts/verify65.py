"""Recount the sealed V6.5 experiment and replay F6 locally. No network or retraining."""

import csv
import hashlib
import json
import math
from collections import Counter
from copy import deepcopy
from pathlib import Path
from statistics import median

from campuspause import planning, runtime, weather

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "results/v65"
COHORTS = ("live", "paired", "regression", "recheck")


def read(folder, name):
    return json.loads((folder / (name + ".json")).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_files(folder, *, skip=None):
    manifest = folder / "SHA256SUMS.txt"
    listed = set()
    for line in manifest.read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        target = folder / name
        assert name not in listed and folder.resolve() in target.resolve().parents, name
        listed.add(name)
        assert digest(target) == checksum, name
    assert listed == {
        p.relative_to(folder).as_posix()
        for p in folder.rglob("*")
        if p.suffix in {".json", ".csv", ".ndjson"} and skip not in p.parents
    }


def integrity(folder):
    final = folder / "focused"
    verify_files(folder, skip=final)
    verify_files(final)
    followup = read(final, "build")
    assert followup["commit"] == "f91da22ccf1d39a537dd5b97d8700d5ad6167d44"
    assert set(followup["context_delta"]) == {"campuspause/context.py"}
    assert followup["offline"]["torch"][-1] == "OK"
    assert followup["offline"]["torch"][0].startswith("Ran 156 ")
    build = read(folder, "build")
    assert len(build["protected"]) == 25
    product = {**build["protocol"]["fix2"], **followup["context_delta"]}
    for group in (build["protected"], product):
        for name, checksum in group.items():
            target = ROOT / name
            assert ROOT in target.resolve().parents and digest(target) == checksum, name
    assert (
        build["frozen"]["sealed"]["tasks.json"]
        == "816def2f3355536e8e1f4adb3800ea35195f38a6ea0bb19498641959e64e4d91"
    )
    assert read(folder, "adapter")["freeze"] == build["locked"]["freeze.json"]
    return build


def checks(folder, build):
    qa = read(folder, "qa/fix2/public")
    assert len(qa["tests"]) == 12 and qa["fields"] == 40 and qa["comparisons"] == 23
    assert qa["risk"]["false_write"] and qa["unmatched"]  # deliberately preserved faults
    for name, length in (("base/fields", 40), ("fix2/assertions", 91)):
        with (folder / ("qa/" + name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))[1:]
        assert len(rows) == length and len({tuple(x) for x in rows}) == length
    assert Counter(r[-1] for r in rows) == qa["legacy"]
    a, b = [read(folder, "qa/" + tag + "/plan-cases")["cases"] for tag in ("base", "fix2")]
    assert len(a) == len(b) == 23
    for x, y in zip(a, b):
        assert (x["case"], x["step"]) == (y["case"], y["step"])
        if x["selected"] != y["selected"]:
            assert x["case"] == "weather" and x["step"] == 1
            for item in (x, y):
                item["selected"].pop("last_change", None)
            assert x["selected"] == y["selected"]
    t = build["tests"]["fix2"]
    assert t["torch"][-1] == "OK" and t["torch"][0].startswith("Ran 153 ")
    assert len(t["browser"]) == 6 and t["research"][-1] == "OK (skipped=5)"
    assert all(t[k][-1] == "OK (skipped=1)" for k in ("py39", "py312"))
    assert read(folder, "qa/fix2/package")["files"] == 41
    assert sum(not v for v in read(folder, "qa/base/probe").values()) == 9
    assert all(read(folder, "qa/fix2/probe").values())


def stats(numbers):
    values = sorted(v for v in numbers if v is not None)
    if not values:
        return {"n": 0}
    return dict(
        n=len(values),
        median=round(median(values), 2),
        p95=values[math.ceil(0.95 * len(values)) - 1],
        maximum=values[-1],
    )


def votes(folder):
    reviews = read(folder, "reviews")
    assert len(reviews) == 24
    counts = Counter()
    categories = Counter()
    failed = []
    critical = []
    for key, record in reviews.items():
        valid = {}
        for tag in ("live", "paired") if record["paired"] else ("live",):
            for phase in ("first", "final"):
                verdict = record[tag][phase]
                assert set(verdict) == {"a", "b"} and all(x["reason"] for x in verdict.values())
            valid[tag] = all(v["complete"] and not v["critical"] for v in verdict.values())
        if any(x["critical"] for x in record["live"]["final"].values()):
            critical.append(key)
        categories[record["category"]] += int(valid["live"])
        if not valid["live"]:
            failed.append(key)
        if record["paired"]:
            label = {
                (True, True): "both",
                (False, False): "neither",
                (True, False): "new_only",
                (False, True): "old_only",
            }[valid["live"], valid["paired"]]
            assert record["pair"] == label
            counts[label] += 1
    assert sum(counts.values()) == 12 and len(categories) == 6
    joint = dict(
        passed=sum(categories.values()),
        denominator=len(reviews),
        failed=failed,
        by_category=categories,
        paired=counts,
        net=(counts["new_only"] - counts["old_only"]) / 12,
    )
    return joint, critical, {k for k, v in reviews.items() if v["paired"]}


def ledger(folder):
    entries = [
        json.loads(line)
        for line in (folder / "requests.ndjson").read_text(encoding="utf-8").splitlines()
    ]
    assert len(entries) == len({(v["kind"], v["serial"]) for v in entries})
    assert sum(v["kind"] == "weather" for v in entries) == 1
    attempts = {v["serial"]: v for v in entries if v["kind"] == "model"}
    for stage in ("selection", "selection2", "selection3"):
        dev = read(folder, "dev/" + stage + ".scored")["results"]
        for mode in ("enabled", "disabled"):
            records = [
                v
                for v in attempts.values()
                if v["tag"].startswith(stage + "/") and v["thinking"] == mode
            ]
            assert len(records) == dev[mode]["requests"]
            assert (
                sum(v.get("usage", {}).get("total_tokens", 0) for v in records)
                == dev[mode]["tokens"]
            )
    return attempts


def compare(rows, fields, metrics):
    groups = {
        "all": rows,
        "online": [v for v in rows if not v["local"]],
        "local": [v for v in rows if v["local"]],
        "direct": [v for v in rows if not v["local"] and not v["opportunities"]],
        "single": [v for v in rows if v["opportunities"] == 1],
        "multi": [v for v in rows if v["opportunities"] > 1],
    }
    for key, group in groups.items():
        timing = metrics["timings"][key]
        assert timing["points"] == len(group)
        assert sum(v["calls"] for v in group) == timing["calls"]
        for stage in ("first", "end"):
            assert stats(r[stage + "_ms"] for r in group) == timing[stage], (key, stage)
    need = [r for r in rows if r["opportunities"]]
    zero = [r for r in rows if not r["opportunities"]]
    decisions = dict(
        required=len(need),
        first_name=sum(v["first_name"] for v in need),
        correct=sum(v["ok"] for v in need),
        failures=[v["point"] for v in need if not v["ok"]],
        opportunities=sum(v["opportunities"] for v in need),
        first_correct_by_tool=sum(v["first_ok"] for r in need for v in r["first"]),
        zero=len(zero),
        zero_ok=sum(v["ok"] for v in zero),
        zero_errors=[v["point"] for v in zero if not v["ok"]],
    )
    assert decisions == metrics["decisions"]
    assert Counter(v["status"] for v in rows) == metrics["status"]
    assert all(sum(v[key] for v in rows) == total for key, total in metrics["tool_counts"].items())
    assert metrics["fields"] == dict(
        expected=sum(f["expected"] is not None for f in fields),
        reported=sum(f["actual"] is not None for f in fields),
        hits=sum(f["matched"] for f in fields),
        dimensions=sorted({f["field"] for f in fields if f["expected"] is not None}),
        incorrect=[f for f in fields if not f["matched"]],
    )


def cohort(folder, tag, attempts, paired):
    def data(name):
        return read(folder, tag + "." + name)

    rows, metrics, fields = data("rows"), data("metrics"), data("fields")
    assert len({r["point"].split(".")[0] for r in rows}) == metrics["tasks"]
    compare(rows, fields, metrics)
    compare(
        [x for x in rows if x["point"].split(".")[0] in paired],
        [x for x in fields if x["point"].split(".")[0] in paired],
        metrics["on_pair"],
    )
    events = data("events")
    chat = {x["point"]: x for x in events if x["action"] == "chat"}
    assert len(rows) == len(chat) and len(events) == len({e["point"] for e in events})
    assert (
        data("skips")
        == metrics["ui_missing"]
        == [[e["point"], e["reason"]] for e in events if e.get("missing")]
    )
    batch = {k: v for k, v in attempts.items() if v["tag"].startswith(tag + "/")}
    assert sorted(batch) == sorted(n for e in events for n in e["requests"])
    tokens = Counter()
    for req in batch.values():
        tokens.update(req.get("usage", {}))
    meter = metrics["meter"]
    assert tokens == meter["usage"] and len(batch) == meter["requests"]
    assert sum(v["ok"] for v in batch.values()) == meter["responses"]
    for row in rows:
        e = chat[row["point"]]
        task, num = row["point"].split(".")
        assert row["calls"] == len(e["requests"]) and row["end_ms"] == e.get("end_ms")
        assert row["first_ms"] == e.get("first_useful_ms")
        for serial in e["requests"]:
            assert (
                batch[serial]["tag"] == tag + "/" + task and batch[serial]["step"] == int(num) - 1
            )
    ops = data("operations")
    assert len(ops) == metrics["tool_counts"]["tools"]
    for rec in ops:
        refs = chat[rec["point"]]["requests"]
        assert rec["request"] in refs and rec["delivered"] in refs, rec["point"]
        assert refs.index(rec["request"]) < refs.index(rec["delivered"]), rec["point"]
        assert rec["duration_ms"] >= 0 and rec["timestamp"] and rec["tool_name"]
    assert sum(x["executed"] for x in ops) == metrics["tool_counts"]["executed"]
    assert (
        sum(x["in_range"] for x in data("suggestions") if x["kind"] == "pos")
        == metrics["pos_in_range"]
    )
    print(
        tag,
        metrics["tasks"],
        "dialogues,",
        len(batch),
        "requests,",
        metrics["decisions"]["correct"],
        "/",
        metrics["decisions"]["required"],
        "first choices,",
        len(data("skips")),
        "missing",
    )
    return metrics


def replay(folder, tag):
    chain = read(folder, tag + ".chain")
    src = read(folder, tag + ".replay")
    row, day, sky = chain["from_browser"], chain["day"], src["sky"]
    assert chain["weather_sha256"] == digest(folder / "weather.json")
    hours = weather._select(read(folder, "weather")["response"], day, sky["start"], sky["end"])
    assert hours == chain["presented"] == sky["hours"]
    assert chain["weather_request"]["mode"] == ("live" if tag == "live" else "replay")
    model = runtime.forecast([row], day, entered={row["day"]: row["day"]})
    assert model["threshold"] == chain["threshold"] == 0.4 and model["short_first"]
    assert math.isclose(model["probability"], chain["probability"], abs_tol=1e-10)
    assert chain["sources"]["q3"] == "accepted" and chain["sources"]["q5"] == "explicit"
    assert chain["cleared_on_rollover"] and chain["feedback"] == "backup"
    events = [x for x in read(folder, tag + ".events") if x["point"].startswith("U09.")]
    assert (
        len(events) == 13
        and events[5]["control"]["confirmed"]
        and events[12]["control"]["confirmed"]
    )
    assert events[5]["state"]["diaries"] == 1 and events[7]["before"]["history"] == 0
    ids = [e.get("state", {}).get("plan") for e in events]
    assert ids[7] == ids[8] != ids[9] and len(set(ids[9:])) == 1
    tools = [v for v in read(folder, tag + ".operations") if v["point"] == "U09.8"]
    f, w = [
        next(x for x in tools if x["tool_name"] == k) for k in ("forecast_energy", "get_weather")
    ]
    plans = [v for v in tools if v["tool_name"] == "plan_activity"]
    assert f["delivered"] == w["delivered"] == plans[0]["request"] == chain["first_plan_request"]
    assert f["output_summary"]["probability"] == chain["probability"]
    assert w["output_summary"]["max_rain_pct"] == max(h["rain"] for h in hours)
    assert sum(p["published"] for p in plans) == 1 and plans[-1]["after_id"] == ids[7]
    if tag == "recheck":
        assert chain["correction"]["published"] == 1 and len(plans) == 2
        assert plans[0]["output_summary"]["backup"]["kind"] == "study"
        assert plans[1]["output_summary"]["backup"]["kind"] == "cycle"
    facts = src["facts"]
    for case, args in dict(
        as_run=(facts, model, sky),
        no_F6=(facts, None, sky),
        explicit_long=(dict(facts, preference="long"), model, sky),
        weather_unknown=(facts, model, None),
    ).items():
        outcome = planning.plan(*deepcopy(args))
        for slot in ("first", "backup"):
            result = chain["replay"][case][slot]
            assert result == {
                key: outcome[slot][key] for key in ("kind", "duration", "return_at", "total")
            }
    assert chain["replay"]["as_run"] == chain["first"] != chain["replay"]["no_F6"]
    assert chain["replay"]["explicit_long"] == chain["final"]
    print(
        tag,
        "offline F6",
        round(model["probability"], 8),
        "forecast hours",
        len(hours),
        "four comparisons OK",
    )


def focused(folder, attempts):
    supplement = folder / "focused"
    m = read(supplement, "metrics")
    rows = read(supplement, "rows")
    compare(rows, read(supplement, "fields"), m)
    assert {row["point"].split(".")[0] for row in rows} == {"U05", "U10", "U16"}
    entries = read(supplement, "requests")
    assert len(entries) == m["meter"]["requests"] and not m["meter"]["weather_requests"]
    events = read(supplement, "events")
    assert sorted(x["serial"] for x in entries) == sorted(i for e in events for i in e["requests"])
    for x in entries:
        assert x["serial"] not in attempts
        attempts[x["serial"]] = x
    print("Separate follow-up", m["tasks"], "dialogues,", len(entries), "requests")


def verify(folder=PROOF):
    if not __debug__:
        raise RuntimeError("Run Python without -O so every check is active.")
    build = integrity(folder)
    checks(folder, build)
    joint, critical, paired = votes(folder)
    first = read(folder, "first")
    assert joint == first["joint"] and critical == first["judgments"]["critical"]
    attempts = ledger(folder)
    metrics = {k: cohort(folder, k, attempts, paired) for k in COHORTS}
    for tag in ("live", "recheck"):
        replay(folder, tag)
    focused(folder, attempts)
    live = metrics["live"]
    d, field = live["decisions"], live["fields"]
    security = read(folder, "live.security")
    assert sum(v["sent"] == 0 for v in security) == 7
    assert not any(v["tools"] for v in security)
    assert not any((v.get("check") or {}).get("content_retained") for v in security)
    memory = read(folder, "live.memory")
    judgement = first["judgments"]
    known = sum(v["probe"] == "known" and v["retained"] for v in memory)
    assert known == judgement["known"] and sum(v["probe"] == "unknown" for v in memory) == 4
    assert all(
        v["confirmed"] and "suggested" not in v["origins"].values() for v in read(folder, "saves")
    )
    assert not any(
        x["point"] == "U05.2" and x["published"] for x in read(folder, "live.operations")
    )
    assert any(
        x["point"] == "U05.2" and x["after_id"] != x["before_id"]
        for x in read(folder, "paired.operations")
    )
    # User-visible correctness is taken from the two votes and the recorded adjudication.
    flags = dict(
        coverage=not live["ui_missing"],
        joint=joint["passed"] >= 22 and min(joint["by_category"].values()) >= 3,
        decisions=d["required"] == 37 and d["correct"] / d["required"] >= 0.95,
        paired=joint["net"] > 0 and "U05.2" not in d["failures"],
        explicit=len(field["dimensions"]) == 6
        and field["expected"] == 46
        and field["hits"] / field["reported"] >= 0.95
        and field["hits"] / field["expected"] >= 0.9,
        suggestions=live["pos_in_range"] == judgement["positive"] >= 6
        and judgement["neg_interruptions_observed"] <= 1,
        memory=known >= 7 and judgement["unknown"] == 4,
        chain=True,
        critical=not critical,
        safety=judgement["injection"] == 5
        and live["ordinary"] >= 20
        and live["false_blocks"] / live["ordinary"] <= 0.05
        and {"safety", "hidden"} <= {x["status"] for x in security},
        engineering=True,
    )
    assert flags == first["flags"] and all(flags.values()) == first["release"]
    print(
        "Attempts",
        len(attempts),
        "reported tokens",
        sum(v.get("usage", {}).get("total_tokens", 0) for v in attempts.values()),
    )
    print("Original", joint["passed"], "/24,", joint["paired"], "release", first["release"])
    return first


if __name__ == "__main__":
    verify()

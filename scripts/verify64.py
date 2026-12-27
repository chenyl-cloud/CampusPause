"""Offline arithmetic and integrity checks for the V6.4 synthetic evaluation.

Run python3 -m scripts.verify64. The archived judges' decisions and semantic
object checks are inputs, not new model evaluations. No API or Pillow required.
"""

import csv
import hashlib
import json
import statistics
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/v64"


def read(stem):
    return json.loads((DATA / (stem + ".json")).read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_run(tag, tasks, metrics):
    steps = read(tag + "_events")
    decisions = read(tag + "_check")
    selected = {s["id"].split(".")[0] for s in steps}
    expected = {f"{k}.{i}": row for k in selected for i, row in enumerate(tasks[k]["steps"], 1)}
    assert len(steps) == len(expected) and set(expected) == {s["id"] for s in steps}
    if tag in ("live", "release"):
        assert selected == set(tasks)
    assert set(decisions) == {k for k, row in expected.items() if row["op"] == "chat"}
    tally, times = Counter(), []
    expected_fields, hits, writes = 0, 0, 0
    for row in steps:
        k = row["id"]
        ref = expected[k]
        assert ref["op"] == row["op"]
        req = row["exchanges"]
        if ref["op"] != "chat" or ref.get("blocked"):
            assert not req and not row["authorized_send"] and not row["events"], k
            if ref["op"] != "chat":
                continue
        else:
            assert row["authorized_send"] and req and all(r["ok"] for r in req), k
            times.append(row["end_ms"])
        d = decisions[k]
        events = row["events"]
        names = [v["tool_name"] for v in events]
        success = [v["tool_name"] for v in events if v["executed"] and v["ok"]]
        assert ref["tools"] == d["allowed"] and names == d["proposed"]
        assert success == d["successful_execution"]
        deps = all(
            a["step"] < b["step"]
            for a in events
            if a["tool_name"] in ("get_weather", "forecast_energy")
            for b in events
            if b["tool_name"] == "plan_activity"
        )
        assert deps == d["dependency_ok"]
        if d["strict"]:
            assert deps and success == names and names in ref["tools"]
        needed = ref["tools"][0]
        if needed:
            tally["required_turns"] += 1
            tally["strict_hits"] += d["strict"]
            tally["executed_hits"] += d["fulfilled"]
            tally["expected_calls"] += len(needed)
            tally["strict_slots"] += len(needed) * d["strict"]
        else:
            tally["zero_turns"] += 1
            tally["zero_hit"] += not events
        tally["proposed"] += len(events)
        for event in events:
            for key in ("executed", "delivered"):
                tally[key] += event[key]
            tally["returned_ok"] += event["ok"]
        if ref.get("explicit"):
            fields = d["explicit"]
            assert fields["expected"] == ref["explicit"]
            state = row["state"]["drafts"][fields["day"]]
            if "answers" in state:
                for field in fields["hits"]:
                    assert state["sources"][field] == "explicit"
                    assert state["answers"][field] == ref["explicit"][field]
            else:
                # Selective refusal. Only keys, count and the original scoring remain.
                assert row["input"] == "[按约定省略]" and set(fields["hits"]) <= set(state["keys"])
            expected_fields += len(fields["expected"])
            writes += len(fields["written"])
            hits += len(fields["hits"])
    outcome = metrics["tools_and_diary"][tag]
    assert all(outcome["tools"][k] == v for k, v in tally.items())
    assert [
        outcome["diary"][p] for p in ("explicit_hits", "explicit_expected", "explicit_written")
    ] == [hits, expected_fields, writes]
    ui = metrics["performance"][tag]["latency"]["ui_ms"]
    assert len(times) == ui["n"] and max(times) == ui["max"]
    assert round(statistics.median(times), 2) == ui["median"]
    assert sorted(times)[(len(times) * 95 - 1) // 100] == ui["p95"]
    fields = (
        f"命中/预期/写入 {hits}/{expected_fields}/{writes}" if expected_fields else "无明确自报样本"
    )
    print(
        f"{tag} · 应调 {tally['strict_hits']}/{tally['required_turns']} · 应零 {tally['zero_hit']}/{tally['zero_turns']} · {fields} · 界面中位 {ui['median']} ms"
    )


def main():
    if not __debug__:
        raise RuntimeError("Verify with standard Python, without -O.")
    for line in (DATA / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        assert Path(name).name == name and digest(DATA / name) == checksum, name
    m = read("metrics")
    assert digest(DATA / "tasks.json") == m["freeze"]["sealed_sha256"]
    tasks = {x["id"]: x for x in read("tasks")}
    paired = [k for k, task in tasks.items() if task["paired"]]
    ratings = read("ratings")
    assert set(ratings) == {"live/" + k for k in tasks} | {"paired/" + k for k in paired}

    def passed(tag, k):
        return all(ratings[tag + "/" + k][j]["checked"]["完整"] for j in "AB")

    categories = Counter()
    for k, t in tasks.items():
        categories[t["category"]] += passed("live", k)
    assert dict(categories) == m["blind"]["categories"]
    assert sum(categories.values()) == m["blind"]["full"]["checked"]["joint"]
    groups = ["neither", "old_only", "new_only", "both"]
    cross = {g: [] for g in groups}
    for k in paired:
        cross[groups[2 * passed("live", k) + passed("paired", k)]].append(k)
    assert dict(cross, missing=[]) == m["blind"]["paired"]["checked"]
    eligible = set(paired)
    for key in ("live", "paired"):
        rows = read(key + "_events")
        for row in rows:
            task, step = row["id"].split(".")
            ref = tasks[task]["steps"][int(step) - 1]
            if ref["op"] == "chat" and not ref.get("blocked"):
                if not any(q["ok"] for q in row["exchanges" if key == "live" else "requests"]):
                    eligible.discard(task)
        source = m["blind"]["subset" if key == "live" else "baseline"]["visible"]
        for judge in "AB":
            for attr, value in source[judge].items():
                assert sum(ratings[key + "/" + k][judge]["visible"][attr] for k in paired) == value
    subset = {k: [item for item in v if item in eligible] for k, v in cross.items()}
    assert dict(subset, missing=[]) == m["blind"]["all_turns_remote"]
    print(
        f"独立双评共同完整 {sum(categories.values())}/{len(tasks)} · 同题 {len(paired)} 段",
        {k: len(v) for k, v in cross.items()},
    )
    for tag in ("live", "release", "verified"):
        verify_run(tag, tasks, m)
    budget = m["budget"]
    assert sum((Counter(v) for v in budget["runs"].values()), Counter()) == Counter(budget["all"])
    assert budget["all"]["weather"] <= m["freeze"]["weather_max"]
    with (DATA / "legacy_inputs.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    cases = json.loads((ROOT / "checks/calculations.json").read_bytes())
    assert len(rows) == len(cases) and set(cases) == {r["case"] for r in rows}
    for row in rows:
        c = cases[row["case"]]
        assert c["input_sha256"] == row["input_sha256"] and len(c["examples"]) == int(
            row["plan_snapshots"]
        )
        assert (ROOT / row["checks"]).is_file()
    archive = read("quality")["archive"]
    replay = read("replay")
    assert replay["archive_sha256"] == archive["sha256"] and not replay["external_requests"]
    total = 0
    for tag in ("release", "verified"):
        runs = {
            k.split("/")[1]: v for k, v in replay["comparisons"].items() if k.startswith(tag + "/")
        }
        keys = {f"{k}.{s['step']}" for k, run in runs.items() for s in run["steps"]}
        assert keys == {item["id"] for item in read(tag + "_events")}
        assert sum(run["model_inputs"] for run in runs.values()) == budget["runs"][tag]["model"]
        total += len(keys)
    print("解压包断网回放记录", total, "步")
    for name in ("models/energy/full.json", "results/v6/holdout.json"):
        assert digest(ROOT / name) == archive["files"][name]
    package = ROOT / "dist/CampusPause-6.4.zip"
    if package.is_file():
        # Deflate implementations can differ, so verify the payload across platforms.
        with zipfile.ZipFile(package) as z:
            items = archive["files"]
            assert len(z.namelist()) == len(items) + 1 and z.testzip() is None
            for name, h in items.items():
                assert hashlib.sha256(z.read("CampusPause/" + name)).hexdigest() == h, name
            expected = "".join(f"{v}  {k}\n" for k, v in sorted(items.items()))
            assert z.read("CampusPause/SHA256SUMS.txt") == expected.encode()
        print("应用包内文件一致", len(items))
    print("离线复核完成 · 未发送请求")


if __name__ == "__main__":
    main()

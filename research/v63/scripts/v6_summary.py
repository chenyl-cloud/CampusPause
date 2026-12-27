"""Rebuild the read-only V6 study panel from aggregate tables. Standard library only."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results/v6"
WEB = ROOT / "web/v6.json"


def digest(path):
    # git may materialize text files with CRLF on Windows.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def table(name):
    with (RESULTS / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def one(table, **fields):
    matches = [row for row in table if all(row[k] == str(v) for k, v in fields.items())]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one aggregate for {fields}")
    return matches[0]


def panel(rows, replace):
    counts = {(int(r["pairs"]), int(r["new_days"]), int(r["people"])) for r in rows}
    if len(counts) != 1:
        raise ValueError("Unequal panels")
    pairs, trials, people = counts.pop()
    return dict(
        people=people,
        pairs=pairs,
        trials=trials,
        replace=replace,
        rows=[
            dict(
                auc=float(r["within_auc"]),
                brier=float(r["brier"]),
                hits=int(r["hits"]),
                fp=int(r["fp"]),
            )
            for r in rows
        ],
    )


def build():
    diary = json.loads((RESULTS / "diary_decision.json").read_bytes())
    device = json.loads((RESULTS / "sleep_decision.json").read_bytes())
    release = json.loads((ROOT / "models/energy/manifest.json").read_bytes())
    if (
        digest(RESULTS / "diary_decision.json") != device["diary_sha256"]
        or diary["release"] != release["training_sha256"]
    ):
        raise ValueError("Unexpected experiment or model release")
    for name, expected in device["receipts"].items():
        if Path(name).name != name or digest(ROOT / "energy/v6" / name) != expected:
            raise ValueError("Unexpected device evaluation code")
    daily = table("diary_scores")
    sleep = table("sleep_scores")
    movements = table("threshold_crossings")
    output = {}
    for scheme in ("time", "group"):
        view = output[scheme] = {}
        for group in ("Q1", "F6"):
            rows = [
                one(daily, scheme=scheme, group=group, method=m)
                for m in ("archive", "current", "selected")
            ]
            view[group] = panel(rows, diary["models"][group]["passed"])
            if scheme == "time":
                movement = one(
                    movements, group=group, section="all", reference="current", candidate="selected"
                )
                changes = {k: int(movement[k]) for k in ("gained", "lost")}
                if changes["gained"] - changes["lost"] != int(rows[2]["hits"]) - int(
                    rows[1]["hits"]
                ):
                    raise ValueError("Inconsistent count of transitions")
                view[group]["crossings"] = changes
        for hour in ("09", "12"):
            rows = [
                one(sleep, scheme=scheme, hour=int(hour), latency=30, subset="matched", method=m)
                for m in ("diary", "availability", "values")
            ]
            p = view[hour] = panel(rows, device["use_at_" + hour])
            p["total"] = view["F6"]["pairs"]
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh web/v6.json")
    args = parser.parse_args()
    data = build()
    if args.write:
        WEB.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
    if data != json.loads(WEB.read_bytes()):
        raise SystemExit("V6 snapshot differs from the aggregate reports")
    print("V6 study panels verified (two schemes, four comparisons each).")


if __name__ == "__main__":
    main()

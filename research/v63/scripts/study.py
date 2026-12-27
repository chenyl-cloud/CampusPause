"""Build the browser's comparison data from aggregate metrics and synthetic inputs."""

import csv
import json

from campuspause.comparison import compare
from campuspause.runtime import ROOT


def read(name):
    with (ROOT / "results" / "refine" / name).open(encoding="utf-8-sig") as src:
        yield from csv.DictReader(src)


def numeric(row, keys):
    return {k: round(float(row[k]), 8) for k in keys.split()}


def demo(profile, yesterday):
    return compare(dict(profile=profile, q4=yesterday, q2=2, q3=3, q5=2, q6_6=3, q6_7=2))


def build():
    out = {"replay": {p: [demo(p, i) for i in range(1, 6)] for p in ("low", "steady")}}
    for r in read("scores.csv"):
        if r["repeat_of"]:
            continue
        key = r["scheme"]
        if key not in out:
            out[key] = dict(
                people=int(r["people"]),
                pairs=int(r["pairs"]),
                low=int(r["low"]),
                scores={},
                thresholds={},
            )
        out[key]["scores"][r["model"]] = numeric(r, "brier within_auc ece log_loss")
    for r in read("thresholds.csv"):
        if r["model"] in ("residual_Q1_28_day", "residual_F6_28_day"):
            out[r["scheme"]]["thresholds"].setdefault(r["model"], []).append(
                numeric(r, "threshold trigger recall precision specificity cost")
            )
    for r in read("reliability.csv"):
        ds = out[r["scheme"]]
        if r["model"] not in ds["thresholds"]:
            continue
        row = dict(n=int(r["n"]), people=int(r["people"]), **numeric(r, "left right mass"))
        if row["n"]:
            row.update(numeric(r, "predicted observed"))
        ds.setdefault("reliability", {}).setdefault(r["model"], []).append(row)
    return out


if __name__ == "__main__":
    target = ROOT / "web/study.json"
    target.write_text(
        json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print("Updated", target.name)

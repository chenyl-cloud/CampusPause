"""Refit the prespecified three-answer control, then export only synthetic grid values."""

import hashlib
import itertools
import json

from energy.refine.final import train_selected
from energy.refine.forecast import probabilities
from energy.refine.inputs import calendar
from energy.refine.run import SUMMARY, history, grid, check_signature
from energy.features import features
from energy.cohort import cohort
from campuspause.agent import workspace
from campuspause.runtime import ROOT

import numpy as np
import pandas as pd
import torch


def sample():
    rows, keys = [], []
    for p, q4, q2, activity in itertools.product(
        ("steady", "low"), range(1, 6), range(1, 6), range(1, 7)
    ):
        w = workspace(p)
        w["diary"][0].update(q4=q4, q2=q2, q6_7=activity)
        label = f"{p}-{q4}-{q2}-{activity}"
        keys.append({"pid": label, "day": pd.Timestamp(w["day"])})
        rows.extend(dict(r, day=pd.Timestamp(r["day"]), pid=label) for r in w["diary"])
    daily, targets = pd.DataFrame(rows), pd.DataFrame(keys)
    return keys, features(daily, targets), calendar(daily, targets)


def export():
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    selected = json.loads((SUMMARY / "selection.json").read_bytes())
    checked = json.loads((SUMMARY / "verification.json").read_bytes())
    if not (
        check_signature() == selected["sha256"] == checked["sha256"]
        and checked["selection"]["choices"] == selected["choices"]
    ):
        raise ValueError("Three-answer control needs the checked development run.")
    name = selected["choices"]["three"]
    spec = next(v for v in grid() if v.name == name)
    if spec.group != "B3" or spec.family != "residual":
        raise ValueError("Unexpected control specification")
    c, hist = cohort(), history("main")
    obj, reference = train_selected(spec, c, hist)
    payload = json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    for a, b in zip(reference, probabilities(json.loads(payload), c.f, hist), strict=True):
        np.testing.assert_array_equal(a, b)
    keys, f, h = sample()
    _, values = probabilities(obj, f, h)
    return dict(
        model=name,
        epochs=obj["epochs"],
        seeds=obj["seeds"],
        weight_sha256=hashlib.sha256(payload).hexdigest(),
        input_order=["synthetic_profile", "q4", "q2", "q6_7"],
        cases={k["pid"]: round(float(v), 8) for k, v in zip(keys, values, strict=True)},
    )


if __name__ == "__main__":
    output = export()
    dest = ROOT / "models/comparison/three_on_synthetic.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(output, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print("Synthetic comparison grid:", len(output["cases"]), output["weight_sha256"])

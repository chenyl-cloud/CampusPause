"""Forward pass of the frozen F6 ensemble with only the Python standard library.

The app never fits parameters, opens participant files or downloads weights.
The optional Torch pass uses the same checked parameters and input vector.
"""

import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models" / "energy"
SCORES = ("q4", "q2", "q3", "q5")
BINS = ("q6_7", "q6_6")
FIELDS = SCORES + BINS


def day_value(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("请使用 YYYY-MM-DD 格式的日期")
    return date.fromisoformat(value)


def validate_diary(rows, *, require_q4=False):
    if not isinstance(rows, list) or len(rows) > 366:
        raise ValueError("请提供单人日记，最多 366 天")
    saved = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) - {"day", *FIELDS}
            or not (set(row) & set(FIELDS))
            or (require_q4 and "q4" not in row)
        ):
            raise ValueError("日记需要日期和至少一项有效指标，不能附带身份字段")
        d = day_value(row.get("day"))
        if d in saved:
            raise ValueError("同一天只保留一条记录")
        for k, v in row.items():
            if k != "day" and (
                type(v) is not int or not 1 <= v <= (6 if k in BINS else 5)
            ):
                raise ValueError("请检查日记档位")
        saved[d] = row.copy()
    return saved


PIN = "6f571e02d25b522a61e15d7a6fb378cecd5db0f455fba46b41516852335a5e2f"


def load_network(mode="full", folder=MODELS):
    if mode != "full":
        raise ValueError("正式推断仅支持六项网络")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    meta = manifest["models"]["full"]
    raw = (folder / "full.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN or meta["sha256"] != PIN:
        raise ValueError("权重校验失败")
    model = json.loads(raw)
    if (
        model["spec"] != dict(family="residual", group="F6", window=28, weighting="day")
        or meta["name"] != "residual_F6_28_day"
        or len(model["states"]) != 3
        or manifest["threshold"] != 0.4
        or meta["columns"] != 23
    ):
        raise ValueError("权重与预测协议不一致")
    return model, meta["name"], manifest["threshold"]


def eligibility(diary, day, *, entered=None, enabled=True, allow_retrospective=True):
    """Check dates and completeness without touching a model or leaking a score."""
    target = day_value(day)
    rows = validate_diary(diary)
    if not enabled:
        return "off"
    if target in rows and "q4" in rows[target]:
        return "already_reviewed"
    previous = target - timedelta(days=1)
    if not set(FIELDS) <= rows.get(previous, {}).keys():
        return "incomplete"
    if (
        not allow_retrospective
        and day_value((entered or {}).get(str(previous), str(previous))) >= target
    ):
        return "replay_only"
    return "ok"


def _sigmoid(z):
    return 1 / (1 + math.exp(-max(-60.0, min(z, 60.0))))


def _forward(x, weights, offset):
    for i in (0, 2, 4):
        prefix = "layers." + str(i)
        matrix, bias = weights[prefix + ".weight"], weights[prefix + ".bias"]
        z = [b + sum(v * w for v, w in zip(x, r)) for b, r in zip(bias, matrix)]
        x = [max(0, v) for v in z] if i != 4 else z
    return _sigmoid(x[0] + offset)


def forecast(
    diary,
    day,
    mode="full",
    *,
    entered=None,
    origins=None,
    folder=MODELS,
    backend="python",
    explain=False,
    allow_retrospective=True,
):
    """Forecast target day evening low physical energy using yesterday's 6 fields and prior Q4."""
    if mode != "full" and mode != "off":
        raise ValueError("不再支持旧预测模式，请使用六项记录")
    if (
        eligibility(
            diary,
            day,
            entered=entered,
            enabled=mode == "full",
            allow_retrospective=allow_retrospective,
        )
        != "ok"
    ):
        return None
    d = day_value(day)
    all_rows = validate_diary(diary)
    previous = d - timedelta(days=1)
    last = all_rows[previous]
    model, name, threshold = load_network(mode, folder)
    prep = model["preprocess"]
    valid = [
        (d - k).days
        for k, row in all_rows.items()
        if 2 <= (d - k).days <= 29
        and "q4" in row
        and (
            allow_retrospective
            or day_value((entered or {}).get(str(k), str(k))) < d
        )
    ]
    past = [all_rows[d - timedelta(days=lag)]["q4"] for lag in valid]
    week = [all_rows[d - timedelta(days=lag)]["q4"] for lag in valid if lag <= 8]
    prior = (sum(v <= 2 for v in past) + 3 * prep["rate"]) / (len(past) + 3)
    if backend not in ("python", "torch"):
        raise ValueError("未知推断后端")
    p = _portable(last, model, week, prior, len(past), backend)
    retro = day_value((entered or {}).get(str(previous), str(previous))) >= d
    day_origins = (origins or {}).get(str(previous), {})
    dialogue_fields = sorted(k for k in FIELDS if day_origins.get(k) == "dialogue")
    result = dict(
        day=day,
        mode=mode,
        model=name,
        probability=p,
        threshold=threshold,
        observations=len(past),
        short_first=p >= threshold,
        prior=prior,
        backend=backend,
        retrospective=retro,
        dialogue_fields=dialogue_fields,
    )
    if explain:
        # Keep the exact inputs alongside sensitivity so later diary edits never corrupt old snapshots.
        result["inputs"] = {k: last[k] for k in FIELDS}
        result["sensitivity"] = {
            k: {
                label: _portable(
                    {**last, k: last[k] + step}, model, week, prior, len(past)
                )
                for label, step in (("lower", -1), ("higher", 1))
                if 1 <= last[k] + step <= (6 if k in BINS else 5)
            }
            for k in FIELDS
        }
    return result


def _torch_forward(x, weights, offset):
    import torch

    with torch.inference_mode():
        vec = torch.tensor(x, dtype=torch.float32)
        for i in (0, 2, 4):
            layer = "layers." + str(i)
            vec = torch.nn.functional.linear(
                vec,
                torch.tensor(weights[layer + ".weight"], dtype=vec.dtype),
                torch.tensor(weights[layer + ".bias"], dtype=vec.dtype),
            )
            if i != 4:
                vec = vec.relu()
        return (vec[0] + offset).sigmoid().item()


def _portable(last, model, week, prior, observations, backend="python"):
    prep = model["preprocess"]
    offset = math.log(prior / (1 - prior))
    avg = sum(week) / len(week) if week else None
    feats = dict(
        last,
        q4_mean=avg,
        q4_n=len(week),
        q4_has=int(bool(week)),
        q4_delta=last["q4"] - avg if week else None,
        q4_low=sum(v <= 2 for v in week) / len(week) if week else None,
        prior_logit=offset,
        prior_coverage=observations / 28,
    )
    for col in BINS:
        feats.update({f"{col}_bin{v}": int(last[col] == v) for v in range(1, 7)})
    s = prep["scaler"]
    x = [
        0.0 if feats[k] is None else (feats[k] - a) / b
        for k, a, b in zip(s["columns"], s["center"], s["scale"])
    ]
    forward = _torch_forward if backend == "torch" else _forward
    raw = sum(forward(x, state, offset) for state in model["states"]) / 3
    cal = model["calibration"]
    raw = max(1e-6, min(raw, 1 - 1e-6))
    return _sigmoid(cal["a"] * math.log(raw / (1 - raw)) + cal["b"])

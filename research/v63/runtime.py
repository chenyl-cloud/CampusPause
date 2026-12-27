"""Forward pass of the frozen PyTorch MLPs with only the Python standard library.

The app never fits parameters, opens participant files or downloads weights.
The full numerical comparison lives in scripts/check_runtime.py.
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


def validate_diary(rows):
    if not isinstance(rows, list) or len(rows) > 366:
        raise ValueError("请提供单人日记，最多 366 天")
    saved = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) - {"day", *FIELDS} or "q4" not in row:
            raise ValueError("日记需要日期和身体精力，不能附带身份字段")
        d = day_value(row.get("day"))
        if d in saved:
            raise ValueError("同一天只保留一条记录")
        for k, v in row.items():
            if k != "day" and (type(v) is not int or not 1 <= v <= (6 if k in BINS else 5)):
                raise ValueError("请检查日记档位")
        saved[d] = row.copy()
    return saved


def load_network(mode, folder=MODELS):
    if mode not in ("light", "full"):
        raise ValueError("未知模型")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    meta = manifest["models"][mode]
    raw = (folder / (mode + ".json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("权重校验失败")
    model = json.loads(raw)
    group = "Q1" if mode == "light" else "F6"
    if (
        model["spec"] != dict(family="residual", group=group, window=28, weighting="day")
        or len(model["states"]) != 3
        or manifest["threshold"] != 0.4
    ):
        raise ValueError("权重与预测协议不一致")
    return model, meta["name"], manifest["threshold"]


def _sigmoid(z):
    return 1 / (1 + math.exp(-max(-60.0, min(z, 60.0))))


def _forward(x, weights, offset):
    for i in (0, 2, 4):
        prefix = "layers." + str(i)
        matrix, bias = weights[prefix + ".weight"], weights[prefix + ".bias"]
        z = [b + sum(v * w for v, w in zip(x, r)) for b, r in zip(bias, matrix)]
        x = [max(0, v) for v in z] if i != 4 else z
    return _sigmoid(x[0] + offset)


def forecast(diary, day, mode="light", *, folder=MODELS, backend="python", explain=False):
    """Single-user diary, with yesterday separate from both reference windows."""
    d = day_value(day)
    rows = validate_diary(diary)
    last = rows.get(d - timedelta(days=1))
    if mode == "off" or last is None:
        return None
    fallback = mode == "full" and not all(k in last for k in FIELDS)
    if fallback:
        mode = "light"
    model, name, threshold = load_network(mode, folder)
    prep = model["preprocess"]
    valid = [(d - k).days for k in rows if 2 <= (d - k).days <= 29]
    past = [rows[d - timedelta(days=lag)]["q4"] for lag in valid]
    week = [rows[d - timedelta(days=lag)]["q4"] for lag in valid if lag <= 8]
    prior = (sum(v <= 2 for v in past) + 3 * prep["rate"]) / (len(past) + 3)
    if backend == "torch":
        from energy.refine.forecast import predict

        p = predict(diary, day, mode, folder=folder)["probability"]
    elif backend == "python":
        p = _portable(last, model, week, prior, len(past))
    else:
        raise ValueError("未知推断后端")
    result = dict(
        day=day,
        mode=mode,
        model=name,
        probability=p,
        threshold=threshold,
        observations=len(past),
        short_first=p >= threshold,
        prior=prior,
        fallback=fallback,
        backend=backend,
    )
    if explain:
        # Reuse the verified portable weights and baseline. Change only yesterday.
        result["sensitivity"] = {
            k: {
                label: _portable({**last, k: last[k] + step}, model, week, prior, len(past))
                for label, step in (("lower", -1), ("higher", 1))
                if 1 <= last[k] + step <= (6 if k in BINS else 5)
            }
            for k in (FIELDS if mode == "full" else ("q4",))
        }
    return result


def _portable(last, model, week, prior, observations):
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
    if model["spec"]["group"] == "F6":
        for col in BINS:
            feats.update({f"{col}_bin{v}": int(last[col] == v) for v in range(1, 7)})
    s = prep["scaler"]
    x = [
        0.0 if feats[k] is None else (feats[k] - a) / b
        for k, a, b in zip(s["columns"], s["center"], s["scale"])
    ]
    raw = sum(_forward(x, state, offset) for state in model["states"]) / 3
    cal = model["calibration"]
    raw = max(1e-6, min(raw, 1 - 1e-6))
    return _sigmoid(cal["a"] * math.log(raw / (1 - raw)) + cal["b"])

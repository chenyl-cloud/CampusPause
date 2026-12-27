"""Compare portable inference to PyTorch, without publishing any individual prediction."""

import json
from datetime import timedelta
import numpy as np
import torch
from campuspause.runtime import forecast, FIELDS
from energy.cohort import cohort
from energy.refine.forecast import load_model, probabilities
from energy.refine.inputs import calendar


def compare(c):
    torch.set_num_threads(1)
    histories = calendar(c.days, c.frame)
    rows = {}
    for r in c.days.itertuples():
        d = r.day.date()
        valid = {q: int(getattr(r, q)) for q in FIELDS if np.isfinite(getattr(r, q))}
        rows[r.pid, d] = dict(valid, day=d.isoformat())
    result = {}
    for mode in ("light", "full"):
        m, _, t = load_model(mode)
        _, reference = probabilities(m, c.f, histories)
        answers = []
        for key in c.frame.itertuples():
            day = key.day.date()
            diary = [
                rows[key.pid, d] for i in range(1, 30) if (key.pid, d := day - timedelta(days=i)) in rows
            ]
            answers.append(forecast(diary, day.isoformat(), mode)["probability"])
        p = np.array(answers)
        np.testing.assert_allclose(p, reference, atol=1e-6, rtol=0)
        changed = int(np.count_nonzero((p >= t) != (reference >= t)))
        result[mode] = dict(
            rows=len(answers),
            max_abs=float(np.abs(p - reference).max()),
            threshold_disagreements=changed,
        )
        if changed:
            raise ValueError(result)
    return result


if __name__ == "__main__":
    print(json.dumps(compare(cohort()), indent=2))

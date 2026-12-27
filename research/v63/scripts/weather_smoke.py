"""Explicit online smoke test for a fixed public city and a hypothetical interval."""

import argparse
import json
from pathlib import Path
from datetime import timedelta

from campuspause.agent import Assistant, workspace
from campuspause.clock import local_now


def run(*, request=None):
    # Plan for tomorrow, with a complete synthetic diary through this evening.
    # The diary is fictional even if the test is run before evening.
    day = str(local_now().date() + timedelta(days=1))
    ctx = workspace("steady", day=day)
    ctx["settings"].update(source="live")
    t = Assistant(weather_request=request).send(ctx, "上海 17:00 到 18:40，有空想在校园散步。")
    assert not t.get("remote") and t["weather"]["day"] == day
    assert t["plan"]["energy_id"] == t["energy"]["id"]
    assert t["plan"]["weather_id"] == t["weather"]["id"]
    if not t["weather"]["ok"]:
        raise SystemExit("No complete live forecast. The local planner used an indoor fallback.")
    assert [(h["time"], h["until"]) for h in t["weather"]["hours"]] == [
        ("17:00", "18:00"),
        ("18:00", "19:00"),
    ]
    return dict(
        source="Weather by Open-Meteo (https://open-meteo.com/), CC BY 4.0",
        transformation="City-centre hourly forecast. Temperature at start, precipitation at end of hour. Local time UTC+8.",
        synthetic="Fixed text, generated diary, actual forecast, no hosted language model"
        if request is None
        else "Injected response, no verification of actual weather",
        turn=t,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = run()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["turn"]["weather"])
    print(result["turn"]["reply"])

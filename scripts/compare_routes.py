"""Paired synthetic development probes. No app state, diary or live weather."""

import statistics
from time import perf_counter

from campuspause.intent import understand
from campuspause.remote import DeepSeek

# One call may propose several intentions, but must never undo a refusal itself.
CASES = [
    ("我想在校园散步，跑步和游泳都不要", {}, dict(activity="walk", avoid=["run", "swim"])),
    (
        "我不想在校园散步，想看书",
        {},
        dict(activity="read", avoid=None, avoid_at={"walk": ["校园"]}),
    ),
    ("室友想跑步，我想散步", {}, dict(activity="walk", company=None)),
    ("还是想在校园散步", dict(avoid=["walk", "run"]), dict(activity="walk", restore=["walk"])),
    ("我想散步，下雨就看书", {}, dict(activity="walk", alternative="read")),
    (
        "想待在屋里翻几页小说，省时一点",
        {},
        dict(activity="read", place="inside", preference="short"),
    ),
    ("我路过食堂，想找个地方翻几页漫画", {}, dict(activity="read")),
    (
        "我像被抽空了，想拉个人作伴去听歌",
        {},
        dict(feeling="tired", company="together", activity="music"),
    ),
]


def run(make):
    out = {"flat": [], "list": []}
    for i, (q, facts, expected) in enumerate(CASES):
        for schema in ("flat", "list") if i % 2 == 0 else ("list", "flat"):
            provider = make(schema)
            meta = dict(calls=0, durations_ms=[], issues=[])
            usage = {}
            post = provider.transport

            def counted(params):
                response = post(params)
                counts = response.get("usage", {})
                for name in (
                    "prompt_cache_hit_tokens",
                    "prompt_cache_miss_tokens",
                    "completion_tokens",
                    "total_tokens",
                ):
                    if name in counts:
                        usage[name] = usage.get(name, 0) + counts[name]
                return response

            provider.transport = counted
            context = dict(
                time="10:00",
                day="2026-12-24",
                previous={},
                has_window=False,
                viable_outdoor=None,
                has_active_plan=False,
                allow_forecast=False,
                allow_weather=False,
            )
            local = understand(q, facts, "10:00")
            local["prior_avoid"] = set(facts.get("avoid", []))
            start = perf_counter()
            answer = provider.attempt(
                "route", meta, lambda: provider.route(q, context, local, meta)
            )
            elapsed = round(1000 * (perf_counter() - start))

            def correct(r):
                return all(r["updates"].get(k) == v for k, v in expected.items())

            before, after = correct(local), correct(answer or local)
            out[schema].append(
                dict(
                    case=i + 1,
                    first_valid=bool(meta.get("route") and meta["calls"] == 1),
                    used=bool(answer),
                    before=before,
                    after=after,
                    calls=meta["calls"],
                    ms=elapsed,
                    usage=usage,
                    issues=[x["reason"] for x in meta["issues"]],
                )
            )
    return out


def summary(rows):
    return dict(
        n=len(rows),
        valid=sum(r["first_valid"] for r in rows),
        solved=sum(r["after"] for r in rows),
        fixed=sum(r["after"] and not r["before"] for r in rows),
        broken=sum(r["before"] and not r["after"] for r in rows),
        requests=sum(r["calls"] for r in rows),
        median_ms=statistics.median(r["ms"] for r in rows),
    )


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="Use paid synthetic requests (maximum 32)"
    )
    if not parser.parse_args().live:
        parser.error("Requires explicit --live and DEEPSEEK_API_KEY")
    print(json.dumps(run(lambda schema: DeepSeek(schema=schema)), indent=2))

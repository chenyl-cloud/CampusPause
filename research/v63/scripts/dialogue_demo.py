"""Two synthetic turns. Only --live enables DeepSeek and Shanghai weather."""

import argparse
import json
import re
from datetime import timedelta
from pathlib import Path

from campuspause.agent import Assistant, workspace
from campuspause.clock import local_now, minutes
from scripts.chat_evidence import bound_returns

QUESTIONS = ("明天16:00到17:00想看书，备选散步，预留十分钟", "我想选常规版，时段不变")


def subset(d, keys):
    return {k: d.get(k) for k in keys.split() if k in d}


def run(provider=None, *, weather_request=None):
    today = local_now().date()
    day = str(today + timedelta(days=1))
    # Model a fictional user whose end-of-day diary already exists.
    ctx = workspace("personal", day=str(today))
    ctx["diary"] = workspace("low", day=day)["diary"]
    live = provider is not None
    ctx["settings"].update(
        mode="auto", online=live, city="上海", source="live" if live else "clear"
    )
    bot = Assistant(provider=provider, weather_request=weather_request)
    rows = []
    for sentence in QUESTIONS:
        t = bot.send(ctx, sentence)
        p = t.get("plan") or {}
        rows.append(
            dict(
                input=sentence,
                **subset(t, "at kind engine remote trace reply ms"),
                forecast=subset(
                    t.get("energy") or {},
                    "id day mode model probability threshold observations short_first fallback backend",
                ),
                weather=subset(
                    t.get("weather") or {},
                    "id source city day start end timezone fetched_at attempts hours wet ok",
                ),
                plan=subset(p, "id replaces energy_id weather_id start end buffer first backup"),
            )
        )
    actual = live and weather_request is None
    data = dict(
        scenario="Fictional conversation and generated diary. Shanghai local time (UTC+8).",
        request="live" if actual else "injected" if live else "offline",
        weather_source="Weather by Open-Meteo (https://open-meteo.com/), CC BY 4.0. Shanghai city-centre hourly forecast. Temperature at start, precipitation at end of hour."
        if actual
        else "Synthetic forecast",
        turns=rows,
    )
    data["verified"] = verify(data)
    return data


def verify(data):
    """Check the links, intervals and displayed choices of this two-turn demo."""
    try:
        return _verify(data)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, StopIteration):
        return False


def _verify(data):
    rows = data["turns"]
    if len(rows) != 2:
        return False
    for r, q, kind, duration in zip(rows, QUESTIONS, ("short_read", "read"), (10, 20)):
        p, e, w = r["plan"], r["forecast"], r["weather"]
        steps = r["trace"]
        if [s["tool"] for s in steps] != [
            "forecast_energy",
            "get_weather",
            "plan_activity",
        ] or not all(s["ok"] for s in steps):
            return False
        if (
            not p
            or not w.get("ok")
            or e.get("fallback")
            or e.get("mode") != "full"
            or not e.get("short_first")
        ):
            return False
        if [s.get("id") for s in steps] != [e["id"], w["id"], p["id"]] or (
            p.get("energy_id"),
            p.get("weather_id"),
        ) != (e["id"], w["id"]):
            return False
        if (
            r["input"] != q
            or w["city"] != "上海"
            or e["day"] != w["day"]
            or p["buffer"] != 10
            or (p["start"], p["end"]) != ("16:00", "17:00")
        ):
            return False
        if (p["first"]["kind"], p["first"]["duration"]) != (kind, duration):
            return False
        params = steps[-1]["params"]
        if (params["energy_id"], params["weather_id"]) != (e["id"], w["id"]) or params["day"] != w[
            "day"
        ]:
            return False
        if any(step["params"]["day"] != e["day"] for step in steps):
            return False
        if any(
            (x["start"], x["end"]) != (p["start"], p["end"])
            for x in (w, steps[1]["params"], params)
        ):
            return False
        if params["buffer"] != p["buffer"] or steps[1]["params"]["city"] != w["city"]:
            return False
        if [(h["time"], h["until"]) for h in w["hours"]] != [(p["start"], p["end"])]:
            return False
        for option in (p["first"], p.get("backup")):
            if not option:
                continue
            cursor = minutes(p["start"])
            for block in option["timeline"]:
                if (
                    minutes(block["start"]) != cursor
                    or minutes(block["end"]) != cursor + block["minutes"]
                ):
                    return False
                cursor += block["minutes"]
            if [s["minutes"] for s in option["timeline"] if s["label"] == option["title"]] != [
                option["duration"]
            ]:
                return False
            if option["total"] != option["duration"] + option["travel"] + option["prep"]:
                return False
            if option["travel"] != sum(
                b["minutes"] for b in option["timeline"] if b["label"] in ("去程", "返程")
            ):
                return False
            if (option["title"] + " " + str(option["duration"]) + " 分钟") not in r["reply"]:
                return False
            if (
                cursor - minutes(p["start"]) != option["total"]
                or cursor != minutes(option["return_at"])
                or option["spare"] != minutes(p["end"]) - p["buffer"] - cursor
            ):
                return False
        if any(
            int(n) != p["first"]["spare"] for n in re.findall(r"还剩\s*(\d+)\s*分钟", r["reply"])
        ):
            return False
        for match in re.finditer(r"含往返共\s*(\d+)\s*分钟", r["reply"]):
            prior = r["reply"][: match.start()]
            options = [o for o in (p["first"], p.get("backup")) if o and o["title"] in prior]
            if not options or max(options, key=lambda o: prior.rfind(o["title"]))["total"] != int(
                match[1]
            ):
                return False
        if not bound_returns(r, r["reply"]):
            return False
        m = r.get("remote") or {}
        if m:
            proposal = m.get("proposed") or []
            if len(proposal) != len(set(proposal)):
                return False
            executed = [s["tool"] for s in steps]
            if (
                not proposal
                or proposal[-1] != "plan_activity"
                or not set(proposal) <= set(executed)
            ):
                return False
            if (
                m["executed"] != executed
                or m["normalized"] != [k for k in executed if k in proposal]
                or m["added"] != [k for k in executed if k not in proposal]
                or m["removed"]
            ):
                return False
        if data["request"] == "live" and (
            w["source"] != "open-meteo"
            or r["engine"] != "deepseek"
            or r.get("remote", {}).get("route") != "plan_activity"
        ):
            return False
    return (
        rows[1]["plan"].get("replaces") == rows[0]["plan"]["id"]
        and rows[0]["forecast"]["probability"] == rows[1]["forecast"]["probability"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Paid requests for fixed examples only, plus public weather.",
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    api = None
    if args.live:
        from run import provider

        api = provider()
        if not api:
            raise SystemExit("Set DEEPSEEK_API_KEY locally or omit --live.")
    result = run(api)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for row in result["turns"]:
        print(row["input"], row["engine"], row.get("remote", {}).get("proposed", []))
        for step in row["trace"]:
            print(step["tool"], step["ok"], step["summary"])
        print(row["reply"])
    if not result["verified"]:
        raise SystemExit("Incomplete chain. Inspect actual traces, including any local fallback.")

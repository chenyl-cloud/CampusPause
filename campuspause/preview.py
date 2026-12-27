"""Read-only, one-factor comparisons against an active plan's original evidence."""

from copy import deepcopy

from .clock import clock, finish_by, minutes
from .planning import needs_weather, observation_applies, plan
from .schedule import layout, window

# Only date-preserving, explicitly bounded edits may be adopted. Assumptions
# about private feelings, model availability and weather are never written.
LABELS = {
    "rain": "假设有雨",
    "tired": "假设感觉疲惫",
    "fresh": "假设精神很好",
    "baseline": "暂不参考预测",
}


def edit(original, trial):
    facts = deepcopy(original)
    if trial["change"] == "meeting":
        blocks = [
            b for b in (facts.get("agenda") or {}).get("blocks", []) if b["name"] == trial["name"]
        ]
        if len(blocks) != 1:
            raise ValueError("需要一段明确的" + trial["name"] + "起止时间，请先在活动条件里核对。")
        blocks[0]["end"] = clock(minutes(blocks[0]["end"]) + trial["minutes"])
    elif trial["change"] == "deadline":
        limit = minutes(facts["end"]) - trial["minutes"]
        if limit <= minutes(facts["start"]):
            raise ValueError("提前后截止时间不晚于原出发时间，请缩小调整幅度。")
        facts["end"] = clock(limit)
    elif trial["change"] in ("fresh", "tired"):
        facts["feeling"] = "good" if trial["change"] == "fresh" else "tired"
    return facts


def summary(p):
    first = p["first"] or {}
    agenda = p.get("agenda") or {}
    backup = p.get("backup") or {}
    return dict(
        start=p["start"],
        end=p["end"],
        buffer=p["buffer"],
        finish_by=finish_by(p),
        slot_start=agenda.get("slot_start", p["start"]),
        slot_end=agenda.get("slot_end", finish_by(p)),
        backup={
            k: backup[k]
            for k in (
                "title",
                "kind",
                "duration",
                "total",
                "return_at",
                "spare",
                "travel",
                "prep",
                "activity_start",
                "activity_end",
            )
            if k in backup
        }
        or None,
        available=max(0, p["available"]),
        title=first.get("title"),
        kind=first.get("kind"),
        return_at=first.get("return_at"),
        depart_at=(first.get("timeline") or [{}])[0].get("start"),
        activity_start=first.get("activity_start"),
        activity_end=first.get("activity_end"),
        duration=first.get("duration"),
        total=first.get("total"),
        spare=first.get("spare"),
        reason=p["reason"],
        issue=agenda.get("issue"),
    )


def check_time(facts, *, now, same_day, personal):
    if not same_day or not personal:
        return
    if minutes(facts["end"]) <= minutes(now):
        raise ValueError("截止时间已经过去，请重新提供空档。")
    if minutes(facts["start"]) < minutes(now):
        if not facts.get("agenda"):
            raise ValueError("原出发时间已经过去，请先更新时段。")
        return now


def simulate(turn, trial, *, now, same_day, personal):
    base = turn["plan"]
    inputs = next(e["params"] for e in turn["trace"] if e["id"] == base["id"])
    facts = edit(inputs, trial)
    elapsed = check_time(facts, now=now, same_day=same_day, personal=personal)
    if elapsed:
        facts["as_of"] = elapsed
    if "observed_wet" in turn:
        facts["wet_now"] = turn["observed_wet"]
    mode = trial["change"]
    before = summary(base)
    after_slot = window(facts, layout(facts))
    energy = turn["energy"]
    sky = turn["weather"]
    note = ""
    label = LABELS.get(mode)
    if mode == "meeting":
        label = f"{trial['name']}延长 {trial['minutes']} 分钟"
    elif mode == "deadline":
        label = f"提前 {trial['minutes']} 分钟返回"
    elif mode == "rain":
        facts.pop("wet_now", None)
        sky = dict(wet=True)
        note = "降雨只是假设，没有重新查询天气。"
    elif mode == "baseline":
        energy = None
        note = "只去掉日记预测，保留现场感受和已填写的当天回顾。"
    if "wet_now" in facts and not observation_applies(
        after_slot, now, turn.get("observed_at"), same_day
    ):
        facts.pop("wet_now")
        if not sky and needs_weather(facts):
            note = "现场观察不适用于这个时段，按天气未知试算。"
    if mode != "rain" and sky and after_slot:
        if after_slot["start"] < sky["start"] or after_slot["end"] > sky["end"]:
            sky = None
            if needs_weather(facts):
                note = "超出原预报范围，按天气未知试算。"
        elif sky.get("ok"):
            # An hourly warning outside the reduced interval does not veto it.
            a, b = minutes(after_slot["start"]), minutes(after_slot["end"])
            hours = [
                h for h in sky["hours"] if minutes(h["time"]) < b and minutes(h["time"]) + 60 > a
            ]
            sky = (
                dict(sky, wet=any(h["rain"] >= 50 or h["code"] >= 51 for h in hours))
                if hours
                else None
            )
    if not sky and not note and "wet_now" not in facts and needs_weather(facts):
        note = "原安排没有可用预报，按天气未知试算。确认时若首选或时间改变，将保留原计划。"
    result = plan(facts, energy, sky)
    after = summary(result)
    return dict(
        change=mode,
        label=label,
        before=before,
        after=after,
        base_id=base["id"],
        applied=False,
        can_apply=mode in ("meeting", "deadline") and bool(after["kind"]),
        adjustment=trial,
        note=note,
        forecast_id=(energy or {}).get("id"),
        weather_id=(sky or {}).get("id"),
        changed=any(
            before[k] != after[k]
            for k in (
                "kind",
                "start",
                "end",
                "slot_start",
                "slot_end",
                "return_at",
                "duration",
                "backup",
            )
        ),
        available_delta=after["available"] - before["available"],
    )


def same_offer(preview, actual):
    """Confirmation covers the options and times shown in this comparison."""
    recorded = preview["after"]
    current = summary(actual)
    return all(
        current[k] == recorded[k]
        for k in (
            "kind",
            "title",
            "duration",
            "total",
            "return_at",
            "depart_at",
            "activity_start",
            "activity_end",
            "start",
            "end",
            "buffer",
            "slot_start",
            "slot_end",
            "backup",
        )
    )

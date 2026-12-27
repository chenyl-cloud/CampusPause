"""Read-only, one-factor comparisons against an active plan's original evidence."""

from copy import deepcopy
import re
import unicodedata

from .clock import clock, minutes
from .intent import IF_RAIN, _IF_CLOSED, _TIME, _number, social_hypothesis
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
_READ_ONLY = r"试算|预演|只做对比|模拟一下|模拟下|先?(?:不|别|不要)(?:直接)?(?:改约|修改|改动|变更|更改|改计划)"
_HINT = re.compile(_READ_ONLY + "|假设|假如|如果|(?<!主)要是|万一")
_CHANGE = re.compile(
    r"(?P<meeting>组会|会议|班会|例会)(?:再|要)?延长(?:了)?(?P<extension>\d{1,3})分钟"
    r"|(?:返回时间|截止时间|要|得)?提前(?P<earlier>\d{1,3})分钟(?:回来|返回|走|结束|回去|回宿舍|截止)"
)


def read(text):
    """A fresh plan with a conditional fallback still uses the regular planner."""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).strip("。?!")
    if not _HINT.search(s) or social_hypothesis(s):
        return None
    explicit = bool(re.search(_READ_ONLY, s))
    s = re.sub(rf"[,]?(?:{_READ_ONLY})$", "", s)
    # A real request may include weather/venue alternatives. Ignore only
    # those clauses, never a separate hypothetical about the active plan.
    if not explicit:
        if re.search(
            "读不进|看不进|不专心|走神|怎么开口|吵架|不理我|不同意|生气", s
        ) and not re.search("安?排|改约|重排|提前|推迟|预报|天气", s):
            return None
        residual = re.sub(
            rf"(?:{IF_RAIN.pattern}|{_IF_CLOSED})(?:的话)?[,]?(?:我)?(?:就|则|改成|改去|换成|想去|备选|还是去)",
            "",
            s,
        )
        residual = re.sub(
            r"(?:如果|要是|若|万一)(?:游不了|跑不了|(?:时间)?不够|来不及|放不下|不行)(?:的话)?[,，]?(?:我)?(?:就|则|改|换|留)",
            "",
            residual,
        )
        if not _HINT.search(residual):
            return None
        # A complete new time range can be introduced as a condition.
        if len(_TIME.findall(s)) >= 2 and not re.search(
            "假设|延长|提前|推迟|晚点|不改|会怎样|会怎么样|怎么办|有什么变化|试试|假如", s
        ):
            return None
    s = re.sub(r"[一二两三四五六七八九十百零]+(?=分钟)", _number, s).replace("半小时", "30分钟")
    s = re.sub(
        r"^(?:只想知道|先不改约|先别改约|模拟一下|模拟下|我想知道|请问|我想问一下|请|那|帮我|想问问|我想看看|你说|先|试算|一下|预演|只做对比|如果|假设|假如|万一|要是|现在|我|这次|外面|天气|:|,)+",
        "",
        s,
    )
    s = re.sub(
        r"[,，]?(?:会)?(?:怎么办|怎样|怎么样|呢|有什么变化|来得及吗|还行吗|会不会晚|会不会来不及|会不会迟到|能赶上吗|能行吗|还有时间吗|还能做什么|的情况|吗)$",
        "",
        s,
    )
    m = _CHANGE.fullmatch(s)
    if m:
        n = int(m["extension"] or m["earlier"])
        if 1 <= n <= 180:
            return (
                dict(change="meeting", name=m["meeting"], minutes=n)
                if m["meeting"]
                else dict(change="deadline", minutes=n)
            )
    elif re.fullmatch("突然下雨了?|下雨了?|有雨|开始下雨|降雨", s):
        return dict(change="rain")
    elif re.fullmatch("感觉很累|很累|有点累|累了|感觉疲惫|没精神|很疲惫|疲惫", s):
        return dict(change="tired")
    elif re.fullmatch("精神很好|精神不错|精力充沛|状态很好|不累|有精神", s):
        return dict(change="fresh")
    elif re.fullmatch("(?:关闭|不参考|不使用|关掉)(?:日记|精力)?(?:模型|预测)", s):
        return dict(change="baseline")
    return dict(change="unsupported")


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
    return dict(
        start=agenda.get("slot_start", p["start"]),
        end=agenda.get("slot_end", p["end"]),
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
        changed=any(before[k] != after[k] for k in ("kind", "start", "return_at", "duration")),
        available_delta=after["available"] - before["available"],
    )


def same_offer(preview, actual):
    """Confirmation covers only the primary activity and times the user saw."""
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
        )
    )


def message(data):
    a = data["after"]
    out = [f"试算 · {data['label']}（未改动原计划）。"]
    if a["kind"]:
        intro = "改为" if data["changed"] else "仍可"
        out.append(f"{intro}{a['title']} {a['duration']} 分钟，预计 {a['return_at']} 返回。")
    else:
        out.append(a["issue"] or "按这些条件，没有能按时完成的候选。")
    if data["available_delta"]:
        out.append(f"连续空档从 {data['before']['available']} 分钟变为 {a['available']} 分钟。")
    if data["note"]:
        out.append(data["note"])
    return "".join(out)

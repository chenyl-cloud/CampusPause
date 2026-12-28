"""Enumerate feasible alternatives first. Only then rank comparable options."""

from dataclasses import dataclass

from . import itinerary
from .clock import minutes
from .schedule import attach, layout, window


@dataclass(frozen=True)
class Activity:
    title: str
    duration: int
    travel: int = 0
    prep: int = 0
    outside: bool = False
    group: bool = False
    short: bool = False


CATALOG = {
    "rest": Activity("安静休息", 15),
    "pause": Activity("原地歇一会儿", 5, short=True),
    "stretch": Activity("室内舒展", 10, short=True),
    "read": Activity("读几页书", 20),
    "short_read": Activity("短时阅读", 10, short=True),
    "study": Activity("专注自习", 25),
    "short_study": Activity("短时自习", 10, short=True),
    "review": Activity("整理笔记", 10, short=True),
    "chat": Activity("找朋友聊聊", 15, group=True),
    "meal": Activity("去食堂吃饭", 25, 10),
    "coffee": Activity("去喝杯咖啡", 15, 10),
    "run": Activity("操场慢跑", 20, 10, 10, outside=True),
    "cycle": Activity("校园骑行", 25, 10, 5, outside=True),
    "basketball": Activity("和同学打篮球", 30, 10, 10, outside=True, group=True),
    "badminton": Activity("打羽毛球", 30, 10, 10, group=True),
    "gym": Activity("去健身房", 30, 10, 15),
    "music": Activity("听一会儿音乐", 10, short=True),
    "custom": Activity("自定活动", 25),
    "swim": Activity("去泳池游泳", 40, 20, 30),
    "walk_fixed": Activity("在校园散步", 15, 10, outside=True),
    "long_walk": Activity("走校园大圈", 20, 10, outside=True),
    "short_walk": Activity("走校园小圈", 10, 10, outside=True, short=True),
}


PAIRS = {
    "walk": ("long_walk", "short_walk"),
    "study": ("study", "short_study"),
    "read": ("read", "short_read"),
}
FAMILIES = {kind: activity for activity, pair in PAIRS.items() for kind in pair}
FAMILIES["walk_fixed"] = "walk"


def family(kind):
    return FAMILIES.get(kind, kind)


def _costs_for(activity, facts):
    if activity == facts.get("activity"):
        return facts
    if activity == facts.get("alternative"):
        return facts.get("alternative_costs", {})
    return {}


def _site(kind, facts):
    if family(kind) == facts.get("activity") and facts.get("activity_site"):
        return facts["activity_site"]
    if family(kind) == "walk" or kind == "cycle":
        return "校园"
    if kind == "run":
        return "操场"
    return "图书馆" if _costs_for(family(kind), facts).get("library") else None


def _schedule(kind, facts, begin, available, *, shorter=False):
    item = CATALOG[kind]
    costs = _costs_for(family(kind), facts)

    def value(key):
        return costs[key] if costs.get(key) is not None else getattr(item, key)

    travel, prep, duration = value("travel"), value("prep"), value("duration")
    if kind in itinerary.WALKS and costs.get("walk_choices"):
        duration = costs.get("walk_minutes", {}).get(kind, item.duration)
    if shorter:
        duration = costs["shorter"]
    title = facts.get("custom_title", "自定活动") if kind == "custom" else item.title
    if family(kind) in ("walk", "run"):
        title = title.replace("校园", _site(kind, facts)).replace("操场", _site(kind, facts))
    conditions = []
    estimated = [k for k in ("travel", "prep", "duration") if costs.get(k) is None]
    if kind in costs.get("walk_minutes", {}) and "duration" in estimated:
        estimated.remove("duration")
    if item.outside and facts.get("wet_now") is False:
        conditions.append("以你刚才的现场观察为参考，出发前请再确认天气")
    if kind == "swim" and facts.get("pool") != "open":
        conditions.append("请先确认泳池开放")
    if kind in ("badminton", "gym"):
        conditions.append("请先确认场地可用")
    if item.group or (family(kind) == facts.get("activity") and facts.get("company") == "together"):
        conditions.append("需先确认同伴有空")
    if travel and "travel" in estimated:
        conditions.append(f"往返按 {travel} 分钟估算")
    if costs.get("library") and "travel" in estimated and not travel:
        conditions.append("按已在图书馆计算，未计往返，若需赶路请补充来回时间")
    if prep and "prep" in estimated:
        conditions.append(f"准备和收尾按 {prep} 分钟估算")
    total = travel + prep + duration
    base = dict(kind=kind, title=title, total=total, outside=item.outside, group=item.group)
    if total > available:
        missing = total - available
        return None, dict(base, shortage=missing, reason=f"需要 {total} 分钟，还差 {missing} 分钟")
    hours = facts.get("pool_hours") if kind == "swim" else None
    path = itinerary.build(kind, title, costs, travel, prep, duration, begin, available, hours)
    if path is None:
        return None, dict(base, reason="泳池开放时段内放不下准备、游泳和收尾")
    if hours:
        conditions.append(f"按你提供的泳池开放时间 {hours['start']}–{hours['end']} 计算")
    # Only extend the receipt for plans with explicit timing constraints.
    # Plain plans keep the original fields for byte-comparable offline replay.
    if not (hours or facts.get("latest") or costs.get("legs")):
        path = {
            key: path[key]
            for key in ("travel", "prep", "duration", "spare", "return_at", "timeline")
        }
    return dict(base, **path, conditions=conditions, estimated=estimated), None


ACTIVITIES = tuple(k for k in CATALOG if k == family(k)) + ("walk", "auto")
INSIDE = ("read", "study", "review", "rest", "pause", "music", "stretch", "chat", "custom")


def _choices(facts):
    activity = facts.get("activity", "auto")
    if activity not in ACTIVITIES:
        raise ValueError("未知活动")
    options = []
    # Preserve the user's order. Give each named goal one slot before adding
    # its second variant. Never offer a shorter version of a fixed duration.
    variants = []
    for goal in (activity, facts.get("alternative")):
        if not goal or goal == "auto":
            continue
        if goal in PAIRS:
            costs = _costs_for(goal, facts)
            if goal == "walk" and costs.get("walk_choices"):
                options.extend(costs["walk_choices"])
                continue
            fixed = costs.get("duration") is not None
            options.append("walk_fixed" if fixed and goal == "walk" else PAIRS[goal][0])
            if not fixed:
                variants.append(PAIRS[goal][1])
        elif goal in CATALOG:
            options.append(goal)
    options.extend(variants)
    if facts.get("exclusive") and options:
        if activity == "walk" and facts.get("only_walk") and not facts.get("duration"):
            options = [o for o in options if family(o) != "walk" or o == facts["only_walk"]]
        return list(dict.fromkeys(options))
    # Private defaults order feasible options only. They never change _exclude.
    if activity == "auto" and facts.get("_usual_company") == "together":
        options.append("chat")
    if activity == "auto" and facts.get("_usual_company") == "solo":
        options.extend(["rest", "music"])
    if activity == "auto" and facts.get("company") == "together":
        options.append("chat")
    if activity == "auto" and facts.get("company") == "solo":
        options.extend(["rest", "music"])
    if activity == "study":
        options += ["review", "read"]
    elif activity == "rest":
        options += ["music", "pause"]
    elif activity == "read":
        options += ["review", "music"]
    elif activity == "chat":
        options += ["music"]
    if (
        (activity not in INSIDE or facts.get("place") == "outside_only")
        and facts.get("place") != "inside"
        and not facts.get("alternative")
        and activity != "walk"
    ):
        options += ["long_walk", "short_walk"]
    if facts.get("company") == "together":
        options += ["chat"]
    if facts.get("feeling") == "tired" or facts.get("mood") == "down":
        options += ["rest", "music"]
    options += ["stretch", "read", "rest", "pause"]
    return list(dict.fromkeys(options))


def _exclude(kind, facts):
    avoid = facts.get("avoid", [])
    if kind in avoid or family(kind) in avoid:
        return "本次已排除"
    restricted = facts.get("avoid_at", {})
    for site in restricted.get(kind, []) + restricted.get(family(kind), []):
        if not _site(kind, facts) or site == _site(kind, facts):
            return f"你已排除在{site}进行这项活动"
    if kind == "swim" and facts.get("pool") == "closed":
        return "泳池暂不可用"
    item = CATALOG[kind]
    if not item.outside and facts.get("place") == "outside_only":
        return "只考虑室外"
    if item.group and facts.get("company") == "solo":
        return "希望独处"
    if item.outside:
        if facts.get("place") == "inside":
            return "只考虑室内"
        if facts.get("wet_now"):
            return _rain_reason(facts, "根据你说的现场降雨")
    return None


def _rain_reason(facts, reason):
    return reason + ("，暂缓户外活动" if facts.get("place") == "outside_only" else "，先选室内")


def _weather_exclusion(facts, weather):
    if not weather or weather.get("wet") is None:
        if facts.get("wet_now") is not False or weather is not None:
            return _rain_reason(facts, "天气未确认")
    elif weather["wet"]:
        return _rain_reason(facts, "时段内有降水可能")
    return None


def _feasible(facts):
    """Use the same constraints before requesting weather and before ranking."""
    begin, limit = minutes(facts["start"]), minutes(facts["end"])
    buffer = facts.get("buffer", 0)
    available = limit - begin - buffer
    options = []
    excluded = []
    if limit <= begin:
        raise ValueError("同日出发时间必须早于截止时间")
    for scope in (facts, facts.get("alternative_costs", {})):
        itinerary.validate_costs(scope)
        for k in ("buffer", "travel", "prep", "duration"):
            n = scope.get(k)
            if n is not None and (type(n) is not int or not int(k == "duration") <= n <= 720):
                raise ValueError("请检查时间开销")
    candidates = _choices(facts)
    for kind in candidates:
        skip = _exclude(kind, facts)
        if skip:
            excluded.append(dict(kind=kind, title=CATALOG[kind].title, reason=skip))
            continue
        option, failure = _schedule(kind, facts, begin, available)
        if failure:
            excluded.append(failure)
            if _costs_for(family(kind), facts).get("shorter"):
                option, failure = _schedule(kind, facts, begin, available, shorter=True)
                if failure:
                    excluded.append(failure)
        if option:
            options.append(option)
    return candidates, options, excluded, available


def observation_applies(slot, now, observed_at, same_day):
    """A current observation cannot be renewed by an unrelated follow-up."""
    return bool(
        slot
        and same_day
        and observed_at
        and 0 <= minutes(now) - minutes(observed_at) <= 30
        and 0 <= minutes(slot["start"]) - minutes(observed_at) <= 30
    )


def needs_weather(facts):
    scoped = window(facts, layout(facts))
    if not scoped:
        return False
    options = _feasible(scoped)[1]
    # Length-based reranking cannot change an activity's indoor/outdoor type.
    if facts.get("no_backup"):
        options = options[:1]
    return any(o["outside"] for o in options)


def plan(facts, energy, weather):
    agenda = layout(facts)
    scoped = window(facts, agenda)
    if scoped is None:
        return attach(
            dict(
                available=0,
                changed_by_model=False,
                comparable=[],
                model_changes=[],
                reason="no_slot",
                requested=None,
                standard_order=[],
                options=[],
                excluded=[],
                first=None,
                backup=None,
            ),
            agenda,
        )
    ranked = _rank(scoped, energy, weather)
    # A different gap may overlap a pool's opening hours. Only revisit it
    # after the original preference fails, and never reuse a weather result
    # from one gap to approve outdoor options in a different gap.
    if (
        agenda
        and facts.get("alternative") == "swim"
        and facts.get("pool_hours")
        and not _exclude("swim", facts)
        and not any(family(o["kind"]) == facts.get("activity") for o in ranked["options"])
    ):
        other = {key: value for key, value in facts.items() if key not in itinerary.COST_FIELDS}
        other.update(
            facts.get("alternative_costs", {}),
            activity="swim",
            alternative=None,
            exclusive=True,
            latest=None,
        )
        second_agenda = layout(other)
        second_slot = window(other, second_agenda)
        if second_slot:
            indoor = _rank(second_slot, energy, None)
            if indoor["first"]:
                indoor["requested"] = ranked["requested"]
                indoor["excluded"] = [
                    x for x in ranked["excluded"] if x["kind"] != "swim"
                ] + indoor["excluded"]
                return attach(indoor, second_agenda)
    return attach(ranked, agenda)


def _rank(facts, energy, weather):
    candidates, options, excluded, available = _feasible(facts)
    weather_block = _weather_exclusion(facts, weather)
    if weather_block:
        excluded.extend(
            dict(kind=o["kind"], title=o["title"], reason=weather_block)
            for o in options
            if o["outside"]
        )
        options = [o for o in options if not o["outside"]]
    elif weather and weather.get("source") == "off" and facts.get("wet_now") is None:
        for o in options:
            if o["outside"]:
                o["conditions"] = list(o["conditions"]) + ["天气服务未开启，出发前请自行确认室外天气"]
    # A short feasible version of an explicit choice still outranks its
    # conditional replacement. Preserve the second slot for an explicit backup.
    front = []
    for goal in (facts.get("activity"), facts.get("alternative")):
        first = next((o for o in options if family(o["kind"]) == goal), None)
        if first and first not in front:
            front.append(first)
    options = front + [o for o in options if o not in front]
    kinds = [o["kind"] for o in options]
    initial = kinds[:2]
    comparable = [
        activity
        for activity, (regular, brief) in PAIRS.items()
        if regular in initial
        and brief in kinds
        and not _costs_for(activity, facts).get("walk_choices")
    ]
    preferred = candidates[0] if candidates else None
    preference = facts.get("preference", "auto")
    feeling = facts.get("feeling", "unknown")
    reason = "standard"
    if preference in ("short", "long"):
        reason = "preference"
        short = preference == "short"
    elif feeling in ("tired", "good"):
        reason = "feeling"
        short = feeling == "tired"
    elif comparable and facts.get("_usual_length"):
        reason = "usual"
        short = facts["_usual_length"] == "short"
    elif facts.get("day_review") in ("low", "other"):
        reason = "diary"
        short = facts["day_review"] == "low"
    elif comparable and energy and energy.get("short_first"):
        reason = "forecast"
        short = True
    else:
        short = False
    if short:
        for activity in comparable:
            longer, briefer = PAIRS[activity]
            i, j = kinds.index(longer), kinds.index(briefer)
            if j > i and options[i]["total"] > options[j]["total"]:
                options[i], options[j] = options[j], options[i]
    if facts.get("no_backup"):
        options = options[:1]
        initial = initial[:1]
    model_changes = [
        ("first", "backup")[i]
        for i, before in enumerate(initial)
        if reason == "forecast" and before != options[i]["kind"]
    ]
    return dict(
        **(
            {"usual": True}
            if reason == "usual"
            or facts.get("_usual_company")
            and options
            and options[0]["kind"] in ("rest", "music", "chat")
            else {}
        ),
        available=available,
        start=facts["start"],
        end=facts["end"],
        buffer=facts.get("buffer", 0),
        changed_by_model=bool(model_changes),
        comparable=comparable,
        model_changes=model_changes,
        reason=reason,
        requested=preferred,
        **({"latest": facts["latest"]} if facts.get("latest") else {}),
        **({"indoor_backup": True} if facts.get("indoor_backup") else {}),
        standard_order=initial,
        options=options,
        excluded=excluded,
        first=options[0] if options else None,
        backup=options[1] if len(options) > 1 else None,
    )

"""Per-conversation memory. Only allowlisted projections cross the model boundary."""

import json
from datetime import timedelta

from .clock import finish_by, local_now
from .guard import NO_LOG, private_config
from .runtime import day_value, eligibility
from .state import token

DEMO_DAY = "2026-12-24"
HISTORY_LIMIT = 16
CHAR_BUDGET = 14000
PARTIAL_HISTORY = (
    "当前仅有部分历史。回忆用户选择时，先区分问的是什么、原话实际确认了什么。"
    "若用户可能另作一个不同选择而不与现有原话矛盾，就不能确认。"
    "只陈述能确定的部分，缺失不等于用户从未提过。仍可从 active 核实计划。"
)


def workspace(profile="personal", *, day=None, now=None):
    demo = profile != "personal"
    d = day_value(day or (DEMO_DAY if demo else str(local_now().date())))
    ctx = dict(
        day=str(d),
        now=now or ("10:00" if demo else local_now().strftime("%H:%M")),
        revision=token("r"),
        epoch=token("s"),
        profile=profile,
        settings=dict(online=False, city="上海", source="clear" if demo else "off"),
        remember=False,
        diary=[],
        entered={},
        origins={},
        feedback=[],
        preferences={},
        preferences_enabled=False,
    )
    if demo and profile != "empty":
        row = dict(day=str(d - timedelta(days=1)), q4=2)
        if profile != "partial":
            row.update(
                q2=3, q3=2, q5=1 if profile in ("low", "reading", "demo") else 4, q6_6=3, q6_7=2
            )
        ctx["diary"] = [row]
    clear(ctx)
    return ctx


def clear(ctx):
    ctx.update(
        epoch=token("s"),
        current=None,
        previous=None,
        undo_empty=False,
        pending=None,
        preview=None,
        feedback_card=None,
        forecast=None,
        weather=None,
        drafts={},
        focus_day=None,
        turns=[],
        history=[],
        history_clipped=False,
        outdated=None,
        retry=None,
        limits={},
        feedback_facts={},
    )
    for k in ("preference_pending", "preference_pause", "refresh_args", "refresh_id"):
        ctx.pop(k, None)


def dump(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def subset(data, *keys):
    return {k: data[k] for k in keys if k in data}


def result_summary(result):
    """Project technical outcomes only. Never log quotes, suggestions or diary values."""
    summary = subset(
        result,
        "id",
        "status",
        "state",
        "source",
        "day",
        "cause",
        "model",
        "changed_by_forecast",
        "forecast_used",
        "version",
        "error",
        "required",
        "probability",
        "threshold",
        "max_rain_pct",
        "temp_min",
        "temp_max",
        "short_first",
        "can_apply",
        "label",
        "available_delta",
        "choice",
        "reason",
        "saved",
        "confirmed",
    )
    for name in ("first", "backup"):
        option = result.get(name)
        if option:
            summary[name] = subset(option, "duration", "return_at", "total", "kind")
            if option.get("kind") != "custom":
                summary[name]["title"] = option.get("title")
    if "answers" in result:
        summary.update(
            answers_count=len(result["answers"]),
            suggestions_count=len(result["suggestions"]),
            ignored_count=len(result.get("ignored", [])),
        )
    return summary


def energy_view(item):
    if not item:
        return None
    value = subset(
        item,
        "id",
        "status",
        "day",
        "model",
        "probability",
        "threshold",
        "observations",
        "short_first",
    )
    if value.get("status") == "ok":
        value.update(
            target_event="目标日晚间回顾时，全天身体精力自评为 1 或 2 分（满分 5 分）",
            threshold_role="只用于短版优先的排序参考，未与本人平常水平比较",
        )
    return value


def weather_view(item):
    if not item:
        return None
    value = subset(
        item,
        "id",
        "ok",
        "city",
        "day",
        "start",
        "end",
        "source",
        "wet",
        "expires",
        "timezone",
        "fetched_at",
        "status",
    )
    if item.get("ok"):
        temps = [h["temp"] for h in item["hours"]]
        value.update(
            temp_min=min(temps),
            temp_max=max(temps),
            max_rain_pct=max(h["rain"] for h in item["hours"]),
            rain_metric=(
                "时段内逐小时降水预报概率的最大值，不能保证实际天气"
                if item.get("source") == "open-meteo"
                else "模拟情景中的最高降水概率"
            ),
        )
    return value


def plan_view(record, *, details=False):
    if not record:
        return None
    p = record["plan"]
    view = dict(
        id=record["id"],
        day=record["day"],
        state=record["state"],
        **subset(
            p,
            "start",
            "end",
            "available",
            "buffer",
            "reason",
            "changed_by_model",
            "model_changes",
            "latest",
            "usual",
            "standard_order",
            "agenda",
        ),
    )
    # Latest possible return differs from the chosen activity’s actual return.
    view["finish_by"] = finish_by(p)
    for slot in ("first", "backup"):
        opt = p.get(slot)
        view[slot] = (
            subset(
                opt,
                "kind",
                "title",
                "duration",
                "total",
                "return_at",
                "travel",
                "prep",
                "spare",
                "estimated",
                "conditions",
                "wait",
                "activity_start",
                "activity_end",
                "latest_depart",
                "latest_leave",
            )
            if opt
            else None
        )
        if opt and details:
            view[slot]["timeline"] = opt["timeline"]
    if details:
        view["excluded"] = p["excluded"][:10]
    # Facts contain only validated plan fields. Never project earlier user text.
    view["constraints"] = {
        k: v
        for k, v in record["facts"].items()
        if not k.startswith("_") and k not in ("day_review", "mood")
    }
    view["forecast"] = energy_view(record.get("energy"))
    view["weather"] = weather_view(record.get("weather"))
    view.update(subset(record, "last_change", "forecast_used", "changed_by_forecast", "cause"))
    return view


def draft_view(ctx, draft):
    view = subset(
        draft,
        "day",
        "version",
        "answers",
        "sources",
        "suggestions",
        "fragments",
        "conflicts",
        "skipped",
        "last_user_fields",
        "focus",
        "state",
        "missing",
        "can_save",
    )
    # Expose the consequence of saving, not a probability. No model or database access.
    day = draft["day"]
    if draft["can_save"] and not ctx["limits"].get("skip_forecast"):
        target = str(day_value(day) + timedelta(days=1))
        rows = [r for r in ctx["diary"] if r["day"] == target]
        rows.append(dict(day=day, **draft["answers"]))
        view["if_saved_now"] = dict(
            target_day=target,
            eligibility=eligibility(rows, target, entered={day: ctx["day"]}),
        )
    return view


def snapshot(ctx):
    limits = ctx.get("limits", {})
    base = day_value(ctx["day"])
    dates = [str(base + timedelta(days=i)) for i in (0, 1)]
    active = plan_view(ctx.get("current"))
    if active and limits.get("skip_forecast"):
        for key in (
            "forecast",
            "cause",
            "reason",
            "changed_by_model",
            "changed_by_forecast",
            "last_change",
            "model_changes",
            "standard_order",
        ):
            active.pop(key, None)
    if active and limits.get("skip_weather"):
        active.pop("weather", None)
    saved = {entry["day"] for entry in ctx["diary"]}
    review = [
        dict(draft_view(ctx, d), editing_saved=d["day"] in saved)
        for d in ctx["drafts"].values()
        if d["state"] != "paused"
    ]
    versions = (
        {day: d["version"] for day, d in ctx["drafts"].items()}
        if not limits.get("skip_forecast")
        else {}
    )
    for label, day in (("today", ctx["day"]), ("yesterday", str(base - timedelta(days=1)))):
        versions[label] = versions.get(day, "d0")
    return dict(
        today=ctx["day"],
        now=ctx["now"],
        space="personal" if ctx["profile"] == "personal" else "demo",
        active=active,
        previous_id=(ctx.get("previous") or {}).get("id"),
        outdated=ctx.get("outdated"),
        preview=None
        if ("skip_forecast" in limits or "skip_weather" in limits)
        else ctx.get("preview"),
        feedback_pending=ctx.get("feedback_card"),
        feedback_context=ctx.get("feedback_facts"),
        forecast_eligibility={
            day: eligibility(
                ctx["diary"], day, entered=ctx["entered"], enabled=not limits.get("skip_forecast")
            )
            for day in dates
        },
        forecast=None if limits.get("skip_forecast") else energy_view(ctx.get("forecast")),
        weather_mode="off" if limits.get("skip_weather") else ctx["settings"]["source"],
        city=ctx["settings"]["city"],
        weather=None if limits.get("skip_weather") else weather_view(ctx.get("weather")),
        review=[] if limits.get("skip_forecast") else review,
        focus_day=ctx.get("focus_day"),
        versions=versions,
        saved_days=[]
        if limits.get("skip_forecast")
        else [r["day"] for r in ctx["diary"] if abs((day_value(r["day"]) - base).days) <= 1],
    )


def retain(ctx, text, reply, trace):
    if (
        any(e["tool"] == "update_diary_draft" for e in trace)
        or NO_LOG.search(text)
        or private_config(text)
    ):
        return
    if reply:
        ctx["history"].append([text, reply])
        if len(ctx["history"]) > HISTORY_LIMIT:
            ctx["history_clipped"] = True
            del ctx["history"][:-HISTORY_LIMIT]


def messages(ctx, text, system):
    prefix = [dict(role="system", content=system)]
    # A write veto does not withdraw permission to read the conversation.
    if not ({"skip_forecast", "skip_weather"} & set(ctx.get("limits", {}))):
        for prompt, reply in ctx["history"][-HISTORY_LIMIT:]:
            prefix.extend(
                [dict(role="user", content=prompt), dict(role="assistant", content=reply)]
            )
    # Snapshot data is untrusted, at user priority. No synthesized assistant memory.
    state = snapshot(ctx)

    # A limited window cannot support claims about earlier messages.
    def encode(limited):
        state["history_limited"] = limited
        return dump(dict(state=state, message=text))

    current = dict(
        role="user",
        content=encode(
            bool(ctx.get("history_clipped")) or (len(prefix) - 1) // 2 < len(ctx["history"])
        ),
    )
    while (
        len(prefix) > 1
        and sum(len(m["content"]) for m in prefix[1:]) + len(current["content"]) > CHAR_BUDGET
    ):
        del prefix[1:3]
        if not state["history_limited"]:
            current["content"] = encode(True)
    # Only the coverage flag may select a fixed instruction. User data remains user priority.
    if state["history_limited"]:
        prefix[0]["content"] += "\n" + PARTIAL_HISTORY
    return prefix + [current]

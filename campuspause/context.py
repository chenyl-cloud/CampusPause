"""Per-conversation memory. Only allowlisted projections cross the model boundary."""

import json
from datetime import datetime, timedelta

from .clock import finish_by, local_now
from .guard import private_turn, private_config
from .runtime import day_value, eligibility
from .state import token

DEMO_DAY = "2026-12-24"
HISTORY_LIMIT = 32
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
        settings=dict(
            online=False,
            history_window=HISTORY_LIMIT,
            city="上海",
            source="clear" if demo else "off",
        ),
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
        "changed",
        "accepted_fields",
        "discarded",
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
    if "will_publish" in result:
        summary["tentative"] = result["will_publish"]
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


def energy_view(item, *, embedded=False):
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
        if not embedded and "observations" in value:
            value["observations_role"] = (
                "仅计目标日 D 之前 D−2 至 D−29 个人体力参照天数。D−1 的六项单独输入。"
            )
    return value


def valid_sky(sky):
    return (
        not sky
        or sky["source"] != "open-meteo"
        or datetime.fromisoformat(sky["expires"]) > local_now()
    )


def drop_sources(ctx, tool):
    kept = [r for r in ctx["history"] if tool not in r["used_tools"]]
    if len(kept) != len(ctx["history"]):
        ctx.update(history=kept, history_clipped=True)


def expire_weather(ctx):
    keys = [
        k
        for k in ("current", "previous", "pending")
        if not valid_sky((ctx.get(k) or {}).get("weather"))
    ]
    if not keys and valid_sky(ctx.get("weather")):
        return False
    if "current" in keys:
        ctx.update(outdated=ctx["current"]["id"], preview=None, feedback_card=None, previous=None)
    for k in keys:
        ctx[k] = None
    if not valid_sky(ctx.get("weather")):
        ctx["weather"] = None
    drop_sources(ctx, "get_weather")
    ctx["retry"] = None
    return True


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
    view["forecast"] = energy_view(record.get("energy"), embedded=True)
    view["weather"] = weather_view(record.get("weather"))
    view.update(subset(record, "last_change", "forecast_used", "changed_by_forecast", "cause"))
    return view


def preview_view(trial, current, *, omit_forecast=False):
    """Mirror the actual card on both the tool response and later snapshots."""
    if not trial:
        return None

    def delta(before, after):
        if (
            before
            and after
            and before.get("duration") is not None
            and after.get("duration") is not None
        ):
            return after["duration"] - before["duration"]
        return None

    a, b = trial["before"], trial["after"]
    result = dict(
        trial,
        application="有应用按钮，须本人确认才改动"
        if trial["can_apply"]
        else "仅供比较，无应用按钮",
        duration_delta_min=dict(first=delta(a, b), backup=delta(a.get("backup"), b.get("backup"))),
    )
    if omit_forecast:
        result["before"] = {k: v for k, v in a.items() if k != "reason"}
        result.pop("forecast_id", None)
    elif current and current["id"] == trial["base_id"] and current.get("forecast_used"):
        result["forecast_changed_before"] = current["plan"]["model_changes"]
    return result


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
        status = eligibility(rows, target, entered={day: ctx["day"]})
        late = ctx["day"] >= target
        view["if_saved_now"] = dict(
            target_day=target,
            eligibility=status,
            cutoff_passed=late,
            if_complete=status if status != "incomplete" else ("replay_only" if late else "ok"),
        )
        if late:
            # Completing today’s separate review cannot rescue a missed cutoff.
            view["if_saved_now"]["today_review_target"] = str(
                day_value(ctx["day"]) + timedelta(days=1)
            )
    return view


def snapshot(ctx):
    limits = ctx.get("limits", {})
    base = day_value(ctx["day"])
    dates = [str(base + timedelta(days=i)) for i in (0, 1)]
    active = plan_view(ctx.get("current"))
    if active and active.get("buffer"):
        # Clarify the deadline for follow-ups without changing the canonical plan.
        active["latest_return"] = active["end"]
    old = ctx.get("previous")
    if (
        active
        and active.get("last_change")
        and old
        and old["day"] == active["day"]
        and not limits.get("skip_forecast")
        and not limits.get("no_history")
    ):
        # The stored summary only has actual return times. Project changed
        # deadlines from the two committed plans, never from chat or a preview.
        before = old["plan"].get("first") or {}
        after = active.get("first") or {}
        changed = [
            key
            for key in ("latest_depart", "latest_leave")
            if key in before and key in after and before[key] != after[key]
        ]
        if changed:
            delta = active["last_change"]
            active["last_change"] = dict(
                delta,
                before=dict(delta["before"], **subset(before, *changed)),
                after=dict(delta["after"], **subset(after, *changed)),
            )
    if active and limits.get("skip_forecast"):
        for key in (
            "forecast",
            "forecast_used",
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
        if not limits.get("no_diary")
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
        else preview_view(ctx.get("preview"), ctx.get("current")),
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
        review=[] if limits.get("no_diary") else review,
        focus_day=ctx.get("focus_day"),
        versions=versions,
        saved_days=[]
        if limits.get("no_diary")
        else [r["day"] for r in ctx["diary"] if abs((day_value(r["day"]) - base).days) <= 1],
    )


def sources(ctx, text, reply, trace):
    """Mark a whole pair. Derived results follow their source, not every later turn."""
    used = {r["tool"] for r in trace if r.get("ok") or r.get("cached")}
    active = ctx.get("current") or {}
    plan = active.get("plan", {})
    material = text + "\n" + reply
    # Read-only follow-ups can quote an existing card without running a tool.
    mentions_plan = bool(used & {"plan_activity", "preview_change", "propose_feedback"}) or any(
        value and value in material
        for value in (
            plan.get("start"),
            plan.get("end"),
            (plan.get("first") or {}).get("title"),
            (plan.get("backup") or {}).get("title"),
            active.get("id"),
        )
    )
    for tool, key, label, facts in (
        ("forecast_energy", "forecast", "energy", ("预测", "偏低概率", "排序线", "低精力概率")),
        ("get_weather", "weather", "weather", ("天气", "降水", "降雨", "气温", "预报", "℃")),
    ):
        if ctx["limits"].get("skip_" + key):
            continue
        results = [
            v
            for v in (active.get(label), ctx.get(key))
            if v and v.get("ok", v.get("status") == "ok")
        ]
        if not results:
            continue
        markers = set(facts)
        for v in results:
            markers.add(v["id"])
            if key == "forecast":
                markers.update(f"{100 * v['probability']:.{n}f}%" for n in range(3))
                markers.add("40%")
            else:
                markers.update(f"{h['rain']}%" for h in v.get("hours", []))
        if (mentions_plan and active.get(label)) or any(s in material for s in markers):
            used.add(tool)
    return sorted(used)


def retain(ctx, text, reply, trace, ident=None):
    if not reply or private_turn(text) or private_config(text):
        return
    diary_days = {
        r["summary"]["day"]
        for r in trace
        if r["tool"] == "update_diary_draft" and r["ok"] and "day" in r["summary"]
    }
    ctx["history"].append(
        dict(
            id=ident or token("t"),
            epoch=ctx["epoch"],
            day=ctx["day"],
            subject_day=next(iter(diary_days), ctx["day"]),
            fields=[k for r in trace for k in r["summary"].get("accepted_fields", ())],
            user=text,
            assistant=reply,
            used_tools=sources(ctx, text, reply, trace),
        )
    )
    if len(ctx["history"]) > HISTORY_LIMIT:
        ctx["history_clipped"] = True
        del ctx["history"][:-HISTORY_LIMIT]


def allowed_pairs(ctx):
    limits = ctx["limits"]
    hidden = {
        name
        for name, flag in (
            ("forecast_energy", "skip_forecast"),
            ("get_weather", "skip_weather"),
            ("update_diary_draft", "no_diary"),
        )
        if limits.get(flag)
    }
    return [
        r
        for r in ctx["history"]
        if not limits.get("no_history")
        and r["epoch"] == ctx["epoch"]
        and r["day"] == ctx["day"]
        and not hidden.intersection(r["used_tools"])
    ]


def messages(ctx, text, system):
    expire_weather(ctx)
    state = snapshot(ctx)
    pairs = allowed_pairs(ctx)[-HISTORY_LIMIT:]
    # Budget includes the current utterance, state and both sides of each
    # conversation. Never truncate a negation or include a detached answer.
    total = sum(len(r["user"]) + len(r["assistant"]) for r in pairs)
    trimmed = False
    while True:
        state["history_limited"] = bool(
            ctx["history_clipped"] or len(pairs) < len(ctx["history"]) or trimmed
        )
        state["user_turn_ids"] = [r["id"] for r in pairs]
        content = dump(dict(state=state, message=text))
        if len(content) + total <= CHAR_BUDGET:
            break
        if pairs:
            oldest = pairs.pop(0)
            total -= len(oldest["user"]) + len(oldest["assistant"])
        elif not trimmed:
            # A very full preview can be omitted; preserve versioned current facts.
            state["preview"] = None
            active = state.get("active") or {}
            for key in ("model_changes", "standard_order", "last_change", "agenda"):
                active.pop(key, None)
            trimmed = True
        else:
            raise ValueError("当前资料太长，请收起试算或缩短消息")
    if state["history_limited"]:
        system += "\n" + PARTIAL_HISTORY
    history = [dict(role=role, content=r[role]) for r in pairs for role in ("user", "assistant")]
    return [dict(role="system", content=system), *history, dict(role="user", content=content)]


def restrict_results(messages, limits):
    """Re-project only structured results on a late opt-out, preserving protocol ids."""
    names = {}
    for m in messages:
        for call in m.get("tool_calls", []):
            names[call["id"]] = call["function"]["name"]
        if m["role"] != "tool":
            continue
        kind = names[m["tool_call_id"]]
        if (
            kind == "forecast_energy"
            and limits.get("skip_forecast")
            or kind == "get_weather"
            and limits.get("skip_weather")
            or kind == "preview_change"
        ):
            m["content"] = dump(dict(status="off"))
        elif kind in ("plan_activity", "update_diary_draft"):
            previous = json.loads(m["content"])
            for target in (previous, previous.get("active") or {}):
                if limits.get("skip_forecast"):
                    for field in (
                        "forecast",
                        "forecast_used",
                        "cause",
                        "reason",
                        "model_changes",
                        "standard_order",
                        "changed_by_forecast",
                        "changed_by_model",
                        "last_change",
                        "if_saved_now",
                    ):
                        target.pop(field, None)
                if limits.get("skip_weather"):
                    target.pop("weather", None)
            m["content"] = dump(previous)

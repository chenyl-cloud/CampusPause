"""Per-conversation memory, clean state snapshots, and human-readable tool summaries."""

import json
from datetime import datetime, timedelta

from .clock import finish_by, local_now
from .drafts import FIELD_LABELS, day_summary
from .guard import private_config, private_turn
from .ranking import for_chat
from .runtime import BINS, day_value, eligibility
from .state import token

DEMO_DAY = "2026-12-24"
HISTORY_LIMIT = 32
CHAR_BUDGET = 14000
PARTIAL_HISTORY = (
    "当前仅有部分较近对话历史。若用户问到早期未在上下文中出现的细节，请诚实说明无法确认，不要编造。"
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
        diary_undo=[],
        last_diary_change=None,
        plan_forecast_stale=False,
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
    """Project technical outcomes only for logs and trace views."""
    summary = subset(
        result,
        "id",
        "status",
        "state",
        "source",
        "day",
        "cause",
        "model",
        "trigger",
        "changed_by_forecast",
        "forecast_used",
        "retrospective",
        "dialogue_fields",
        "error",
        "required",
        "changed",
        "updated_fields",
        "kept_user_fields",
        "cleared_fields",
        "filled_count",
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
        "confirmed",
        "summary",
    )
    if "will_publish" in result:
        summary["tentative"] = result["will_publish"]
    if isinstance(result.get("forecast"), dict):
        summary["forecast"] = subset(
            result["forecast"],
            "day",
            "status",
            "trigger",
            "probability",
            "threshold",
            "short_first",
        )
    for name in ("first", "backup"):
        option = result.get(name)
        if option:
            summary[name] = subset(option, "duration", "return_at", "total", "kind")
            if option.get("kind") != "custom":
                summary[name]["title"] = option.get("title")
    return summary


def _top_drivers(item):
    """Select 1–2 informative single-feature sensitivity examples from this forecast's own inputs."""
    sens = item.get("sensitivity")
    inputs = item.get("inputs")
    if not sens or not inputs or item.get("status") != "ok":
        return []
    p0 = item["probability"]
    thr = item["threshold"]
    candidates = []
    for k, dirs in sens.items():
        if k not in inputs:
            continue
        base_val = inputs[k]
        unit = "档" if k in BINS else "分"
        best_for_field = None
        for direction, new_p in dirs.items():
            trial_val = base_val + (-1 if direction == "lower" else 1)
            diff = new_p - p0
            crosses = (new_p >= thr) != (p0 >= thr)
            rank = (int(crosses), abs(diff))
            entry = dict(
                field=k,
                label=FIELD_LABELS.get(k, k),
                from_value=f"第 {base_val} {unit}" if unit == "档" else f"{base_val} {unit}",
                to_value=f"第 {trial_val} {unit}" if unit == "档" else f"{trial_val} {unit}",
                new_probability=round(new_p, 4),
                delta_pp=round(diff * 100, 2),
                crosses_threshold=crosses,
            )
            if best_for_field is None or rank > best_for_field[0]:
                best_for_field = (rank, entry)
        if best_for_field is not None:
            candidates.append(best_for_field)
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in candidates[:2]]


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
        "retrospective",
        "dialogue_fields",
        "trigger",
    )
    if value.get("status") == "ok":
        pct = round(value["probability"] * 100, 1)
        thr = round(value["threshold"] * 100)
        parts = [f"六题网络 F6 估计 {value['day']} 晚间身体精力偏低概率 {pct:.1f}%（短版参考线 {thr}%）"]
        if value.get("short_first"):
            parts.append("达到参考线，可优先短版")
        else:
            parts.append("低于参考线，保持常规版")
        if value.get("retrospective"):
            parts.append("含今日补填昨日记录")
        if value.get("dialogue_fields"):
            names = {"q3": "专注", "q5": "情绪"}
            labels = "、".join(names.get(k, k) for k in value["dialogue_fields"])
            parts.append(f"其中{labels}由对话估计")
        drivers = _top_drivers(item)
        if drivers and not embedded:
            value["top_drivers"] = drivers
            notes = []
            for d in drivers:
                sign = "+" if d["delta_pp"] >= 0 else ""
                cross = "（跨过参考线）" if d["crosses_threshold"] else ""
                notes.append(
                    f"单将昨日{d['label']}从 {d['from_value']} 调至 {d['to_value']}，估计变为 {d['new_probability']*100:.1f}%（{sign}{d['delta_pp']:.2f} 个百分点{cross}）"
                )
            parts.append("单项试算仅反映模型敏感度（非因果）：" + "；".join(notes))
        if not embedded:
            parts.append("排程时若用户未明说长短偏好，请保持 preference=auto 由排程器按预测自动排序")
        value["summary_for_reply"] = "，".join(parts) + "。"
        if not embedded and "observations" in value:
            value["observations_role"] = (
                "个人参照天数计目标日 D 之前 D−2 至 D−29 的体力记录，D−1 六项单独输入。"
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
        rain = max(h["rain"] for h in item["hours"])
        value.update(
            temp_min=min(temps),
            temp_max=max(temps),
            max_rain_pct=rain,
            summary_for_reply=(
                f"{value['city']} {value['day']} {value['start']}–{value['end']} "
                f"（{'Open-Meteo 实时预报' if value['source'] == 'open-meteo' else '示例情景天气'}）："
                f"气温 {min(temps)}–{max(temps)}°C，最高降水概率 {rain}%，"
                f"{'降水风险较高，建议室内' if value.get('wet') else '适合室外活动'}。"
            ),
        )
    else:
        value["summary_for_reply"] = "当前未能获取该时段天气预报，建议优先室内或出行前核实天气。"
    return value


def _plan_summary(view):
    buf = view.get("buffer") or 0
    fb = view.get("finish_by") or view["end"]
    if buf:
        head = f"{view['day']} {view['start']}–{view['end']}（硬截止 {view['end']}，留 {buf} 分钟预留，最迟 {fb} 返回/结束活动）"
    else:
        head = f"{view['day']} {view['start']}–{view['end']}（最晚 {view['end']} 返回）"
    first = view.get("first")
    if not first:
        issue = (view.get("agenda") or {}).get("issue") or "当前时段与约束下无法排入所选活动"
        return f"{head}：暂时排不下（{issue}）。"
    parts = [f"{head}。首选：{first['title']}，净时长 {first['duration']} 分钟，总耗时 {first['total']} 分钟，预计 {first['return_at']} 返回"]
    if first.get("latest_depart"):
        parts[-1] += f"，最晚 {first['latest_depart']} 出发"
    if first.get("latest_leave") and first.get("kind") == "swim":
        parts[-1] += f"，最晚 {first['latest_leave']} 离馆"
    backup = view.get("backup")
    if backup:
        parts.append(f"备选：{backup['title']}，净时长 {backup['duration']} 分钟，预计 {backup['return_at']} 返回")
    if view.get("forecast_used") and view.get("forecast"):
        pct = round(view["forecast"]["probability"] * 100, 1)
        if view.get("changed_by_forecast"):
            parts.append(f"六题精力预测低精力概率 {pct:.1f}%，已优先安排短版")
        else:
            parts.append(f"已参考六题精力预测（{pct:.1f}%），未改变常规排序")
    return "；".join(parts) + "。"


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
    view["constraints"] = {
        k: v
        for k, v in record["facts"].items()
        if not k.startswith("_") and k not in ("day_review", "mood")
    }
    view["forecast"] = energy_view(record.get("energy"), embedded=True)
    view["weather"] = weather_view(record.get("weather"))
    view.update(subset(record, "last_change", "forecast_used", "changed_by_forecast", "cause"))
    view["summary_for_reply"] = _plan_summary(view)
    return view


def _preview_summary(result):
    a, b = result["before"], result["after"]
    btn_note = "界面提供「确认应用」按钮，需用户点击确认后才修改原计划" if result["can_apply"] else "仅供比较，界面无应用按钮，不会修改原计划"
    before_txt = (
        f"{a['title']} {a['duration']} 分钟（{a['return_at']} 返回）" if a.get("title") else "无法排下"
    )
    after_txt = (
        f"{b['title']} {b['duration']} 分钟（{b['return_at']} 返回）" if b.get("title") else "无法排下"
    )
    if b.get("backup"):
        after_txt += f"，备选 {b['backup']['title']} {b['backup']['duration']} 分钟（{b['backup']['return_at']} 返回）"
    return (
        f"假设试算「{result['label']}」（{btn_note}）：可用时长变化 {result['available_delta']} 分钟；"
        f"原首选 {before_txt} → 试算后 {after_txt}。"
    )


def preview_view(trial, current, *, omit_forecast=False):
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
        application="有应用按钮，需本人确认才改动" if trial["can_apply"] else "仅供比较，无应用按钮",
        duration_delta_min=dict(first=delta(a, b), backup=delta(a.get("backup"), b.get("backup"))),
    )
    if omit_forecast:
        result["before"] = {k: v for k, v in a.items() if k != "reason"}
        result.pop("forecast_id", None)
    elif current and current["id"] == trial["base_id"] and current.get("forecast_used"):
        result["forecast_changed_before"] = current["plan"]["model_changes"]
    result["summary_for_reply"] = _preview_summary(result)
    return result


def snapshot(ctx):
    limits = ctx.get("limits", {})
    base = day_value(ctx["day"])
    yesterday = str(base - timedelta(days=1))
    dates = [str(base + timedelta(days=i)) for i in (0, 1)]
    active = plan_view(ctx.get("current"))
    if active and active.get("buffer"):
        active["latest_return"] = active["end"]
    old = ctx.get("previous")
    if (
        active
        and active.get("last_change")
        and old
        and old["day"] == active["day"]
        and not limits.get("skip_forecast")
    ):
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
    return dict(
        today=ctx["day"],
        yesterday=yesterday,
        now=ctx["now"],
        space="personal" if ctx["profile"] == "personal" else "demo",
        active=active,
        plan_forecast_stale=bool(ctx.get("plan_forecast_stale")),
        previous_id=(ctx.get("previous") or {}).get("id"),
        outdated=ctx.get("outdated"),
        preview=None
        if ("skip_forecast" in limits or "skip_weather" in limits)
        else preview_view(ctx.get("preview"), ctx.get("current")),
        feedback_pending=ctx.get("feedback_card"),
        feedback_context=ctx.get("feedback_facts"),
        diary_yesterday=day_summary(ctx, yesterday),
        diary_today=day_summary(ctx, ctx["day"]),
        forecast_eligibility={
            day: eligibility(
                ctx["diary"],
                day,
                entered=ctx["entered"],
                enabled=not limits.get("skip_forecast"),
                allow_retrospective=True,
            )
            for day in dates
        },
        forecast=None if limits.get("skip_forecast") else energy_view(ctx.get("forecast")),
        weather_mode="off" if limits.get("skip_weather") else ctx["settings"]["source"],
        city=ctx["settings"]["city"],
        weather=None if limits.get("skip_weather") else weather_view(ctx.get("weather")),
        **(
            {
                "chat_preferences": for_chat(ctx),
                "chat_preferences_note": "用户自愿共享的长期偏好，仅作软性参考；本轮用户意愿优先，切勿擅自转为 preference=short/long。",
            }
            if for_chat(ctx)
            else {}
        ),
    )


def sources(ctx, text, reply, trace):
    """Track which external/model tools informed a retained turn."""
    used = {r["tool"] for r in trace if r.get("ok") or r.get("cached")}
    active = ctx.get("current") or {}
    plan = active.get("plan", {})
    material = text + "\n" + reply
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
        if r["tool"] == "update_diary" and r["ok"] and "day" in r["summary"]
    }
    ctx["history"].append(
        dict(
            id=ident or token("t"),
            epoch=ctx["epoch"],
            day=ctx["day"],
            subject_day=next(iter(diary_days), ctx["day"]),
            fields=[k for r in trace for k in r["summary"].get("updated_fields", ())],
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
        )
        if limits.get(flag)
    }
    return [
        r
        for r in ctx["history"]
        if r["epoch"] == ctx["epoch"]
        and r["day"] == ctx["day"]
        and not hidden.intersection(r["used_tools"])
    ]


def messages(ctx, text, system):
    expire_weather(ctx)
    state = snapshot(ctx)
    pairs = allowed_pairs(ctx)[-HISTORY_LIMIT:]
    total = sum(len(r["user"]) + len(r["assistant"]) for r in pairs)
    trimmed = False
    while True:
        state["history_limited"] = bool(
            ctx["history_clipped"] or len(pairs) < len(ctx["history"]) or trimmed
        )
        content = dump(dict(state=state, message=text))
        if len(content) + total <= CHAR_BUDGET:
            break
        if pairs:
            oldest = pairs.pop(0)
            total -= len(oldest["user"]) + len(oldest["assistant"])
        elif not trimmed:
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
    """Re-project structured tool results on a late opt-out within the same turn."""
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
        elif kind in ("plan_activity", "update_diary"):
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
                    ):
                        target.pop(field, None)
                if limits.get("skip_weather"):
                    target.pop("weather", None)
            m["content"] = dump(previous)

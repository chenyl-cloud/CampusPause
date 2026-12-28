"""Direct 4+2 diary updates shared by forms and conversation, with per-change undo."""

from copy import deepcopy

from .runtime import BINS, FIELDS, validate_diary
from .scale import bucket
from .state import invalidate, resolve_day, token

BASIC_FIELDS = ("q4", "q2", "q6_7", "q6_6")
DIALOGUE_FIELDS = ("q3", "q5")
FIELD_LABELS = {
    "q4": "体力",
    "q2": "睡眠",
    "q3": "专注",
    "q5": "情绪",
    "q6_7": "活动",
    "q6_6": "社交",
}
BIN_LABELS = ("0分钟", "1–59分钟", "1–2小时", "2–4小时", "4–8小时", "8小时+")


def valid(field, value):
    if field not in FIELDS or type(value) is not int or not 1 <= value <= (6 if field in BINS else 5):
        raise ValueError(f"{field} 需为有效整数档位")
    return value


def row_for(ctx, day):
    return next((r for r in ctx["diary"] if r["day"] == day), None)


def day_summary(ctx, day):
    row = row_for(ctx, day) or {}
    answers = {k: row[k] for k in FIELDS if k in row}
    origins = {k: ctx["origins"].get(day, {}).get(k, "manual") for k in answers}
    missing = [k for k in FIELDS if k not in answers]
    return dict(
        day=day,
        answers=answers,
        origins=origins,
        filled_count=len(answers),
        basic_complete=all(k in answers for k in BASIC_FIELDS),
        complete=len(answers) == len(FIELDS),
        missing=missing,
        entered_at=ctx["entered"].get(day),
    )


def _format_val(field, val):
    return BIN_LABELS[val - 1] if field in BINS else f"{val}"


def _describe_change(ctx, day, updated, dialogue_fields, cleared):
    prefix = "昨天补记" if day < ctx["day"] else "今天回顾"
    parts = []
    if updated:
        items = [f"{FIELD_LABELS[k]} {_format_val(k, updated[k])}" for k in updated]
        tag = "（对话估计）" if set(updated).issubset(set(dialogue_fields)) else ""
        if not tag and dialogue_fields:
            items = [
                f"{FIELD_LABELS[k]} {_format_val(k, updated[k])}"
                + ("（对话估计）" if k in dialogue_fields else "")
                for k in updated
            ]
        parts.append("、".join(items) + tag)
    if cleared:
        parts.append("已清空 " + "、".join(FIELD_LABELS[k] for k in cleared))
    return f"{prefix} · {'；'.join(parts)}" if parts else f"{prefix}已核对"


def apply_update(
    ctx,
    day,
    *,
    values=None,
    adjust=None,
    inferred_fields=(),
    clear_fields=(),
    source="explicit",
    record_undo=True,
):
    day = resolve_day(ctx, day)
    if day > ctx["day"]:
        raise ValueError("回顾只接受今天或昨天")
    values = dict(values or {})
    adjust = dict(adjust or {})
    inferred = [k for k in inferred_fields if k in DIALOGUE_FIELDS]
    clear_list = [k for k in clear_fields if k in FIELDS]

    before_row = deepcopy(row_for(ctx, day))
    before_origins = deepcopy(ctx["origins"].get(day, {}))
    before_entered = ctx["entered"].get(day)

    answers = {k: before_row[k] for k in FIELDS if before_row and k in before_row}
    origins = dict(before_origins)

    # Normalize minutes aliases if supplied.
    for bin_field in BINS:
        min_key = bin_field + "_minutes"
        if min_key in values and values[min_key] is not None:
            values[bin_field] = bucket(values.pop(min_key))
        else:
            values.pop(min_key, None)

    updated = {}
    dialogue_written = []
    kept_user = []
    cleared = []

    for field in clear_list:
        if field in answers:
            answers.pop(field, None)
            origins.pop(field, None)
            cleared.append(field)

    for field, raw in values.items():
        if field not in FIELDS:
            continue
        if raw is None:
            if field in answers:
                answers.pop(field, None)
                origins.pop(field, None)
                cleared.append(field)
            continue
        val = valid(field, raw)
        is_inferred = field in inferred
        existing_origin = origins.get(field)
        # Never let a later dialogue estimate overwrite an explicit or manual score from the user.
        if is_inferred and field in answers and existing_origin in ("manual", "explicit"):
            kept_user.append(field)
            continue
        new_origin = "dialogue" if is_inferred else source
        if answers.get(field) != val or origins.get(field) != new_origin:
            answers[field] = val
            origins[field] = new_origin
            updated[field] = val
            if new_origin == "dialogue":
                dialogue_written.append(field)

    for field, delta in adjust.items():
        if field not in FIELDS:
            continue
        if field not in answers:
            raise ValueError(f"{FIELD_LABELS[field]}尚无旧值，请直接给出具体分数或档位")
        if type(delta) is not int or delta == 0:
            raise ValueError(f"{field} 的相对调整需要非零整数")
        val = valid(field, answers[field] + delta)
        answers[field] = val
        origins[field] = source
        updated[field] = val

    changed = (answers != ({k: before_row[k] for k in FIELDS if before_row and k in before_row})) or (
        origins != before_origins
    )
    undo_id = None
    summary_text = ""

    if changed:
        other_rows = [r for r in ctx["diary"] if r["day"] != day]
        if answers:
            new_row = dict(day=day, **answers)
            diary = sorted(other_rows + [new_row], key=lambda r: r["day"], reverse=True)
            validate_diary(diary)
            ctx["diary"] = diary
            ctx["origins"][day] = origins
            ctx["entered"][day] = ctx["day"]
        else:
            ctx["diary"] = other_rows
            ctx["origins"].pop(day, None)
            ctx["entered"].pop(day, None)
        ctx["drafts"].pop(day, None)
        ctx["focus_day"] = day
        invalidate(ctx, day)
        summary_text = _describe_change(ctx, day, updated, dialogue_written, cleared)
        if record_undo:
            touched = list(dict.fromkeys([*updated.keys(), *cleared]))
            before_vals = {k: (before_row.get(k) if before_row else None) for k in touched}
            before_origs = {k: before_origins.get(k) for k in touched}
            after_vals = {k: answers.get(k) for k in touched}
            after_origs = {k: origins.get(k) for k in touched}
            undo_id = token("u")
            entry = dict(
                id=undo_id,
                day=day,
                touched=touched,
                before_vals=before_vals,
                before_origs=before_origs,
                after_vals=after_vals,
                after_origs=after_origs,
                before_entered=before_entered,
                updated=updated,
                dialogue_fields=dialogue_written,
                cleared=cleared,
                summary=summary_text,
            )
            stack = ctx.setdefault("diary_undo", [])
            stack.append(entry)
            del stack[:-12]
            ctx["last_diary_change"] = dict(
                id=undo_id,
                day=day,
                summary=summary_text,
                dialogue_fields=dialogue_written,
                updated=updated,
            )

    view = day_summary(ctx, day)
    view.update(
        status="ok",
        changed=changed,
        updated_fields=list(updated),
        dialogue_fields=dialogue_written,
        kept_user_fields=kept_user,
        cleared_fields=cleared,
        undo_id=undo_id,
        summary=summary_text,
    )
    return view


def undo_change(ctx, *, undo_id=None, day=None):
    stack = ctx.get("diary_undo") or []
    idx = None
    for i in range(len(stack) - 1, -1, -1):
        item = stack[i]
        if undo_id and item["id"] == undo_id:
            idx = i
            break
        if not undo_id and (not day or item["day"] == day):
            idx = i
            break
    if idx is None:
        raise ValueError("没有可撤回的回顾修改")
    item = stack.pop(idx)
    target_day = item["day"]
    current_row = deepcopy(row_for(ctx, target_day)) or {}
    answers = {k: current_row[k] for k in FIELDS if k in current_row}
    origins = deepcopy(ctx["origins"].get(target_day, {}))

    for k in item.get("touched", ()):
        # If a later undo entry overwrote this field, keep the newer value and chain our prior value to it.
        later = next(
            (s for s in stack[idx:] if s["day"] == target_day and k in s.get("touched", ())),
            None,
        )
        if later is not None:
            later["before_vals"][k] = item["before_vals"][k]
            later["before_origs"][k] = item["before_origs"][k]
            continue
        # Only revert if the field still reflects what this change wrote (value & origin).
        if answers.get(k) != item["after_vals"].get(k) or origins.get(k) != item["after_origs"].get(k):
            continue
        prev_v = item["before_vals"].get(k)
        prev_o = item["before_origs"].get(k)
        if prev_v is None:
            answers.pop(k, None)
            origins.pop(k, None)
        else:
            answers[k] = prev_v
            if prev_o is not None:
                origins[k] = prev_o
            else:
                origins.pop(k, None)

    other_rows = [r for r in ctx["diary"] if r["day"] != target_day]
    if answers:
        new_row = dict(day=target_day, **answers)
        diary = sorted(other_rows + [new_row], key=lambda r: r["day"], reverse=True)
        validate_diary(diary)
        ctx["diary"] = diary
        ctx["origins"][target_day] = origins
        later_day = next((s for s in stack[idx:] if s["day"] == target_day), None)
        if later_day is not None:
            later_day["before_entered"] = item.get("before_entered")
        elif item.get("before_entered"):
            ctx["entered"][target_day] = item["before_entered"]
        elif target_day not in ctx["entered"]:
            ctx["entered"][target_day] = ctx["day"]
    else:
        ctx["diary"] = other_rows
        ctx["origins"].pop(target_day, None)
        ctx["entered"].pop(target_day, None)
    if (ctx.get("last_diary_change") or {}).get("id") == item["id"]:
        ctx["last_diary_change"] = None
    for turn in ctx.get("turns", []):
        dc = turn.get("diary_change")
        if dc and dc.get("id") == item["id"]:
            dc["undone"] = True
    invalidate(ctx, target_day)
    out = day_summary(ctx, target_day)
    out.update(status="ok", restored=True, undone_id=item["id"])
    return out


def form_save(ctx, body):
    day = body.get("day")
    values = body.get("values")
    if not isinstance(values, dict) or not values:
        raise ValueError("请先填写至少一项回顾记录")
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise ValueError("请核对表单项目")
    return apply_update(ctx, day, values=values, source="manual", record_undo=True)

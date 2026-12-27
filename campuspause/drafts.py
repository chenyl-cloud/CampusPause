"""Session-only, date-scoped drafts and single-use links to tentative plans."""

import re
import secrets
from datetime import timedelta

from .guard import normalize
from .notes import DURATIONS, RATINGS, extract_draft
from .runtime import day_value

_STATE = (
    "drafts",
    "draft_changes",
    "draft_versions",
    "paused",
    "undated",
    "resume_note",
    "tentative",
    "draft_target",
)
_DATE = re.compile("今天|昨天|昨晚|昨日|今日|今晚|明天|明日|前天|上周|下周|后天")
_PAUSE = re.compile(
    r"(?:我|先|暂时|这次|请|今天){0,3}(?:跳过|略过|暂停|收起)(?:今天的?|昨天的?)?(?:精力)?(?:日记|草稿)(?![、及和或跟])"
)


def reset(ctx):
    for key in _STATE:
        ctx.pop(key, None)
    for t in ctx["turns"]:
        t.pop("draft", None)


def detach(ctx):
    ctx.pop("tentative", None)
    ctx.pop("draft_target", None)


def _close_card(ctx, day):
    for past in ctx["turns"]:
        if (past.get("draft") or {}).get("day") == day:
            past.pop("draft", None)
            if past.get("kind") == "diary":
                past["reply"] = "草稿已收起，尚未写入新记录。"


def close(ctx, day, *, discard):
    _close_card(ctx, day)
    if ctx.get("resume_note", {}).get("day") == day:
        ctx.pop("resume_note")
    if discard:
        for name in ("drafts", "draft_changes", "draft_versions", "paused"):
            ctx.get(name, {}).pop(day, None)
    elif day in ctx.get("drafts", {}):
        ctx.setdefault("paused", {})[day] = True
    if (ctx.get("tentative") or {}).get("day") == day or ctx.get("draft_target") == day:
        detach(ctx)


def _day(ctx, text):
    delta = int("昨" in text)
    return str(day_value(ctx["day"]) - timedelta(days=delta))


def command(ctx, text):
    """Return (remaining request, status message, draft). No commands run on quotes."""
    s = re.sub(r"\s+", "", normalize(text)).strip(",。!?;")
    # Resolve a short answer only for one conflict on the immediately preceding card.
    choice = re.fullmatch(
        r"(?:就|请|还是)?(用新值|用新的|选新的|保留原值|用原来的|按原来的)(?:吧)?", s
    )
    if choice:
        last = ctx["turns"][-1] if ctx["turns"] else {}
        day = (last.get("draft") or {}).get("day")
        waiting = unresolved(ctx, day)
        if not waiting and choice[1] not in ("用新值", "保留原值"):
            return text, "", None
        if len(waiting) != 1 or day in ctx.get("paused", {}):
            return "", "请在对应日期的草稿中逐项选择，核对后再保存。", None
        if "?" in normalize(text):
            return "", "", ctx["drafts"][day].copy()
        field, (old, new) = next(iter(waiting.items()))
        return (
            "",
            "",
            update(ctx, {"day": day, field: new if "新" in choice[1] else old}, confirmed=True),
        )
    if ctx.get("undated") and re.fullmatch(
        r"(?:是|算|记到|记在|补记|就是)?(?:今天|昨天|昨日|今日|昨晚|今晚)(?:的|吧|的日记|的回顾)?",
        s,
    ):
        row = dict(ctx.pop("undated"), day=_day(ctx, s))
        if row["day"] in ctx.get("paused", {}):
            ctx["resume_note"] = row
            return "", paused_prompt(ctx), None
        return "", "", update(ctx, row)
    command = re.fullmatch(
        r"(?:请|帮我|我想)?(放弃|删除|丢弃|继续|恢复|继续填写)(今天|昨天)?的?(?:日记草稿|日记|草稿)",
        s,
    )
    pause = _PAUSE.match(s)
    if not (command or pause):
        return text, "", None
    rows = ctx.get("drafts", {})
    phrase = command[0] if command else pause[0]
    day = (
        _day(ctx, phrase)
        if _DATE.search(phrase)
        else next(iter(rows), None)
        if len(rows) == 1
        else None
    )
    ctx.pop("undated", None)
    if command:
        if day is None and len(rows) > 1:
            return "", "要操作哪天的草稿？请说“继续今天的日记”或指定昨天。", None
        if day not in rows:
            return "", "没有对应的未保存草稿。已保存的日记没有变化。", None
        if command[1] in ("继续", "恢复", "继续填写"):
            return "", "", resume(ctx, day)
        close(ctx, day, discard=True)
        return "", "已放弃这份草稿，已保存的日记没有变化。", None
    for d in rows:
        if not day or d == day:
            close(ctx, d, discard=False)
    return s[pause.end() :].strip(",。!?;"), "已跳过日记，未保存的内容不会参与预测。", None


def resume(ctx, day):
    if ctx.get("resume_note", {}).get("day") == day:
        return update(ctx, ctx.pop("resume_note"))
    ctx.get("paused", {}).pop(day, None)
    _close_card(ctx, day)
    return ctx["drafts"][day].copy()


def paused_prompt(ctx):
    day = "今天" if ctx["resume_note"]["day"] == ctx["day"] else "昨天"
    return f"{day}的草稿已暂停。要补上这部分，请说“继续{day}的日记”。"


def collect(ctx, note):
    if not note:
        return None
    note = re.sub("记下", "记一下", note)
    dated = _DATE.search(note)
    row = extract_draft(note, ctx["day"], allow_duration=True)
    if row is None:
        return None
    ctx.pop("resume_note", None)
    if not dated:
        active = [d for d in ctx.get("drafts", {}) if d not in ctx.get("paused", {})]
        values = extract_draft("今天," + note, ctx["day"], allow_duration=True) or {}
        values.pop("day", None)
        if len(active) != 1:
            if values:
                ctx["undated"] = values
            return {}
        row = dict(values, day=active[0])
    if not row:
        ctx.pop("undated", None)
        return {}
    day = row["day"]
    if day in ctx.get("paused", {}) and not re.search(r"继续|恢复|重新记", note):
        ctx["resume_note"] = row
        return {}
    ctx.pop("undated", None)
    return update(ctx, row, note=note)


_NAMES = {
    "q2": "睡眠质量",
    "q3": "专注程度",
    "q4": "身体精力",
    "q5": "情绪精力",
    "q6_6": "社交时长",
    "q6_7": "运动时长",
}
_BINS = ("", "无", "不足 1 小时", "1 到 2 小时", "2 到 4 小时", "4 到 8 小时", "超过 8 小时")


def unresolved(ctx, day):
    row = ctx.get("drafts", {}).get(day, {})
    return {
        k: v for k, v in ctx.get("draft_changes", {}).get(day, {}).items() if row.get(k) == v[0]
    }


def conflict_prompt(ctx, day):
    def label(k, value):
        return _BINS[value] if k in DURATIONS else f"{value} 分"

    changes = unresolved(ctx, day)
    if not changes:
        return ""
    details = "；".join(
        f"{_NAMES[k]}之前是{label(k, a)}，这次是{label(k, b)}" for k, (a, b) in changes.items()
    )
    if len(changes) == 1:
        return details + "。用哪个？可以说“保留原值”或“用新值”，核对后再保存。"
    return details + "。这几项先保留原值，请在草稿里逐项核对。"


def explicit_edit(note, k):
    # A correction belongs only to the field it qualifies.
    name = RATINGS.get(k) or DURATIONS[k]
    # A dated, explicit activity total is a new measurement for that day.
    # A loose follow-up or a contradictory self-rating needs confirmation.
    if k in DURATIONS and re.search(rf"(?:今天|昨天|今日|昨日)(?:没有|没)?(?:{name})", note):
        return True
    edit = r"(?:改为|改成|改到|其实是|应该是|实际上是|才是|更正为|填错了?|写错了?|记错了?)"
    return bool(re.search(rf"(?:{name}){edit}|{edit}(?:今天|昨天)?(?:{name})", note))


def update(ctx, row, *, note="", confirmed=False):
    day = row["day"]
    _close_card(ctx, day)
    ctx.get("paused", {}).pop(day, None)
    rows = ctx.setdefault("drafts", {})
    old = rows.get(day, {})
    pending = ctx.setdefault("draft_changes", {}).setdefault(day, {})
    merged = old.copy()
    for k, v in row.items():
        if k in old and old[k] != v:
            pending[k] = [old[k], v]
            if not confirmed and not explicit_edit(note, k):
                continue
        elif k in pending and v == pending[k][0]:
            pending.pop(k)
        merged[k] = v
    rows[day] = merged
    version = secrets.token_hex(8)
    ctx.setdefault("draft_versions", {})[day] = version
    link = ctx.get("tentative")
    if link and link["day"] == day and link["plan"] == ctx.get("current"):
        link["version"] = version
    return rows[day].copy()


def associate(ctx, turn, mixed):
    """Only the plan from the request bearing this draft can be auto-refreshed."""
    if turn.get("preview") or turn["kind"] in ("safety", "blocked", "cancel", "confirm"):
        detach(ctx)
        return
    note = turn.get("draft")
    if note and mixed and note["day"] == ctx["day"]:
        ctx["draft_target"] = note["day"]
    if turn["kind"] == "clarify":
        return
    if turn.get("plan"):
        day = ctx.pop("draft_target", None)
        plan = turn["plan"]
        ctx.pop("tentative", None)
        if (
            day
            and day in ctx.get("drafts", {})
            and day not in ctx.get("paused", {})
            and ctx["current"]
            and plan["id"] == ctx["current"]
            and plan["day"] == str(day_value(day) + timedelta(days=1))
            and not ctx["facts"].get("skip_forecast")
            and ctx["settings"]["mode"] != "off"
        ):
            ctx["tentative"] = dict(day=day, plan=plan["id"], version=ctx["draft_versions"][day])
            turn["provisional"] = True
            turn["reply"] += " 这是暂定安排，未用草稿评分。确认保存今天的日记后会重新核算。"
    elif turn["kind"] != "diary" and not ctx.get("period_window"):
        ctx.pop("draft_target", None)


def eligible(ctx, day):
    link = ctx.get("tentative")
    if (
        not link
        or ctx["day"] != day
        or link["day"] != day
        or link["version"] != ctx.get("draft_versions", {}).get(day)
        or day in ctx.get("paused", {})
        or link["plan"] != ctx["current"]
        or ctx["facts"].get("when") != "tomorrow"
        or ctx["settings"]["mode"] == "off"
        or ctx["facts"].get("skip_forecast")
    ):
        return None
    return next(
        (
            t
            for t in reversed(ctx["turns"])
            if (t.get("plan") or {}).get("id") == ctx["current"]
            and t.get("provisional")
            and t["plan"]["day"] == str(day_value(day) + timedelta(days=1))
        ),
        None,
    )

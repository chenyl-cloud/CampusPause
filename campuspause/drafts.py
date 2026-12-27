"""Session-only, date-scoped drafts and single-use links to tentative plans."""

import re
import secrets
from datetime import timedelta

from .guard import normalize
from .notes import (
    DURATIONS,
    RATINGS,
    extract_draft,
    duration_events,
    bucket,
    normalize_durations,
    LENGTH,
    minutes_of,
)
from .runtime import day_value

_STATE = (
    "focus",
    "skipped",
    "segments",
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
    if ctx.get("focus", {}).get("day") == day:
        ctx.pop("focus", None)
    if discard:
        ctx.get("skipped", {}).pop(day, None)
    _close_card(ctx, day)
    if ctx.get("resume_note", {}).get("day") == day:
        ctx.pop("resume_note")
    if discard:
        for name in ("drafts", "draft_changes", "draft_versions", "paused", "segments"):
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
        events = row.pop("_events", [])
        if row["day"] in ctx.get("paused", {}):
            ctx["resume_note"] = row
            return "", paused_prompt(ctx), None
        _amounts(ctx, row, "", events)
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


def _amounts(ctx, row, note, events=None):
    """One episode is a preview. Multiple or overlapping episodes require a total."""
    day = row["day"]
    events = duration_events(note) if events is None else events
    old = ctx.get("segments", {}).get(day, {})
    final = re.search("两项都是全天|都是全天总数|两项都是总数", note)
    correction = re.search(
        r"(?:更正|说少了|说多了|说错了)[,，]?(?:是|为|改为)?(" + LENGTH + r")$",
        normalize_durations(note.strip("。!?")),
    )
    if not events and not (old and (final or correction)):
        return
    pending = ctx.setdefault("segments", {}).setdefault(day, {})
    draft = ctx.get("drafts", {}).get(day, {})
    saved = next((r for r in ctx["diary"] if r["day"] == day), {})
    # In a daily form dictated as named fields, "社交 1 小时" is an
    # answer, unlike "午休聊了 1 小时". Never infer this from a date alone.
    dictation = (
        (re.search("日记|回顾|问卷", note) or day in ctx.get("drafts", {}))
        and set(row).intersection(RATINGS)
        and not re.search("午休|刚才|早上|上午|下午|晚上|中午|又|另外|后来|这次|一段|刚刚", note)
    )
    for key, n, total, span in events:
        label = "社交" if key == "q6_6" else "(?:运动|身体活动)"
        if (
            dictation
            and key not in pending
            and key not in draft
            and key not in saved
            and sum(e[0] == key for e in events) == 1
            and re.search(
                r"(?:^|[,、;。])" + label + r"(?:时长)?(?=[0-9半])" + LENGTH + r"(?=$|[,、;。])",
                normalize_durations(note),
            )
        ):
            total = True
        if total:
            row[key] = bucket(n)
            pending.pop(key, None)
            continue
        item = pending.setdefault(
            key,
            dict(
                minutes=[],
                spans=[],
                unit="min",
                ambiguous=key in saved or key in draft,
            ),
        )
        item["minutes"].append(n)
        item["spans"].append(list(span))
        item["ambiguous"] |= len(item["minutes"]) > 1 or bool(re.search("散步聊天|边走边聊", note))
        # Segments are evidence for the form, never an answer by themselves.
        row.pop(key, None)
        if item["ambiguous"]:
            if key in draft:
                draft.pop(key)
                ctx.get("draft_changes", {}).get(day, {}).pop(key, None)
    if correction:
        match = re.fullmatch(LENGTH, correction[1])
        n = minutes_of(match)
        keys = {ev[0] for ev in events} or set(pending)
        if n is not None and len(keys) == 1:
            k = next(iter(keys))
            if any(ev[2] for ev in events):
                row[k] = bucket(n)
            elif k in pending:
                pending[k]["minutes"][-1] = n
        elif len(keys) > 1:
            for k in keys:
                if k in pending:
                    pending[k]["ambiguous"] = True
                draft.pop(k, None)
    if final:
        for k, item in list(pending.items()):
            if not item["ambiguous"]:
                row[k] = bucket(item["minutes"][0])
                del pending[k]


def collect(ctx, note, clauses=()):
    if not note:
        return None
    note = re.sub("记下", "记一下", note)
    dated = _DATE.search(note)
    row = extract_draft(note, ctx["day"], allow_duration=True)
    if row is None and "没有步行和其他活动" in note:
        row = {"day": _day(ctx, note), "q6_7": 1} if dated else {}
    if row is None:
        if not (ctx.get("segments") and re.search("都是全天|都是总数|说少了|说多了|更正", note)):
            return None
        row = {}
    ctx.pop("resume_note", None)
    if not dated:
        active = [d for d in ctx.get("drafts", {}) if d not in ctx.get("paused", {})]
        values = extract_draft("今天," + note, ctx["day"], allow_duration=True) or {}
        values.pop("day", None)
        if len(active) != 1:
            if events := duration_events(note):
                values["_events"] = events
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
    events = [
        (k, n, total, (c.start, c.end))
        for c in clauses
        for k, n, total, _ in c.events
        if c.purpose == "record" or (c.purpose == "chat" and not c.evidence)
    ]
    _amounts(ctx, row, note, events if events and "全天" not in note else None)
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
        keys = [
            _NAMES[k]
            for k, item in ctx.get("segments", {}).get(day, {}).items()
            if item["ambiguous"]
        ]
        return f"这一天的{keys[0]}一共多久？也可以跳过。" if keys else ""
    details = "；".join(
        f"{_NAMES[k]}之前是{label(k, a)}，这次是{label(k, b)}" for k, (a, b) in changes.items()
    )
    if len(changes) == 1:
        return details + "。用哪个？可以说“保留原值”或“用新值”，核对后再保存。"
    return details + "。这几项先保留原值，请在草稿里逐项核对。"


def explicit_edit(note, k):
    # A correction belongs only to the field it qualifies.
    name = RATINGS.get(k) or DURATIONS[k]
    # A confirmed total is a new measurement for that day.
    # A loose follow-up or a contradictory self-rating needs confirmation.
    if k in DURATIONS and re.search(
        rf"全天|没有步行和其他活动|(?:今天|昨天|今日|昨日)(?:没有|没)?(?:{name})", note
    ):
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


def prepare(ctx, turn, text, question, guard, trial):
    """Apply local draft and permission commands before a route can be proposed."""
    from .clauses import split_message
    from .guard import mentions_rating, trial_permissions
    from .intent import self_statement, opt_outs
    from .notes import without_diary_request

    request, status, draft = question, "", None
    if not (guard or trial):
        from .review import handle

        request, status, draft = handle(ctx, turn, question) or command(ctx, question)
    else:
        ctx.pop("focus", None)
    refusals = opt_outs(trial_permissions(question) if trial else request) if request else {}
    if "skip_forecast" in refusals or trial:
        detach(ctx)
    if refusals:
        ctx["facts"].update(refusals)
        if guard:
            ctx["current"] = None
    if re.search("这项不打分", request) and re.search("步行|走去|交流|社交", request):
        from .review import _hint

        target = _hint(re.split("[，,。]", request.split("这项不打分")[0].rstrip("，,。"))[-1])
        if target:
            ctx.setdefault("skipped", {}).setdefault(_day(ctx, request), []).append(target)
        request = re.sub(r"[^，,。]*[，,]这项不打分", "", request)
    before = request
    request = without_diary_request(request) if request else ""
    # The original message has already been checked for whole-turn vetoes.
    declined = before != request
    local_rating = declined or mentions_rating(text)
    parts = None
    if request and not (guard or trial or declined):
        parts = split_message(request, continuing=bool(ctx.get("drafts")))
        if (
            ctx.get("segments")
            and re.search("都是全天|都是总数|说少了|说多了|更正.*分钟", request)
            and not parts.diary
        ):
            parts.diary = request
            parts.local = True
        if parts.mixed or parts.live:
            request = parts.request or parts.live
        if parts.live or parts.diary:
            turn["question"] = "涉及个人记录（仅本机处理）"
    if local_rating:
        # A rating such as “精力只有3分” is not a three-minute opening.
        request = re.sub(
            r"(?:身体精力|精力|体力|心情|情绪|睡眠|专注)[^，,。！？;!?]{0,10}?[0-5一二两三四五]分(?!钟)",
            "",
            request,
        )
    if local_rating and guard != "credentials":
        turn["question"] = "涉及个人日记（仅本机处理）"
    if parts and parts.diary:
        draft = collect(ctx, self_statement(parts.diary), parts.clauses)
    if draft:
        waiting = unresolved(ctx, draft["day"])
        if len(waiting) == 1:
            from .review import DialogueFocus

            DialogueFocus("conflict", draft["day"], next(iter(waiting))).bind(ctx)
        elif not waiting and not turn.get("review_prompt") and not (parts and parts.mixed):
            from .review import DialogueFocus

            segments = ctx.get("segments", {}).get(draft["day"], {})
            ambiguous = [k for k, v in segments.items() if v["ambiguous"]]
            if ambiguous:
                DialogueFocus("review", draft["day"], ambiguous[0]).bind(ctx)
    if status:
        turn["question"] = "管理本机日记草稿"
    return request, status, draft, refusals, declined, local_rating, parts

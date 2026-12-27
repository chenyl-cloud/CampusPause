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
    "_total_minutes",
    "_reference_issue",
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
        for name in (
            "drafts",
            "draft_changes",
            "draft_versions",
            "paused",
            "segments",
            "_total_minutes",
            "_reference_issue",
        ):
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


_GROUP = re.compile(
    r"(?:上面|前面|刚才|刚刚|之前)?(?:的)?(?:那|这|前)?(?:两|二|2|一|1)(?:个)?(?:段|项|条|个|次)"
    r"[^。!?;]{0,9}(?:全天|整天|总量|总时长|总数)|(?:这|那)?(?:两|2)项都是总数"
)
_CORRECTION = re.compile(
    r"更正|改为|改成|改到|说少了|说多了|说错了|记错了|不对|才是|其实是|那一?项是"
)


def references_total(s):
    return bool(
        _GROUP.search(s)
        and not re.search(
            r"不是|不算|并非|没有|还没|没到|别|不确定|如果|假如|[?？]|是否|[吗么]", s
        )
    )


def _amounts(ctx, row, note, events=None, *, excluded=()):
    """Resolve scope and references against one day, before projecting any bins."""
    day = row["day"]
    old = ctx.get("segments", {}).get(day, {})
    draft = ctx.get("drafts", {}).get(day, {})
    saved = next((r for r in ctx["diary"] if r["day"] == day), {})
    events = [
        e for e in (duration_events(note) if events is None else events) if e[0] not in excluded
    ]
    ctx.get("_reference_issue", {}).pop(day, None)
    # A reference binds only to the currently live, unsuperseded evidence.
    final = references_total(note)
    correction = re.search(
        r"(?:更正|说少了|说多了|说错了|不对)[,，]?(?:是|为|改为)?(" + LENGTH + r")$",
        normalize_durations(note.strip("。!?")),
    )
    if not events and not final and not correction and not set(row).intersection(DURATIONS):
        return
    pending = ctx.setdefault("segments", {}).setdefault(day, {})
    totals = ctx.setdefault("_total_minutes", {}).setdefault(day, {})

    def commit(key, n):
        row[key] = bucket(n)
        totals[key] = n
        pending.pop(key, None)

    for key in set(row).intersection(DURATIONS):
        if not any(e[0] == key for e in events):
            pending.pop(key, None)
            totals.pop(key, None)
    if final:
        n = 2 if re.search(r"(?:两|二|2)(?:个)?(?:段|项|条|个|次)", note) else 1
        valid = (
            len(old) == n
            and not events
            and not excluded
            and not unresolved(ctx, day)
            and all(
                not item["ambiguous"]
                and len(item["minutes"]) == 1
                and item.get("version") == ctx.get("draft_versions", {}).get(day)
                for item in old.values()
            )
        )
        if valid:
            for key, item in list(old.items()):
                commit(key, item["minutes"][0])
        else:
            ctx.setdefault("_reference_issue", {})[day] = (
                "我只找到了一个时长片段，另一段是哪项活动、多久？"
                if n == 2 and sum(len(item["minutes"]) for item in old.values()) == 1
                else "这几段还不能分别对应到全天。请按项目说一下全天各有多久。"
            )
    dictation = (re.search("日记|回顾|问卷", note) or day in ctx.get("drafts", {})) and set(
        row
    ).intersection(RATINGS)
    for key, n, total, span in events:
        label = "社交" if key == "q6_6" else "(?:运动|身体活动)"
        part = note[slice(*span)]
        named = bool(
            re.fullmatch(label + r"(?:时长)?" + LENGTH, normalize_durations(part))
            and "了" not in part
        )
        if (
            dictation
            and named
            and key not in pending
            and key not in draft
            and key not in saved
            and sum(e[0] == key for e in events) == 1
        ):
            total = True
        correcting = bool(_CORRECTION.search(part))
        if total or correcting and key in totals and key not in pending:
            commit(key, n)
            continue
        if correcting and key in pending and len(pending[key]["minutes"]) == 1:
            pending.pop(key)
        item = pending.setdefault(
            key,
            dict(
                minutes=[], spans=[], ids=[], unit="min", ambiguous=key in saved or key in draft
            ),
        )
        item["minutes"].append(n)
        item["spans"].append(list(span))
        item["ids"].append(secrets.token_hex(8))
        item["ambiguous"] |= len(item["minutes"]) > 1 or bool(
            re.search("散步聊天|边走边聊", part)
        )
        row.pop(key, None)
        if item["ambiguous"] and key in draft:
            draft.pop(key)
            totals.pop(key, None)
            ctx.get("draft_changes", {}).get(day, {}).pop(key, None)
    if correction:
        n = minutes_of(re.fullmatch(LENGTH, correction[1]))
        keys = {e[0] for e in events} or set(pending) - set(excluded)
        if n is not None and len(keys) == 1:
            key = next(iter(keys))
            if any(e[2] for e in events):
                commit(key, n)
            elif key in pending and len(pending[key]["minutes"]) == 1:
                item = pending[key]
                item["minutes"][0] = n
                item["ids"][0] = secrets.token_hex(8)
        elif len(keys) > 1:
            for key in keys:
                if key in pending:
                    pending[key]["ambiguous"] = True


def collect(ctx, note, clauses=()):
    if not note:
        return None
    note = re.sub("记下", "记一下", note)
    dated = _DATE.search(note)
    row = extract_draft(note, ctx["day"], allow_duration=True)
    if row is None and "没有步行和其他活动" in note:
        row = {"day": _day(ctx, note), "q6_7": 1} if dated else {}
    if row is None:
        if not (
            ctx.get("segments")
            and (references_total(note) or re.search("说少了|说多了|更正", note))
        ):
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
    _amounts(ctx, row, note)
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
    if not changes and (problem := ctx.get("_reference_issue", {}).get(day)):
        return problem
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
    if k in DURATIONS:
        return references_total(note) or any(
            field == k and (daily or _CORRECTION.search(note[slice(*span)]))
            for field, _, daily, span in duration_events(note)
        )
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
    for item in ctx.get("segments", {}).get(day, {}).values():
        item["version"] = version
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
    refused = set()
    if not (guard or trial):
        from .review import handle, separate

        review_text, action = separate(ctx, turn, question)
        refused = turn.get("_refused", set())
        if review_text and review_text.strip(",，。！!?？;； "):
            request, status, draft = handle(ctx, turn, review_text) or command(ctx, review_text)
        else:
            request = ""
        turn.pop("_review_action", None)
        turn.pop("_refused", None)
        if refused:
            turn["question"] = "跳过回顾项目（仅本机）"
            if not draft and (not request or _DATE.fullmatch(request)):
                request, status = "", "好，这次没记下这一项。"
                turn["declined_answer"] = True
                ctx.pop("focus", None)
        if action:
            request = action
            turn["question"] = "回顾中调整安排（仅本机）"
            turn["review_edit"] = True
            ctx.pop("focus", None)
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
            and (references_total(request) or re.search("说少了|说多了|更正.*分钟", request))
            and not parts.diary
        ):
            parts.diary = request
            parts.local = True
        if parts.mixed or parts.live:
            request = parts.request or parts.live
        if parts.live or parts.diary:
            turn["question"] = "涉及个人记录（仅本机处理）"
    if turn.get("review_edit") or (refused and request and not draft):
        from .clauses import Parts

        # A scoped refusal removes only the declined answer. Keep other
        # fields (and any date clarification) in the local diary path.
        if parts and parts.diary and not turn.get("review_edit"):
            parts.local = parts.no_external = True
            parts.public = ""
        else:
            parts = Parts(request, mixed=True, local=True, no_external=True)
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
    if draft and _CORRECTION.search(question) and not (parts and parts.mixed):
        totals = ctx.get("_total_minutes", {}).get(draft["day"], {})
        details = [
            f"{_NAMES[key]}改成了 {n} 分钟"
            for key, n, _, _ in duration_events(question)
            if totals.get(key) == n and key in draft and not unresolved(ctx, draft["day"])
        ]
        if details:
            turn["review_prompt"] = "，".join(details) + "。还在草稿里，没保存。"
    if status:
        turn["question"] = "管理本机日记草稿"
    return request, status, draft, refusals, declined, local_rating, parts

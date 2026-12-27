"""Local conversational questionnaire. Only explicit answers change a draft."""

from __future__ import annotations

from dataclasses import dataclass, asdict
import re
import secrets

from . import drafts
from .guard import normalize, mentions_rating, mentions_measurement
from .notes import (
    DIGITS,
    DURATIONS,
    LENGTH,
    RATINGS,
    _OTHER,
    self_report,
    unquoted,
    without_diary_request,
    duration_events,
    bucket,
    extract_draft,
    minutes_of,
    normalize_durations,
)

_START = re.compile(
    r"(?:一起|来|开始|想|我来)?做(?:一下)?(?:今天|昨天)?的?(?:日记回顾|问卷|回顾)|先问我(?:身体精力|体力|睡眠|专注|情绪)|边聊边记|边聊边填|聊着记|(?:带我|陪我|帮我|开始|想|来|继续|恢复|接着|做一下|做个|填(?:写|一下)?)(?:一起)?(?:今天|昨天)?的?(?:回顾|问卷|日记|草稿)|(?:今天|昨天)(?:的)?(?:回顾|问卷)(?:吧|开始|怎么填)?$"
)
_STOP = re.compile(
    r"先到这|先不问|先别问|(?:不用|别|不要|不必)(?:再|继续)?问|不想继续|先停|先这样|就到这|结束回顾|停一下|不问了|不填了|不想答了|停止提问"
)
_REFUSE = re.compile(
    r"(?:不希望|不想|别|不要|不必|无需|不用|不许|先不|不)(?:再|继续)?(?:让你)?(?:[帮给替为]我|把这一?项)?(?:记(?!住我说)|留(?:下|在草稿)|填入|写入|记录|录入|打分)"
)
_SKIP = re.compile(r"略过|跳过|这[题项]不(?:打分|答|记|填)|不回答|说不准|不想答|下一题|先不填")
_SWITCH = re.compile(
    r"聊电影|聊点别的|换个话题|先听|讲.{0,2}笑话|开场白|帮我改|(?:安?排|规划|天气|预测|改约|时段|空档)|几点|怎么跟|(?:想|要|准备|换成|改成)(?:听歌|看书|打羽毛球)|\d[:点时]|想去"
)
_SCORE = re.compile(
    r"(?:我(?:选|给|打)?|就是|大概|给|选|算|填|打|改成|改为|改到|是|第)*([1-5一二两三四五])(?:分(?!钟)|档)?(?:吧|好了)?$"
)
_LABELS = {"很低": 1, "较低": 2, "一般": 3, "较高": 4, "很高": 5}
_HINTS = {
    "q3": "走神|读不进|看不进|断线|注意力|专注|思绪|集中不了",
    "q2": "睡眠|睡得|睡觉|没睡|失眠",
    "q5": "情绪|心情|情感",
    "q4": "体力|身体|疲惫|累|精力|没电|充电",
    "q6_6": "社交|交流|聊天",
    "q6_7": "运动|走路|散步|锻炼",
}
_ASK = {
    "q4": "回想{day}一整天，你的身体精力大概在哪一档？",
    "q2": "在{day}这份回顾里，你想怎么评睡眠质量？",
    "q3": "{day}一整天，你觉得自己的专注程度怎么样？",
    "q5": "回看{day}一整天，情绪上的精力怎么样？",
    "q6_6": "{day}跟人交流一共大概多久？",
    "q6_7": "走路、锻炼都算上，{day}一共活动了多久？",
}
_MEANING = {
    "q2": "评的是睡眠质量，睡了多久和睡得好不好可以分开看。",
    "q3": "想想一整天做事时，注意力集中起来容易吗？",
    "q4": "看的是一整天身体有没有劲，和此刻累不累可以不一样。",
    "q5": "想想全天在情绪上有没有余力应对事情，一次争执不能代表整天。",
    "q6_6": "把当天和人交流的时间算在一起，同一段时间只算一次。",
    "q6_7": "包括日常走路和锻炼，同一段时间只算一次。",
}


@dataclass
class DialogueFocus:
    task: str
    day: str = ""
    field: str = ""
    version: str = ""
    question: str = ""
    plan: str | None = None

    def bind(self, ctx):
        self.version = ctx.get("draft_versions", {}).get(self.day, "")
        self.question = secrets.token_hex(6)
        self.plan = ctx["current"]
        ctx["focus"] = asdict(self)


def _hint(s):
    return next((key for key, pattern in _HINTS.items() if re.search(pattern, s)), "")


def _answer(field, part):
    if field in RATINGS:
        m = _SCORE.fullmatch(part)
        return int(m[1].translate(DIGITS)) if m else _LABELS.get(part)
    if field in DURATIONS:
        m = re.fullmatch("第?([1-6一二两三四五六])档", part)
        if m:
            return int(m[1].translate(str.maketrans("一二两三四五六", "1223456")))
        if part in ("完全没有", "全天没有", "没有步行和其他活动", "零分钟", "无"):
            return 1
        m = re.fullmatch(LENGTH, normalize_durations(part))
        if m and part not in ("没有", "没"):
            return bucket(minutes_of(m))
    return None


def _prompt(ctx, day, hint="", prefix=""):
    row = ctx["drafts"][day]
    saved = next((r for r in ctx["diary"] if r["day"] == day), {})
    skipped = ctx.get("skipped", {}).get(day, [])
    waiting = drafts.unresolved(ctx, day)
    if ctx.get("_reference_issue", {}).get(day) and not waiting:
        DialogueFocus("check", day).bind(ctx)
        return drafts.conflict_prompt(ctx, day)
    if waiting:
        field = next(iter(waiting)) if len(waiting) == 1 else ""
        DialogueFocus("conflict", day, field).bind(ctx)
        return drafts.conflict_prompt(ctx, day)
    unknown = [k for k, item in ctx.get("segments", {}).get(day, {}).items() if item["ambiguous"]]
    order = [*unknown, hint, *_ASK]
    field = next(
        (
            k
            for k in order
            if k and k not in skipped and (k in unknown or k not in {**saved, **row})
        ),
        "",
    )
    if not field:
        DialogueFocus("check", day).bind(ctx)
        return (
            "这份草稿可以核对了，点保存后才会使用。"
            if row.get("q4") or saved.get("q4")
            else "先留在草稿里。以后想保存时再补身体精力就行。"
        )
    DialogueFocus("review", day, field).bind(ctx)
    name = "今天" if day == ctx["day"] else "昨天"
    question = _ASK[field].format(day=name)
    if field in RATINGS:
        if not row.keys() - {"day"} and not skipped:
            question += " 1 很低、2 较低、3 一般、4 较高、5 很高，也可以跳过。"
    else:
        question += " 可以直接说全天的时长，或跳过。"
    return prefix + question


def _two_days(ctx, s):
    matches = list(re.finditer(r"昨天|昨日|今天|今日", s))
    if not matches or len({drafts._day(ctx, m[0]) for m in matches}) != 2:
        return None
    fields = {}
    amounts = {}
    last = ""
    for i, m in enumerate(matches):
        part = s[m.end() : matches[i + 1].start() if i + 1 < len(matches) else None].strip(
            ",。;!?的"
        )
        if not self_report(part) or re.search("别人|如果|不是|没说|假如|我同学", part):
            return None
        day = drafts._day(ctx, m[0])
        amounts[day] = drafts.duration_events(part)
        row = extract_draft(m[0] + part, ctx["day"], allow_duration=True) or {}
        keys = set(row) - {"day"}
        if len(keys) == 1:
            last = next(iter(keys))
        elif row and not keys and amounts[day]:
            last = ""
        elif not keys and last and (value := _answer(last, part)):
            row = {"day": day, last: value}
        elif not keys:
            return None
        else:
            last = ""
        if day in fields or day in ctx.get("paused", {}):
            return None
        fields[day] = row
    for row in fields.values():
        drafts._amounts(ctx, row, "", amounts[row["day"]])
        drafts.update(ctx, row, note=s)
    ctx.pop("focus", None)
    ctx.pop("undated", None)
    return "已分成昨天和今天两份草稿，可以分别核对。"


_NEW_ACTION = re.compile(
    r"(?:给我|帮我|现在|还是|就|重新|把.{0,8})?(?:改成|改为|换成|改到|重排|重新安排|帮我排|安排不要改|保留原计划|改听)|"
    r"^(?:给我|帮我|现在|还是|就)?(?:安排|规划|推荐|换个活动|选备选|取消安排)|(?:最迟|最晚|必须|得)(?:走|回)"
)
_TOPIC = re.compile(r"笑话|讲个段子|开场白|怎么开口|道歉|先听|听我说|换个话题|聊电影|聊点别的")
_RESTART = re.compile(
    r"(?:接着|继续|回到)(?:刚才|之前|上次|上面)(?:的|那个|那份)?(?:回顾|日记|草稿)?(?:吧|啊)?(?:$|[,。;!?])"
)


def hypothetical_answer(ctx, text):
    """A speculative rating in a questionnaire isn't a request to simulate a plan."""
    return (
        ctx.get("focus", {}).get("task") == "review"
        and (_hint(text) in RATINGS or mentions_rating(text))
        and re.search("如果|要是|假如|假设", text)
        and not re.search("计划|安排|改约|改成|预报|天气|试算|推迟|提前|重排|模拟", text)
    )


def separate(ctx, turn, text):
    """Collect refusals and independent requests *before* looking at values."""
    s = re.sub(r"\s+", "", normalize(text))
    reviewing = bool(
        ctx.get("focus")
        or _START.search(s)
        or mentions_rating(s)
        or ctx.get("drafts")
        and (duration_events(s) or _REFUSE.search(s) or _RESTART.search(s))
    )
    if not reviewing:
        return text, ""
    if ctx.get("focus") or re.search("留.{0,4}草稿|放.{0,4}草稿", s):
        s = re.sub(
            r"(?:^|(?<=[,。;!?]))(?:先|暂时)?(?:别|不要|不|不用)(?:正式)?保存(?:了|吧)?(?=[,。;!?]|$)",
            "",
            s,
        )
    pieces = re.split(r"(?<=[,。;!?、])", s)
    blocked = set()
    last = ctx.get("focus", {}).get("field", "")
    tail = []
    fields = []
    for i, raw in enumerate(pieces):
        part = raw.rstrip(",。;!?、")
        events = duration_events(part)
        field = events[-1].field if events else _hint(part)
        if field and not _START.search(part):
            last = field
        # A standalone number belongs to the active question even after a pause.
        fields.append(field or (last if _answer(last, part) else ""))
        if _REFUSE.search(part) and not re.search(
            "聊天记忆|闲聊|反馈|联网|日记原文|不记得|忘记|不记入.*日记", part
        ):
            if re.search("全部|都不|都别|这些|整份|整个", part):
                blocked.update(_ASK)
            elif field or last:
                blocked.add(field or last)
        if (
            _NEW_ACTION.search(part)
            and not (field and (mentions_rating(part) or duration_events(part)))
            and not re.search(
                r"(?:改成|改为|改到)(?:之前|原来|第|[1-6一二两三四五六]+(?:分(?!钟)|档|$))", part
            )
            and not _OTHER.search(part)
            and not re.search(r"[“‘」]|如果|假如|上次", part)
        ):
            tail.append(i)
    # A switch cannot turn scores or other private material into a model request.
    if (
        tail
        and (ctx.get("focus") or _STOP.search(s))
        and not re.search(r"明天|明日|[0-9][:点时]", s)
    ):
        turn["_review_action"] = "".join(pieces[i] for i in tail)
    else:
        tail = []
    if not blocked and not tail:
        return (s if "保存" in text and "保存" not in s else text), ""
    kept = []
    for i, raw in enumerate(pieces):
        if i in tail:
            continue
        field = fields[i]
        if blocked and (
            _REFUSE.search(raw)
            or re.fullmatch(r"(?:等一?等|等下|等一下|不对|算了)[,。;!?、]*", raw)
            or (field in blocked and not _START.search(raw) and not _STOP.search(raw))
        ):
            if date := drafts._DATE.search(raw):
                kept.append(date[0] + ",")
            continue
        kept.append(raw)
    if blocked:
        turn["_refused"] = blocked
    return "".join(kept).strip(",。;!?、"), turn.get("_review_action", "")


def handle(ctx, turn, text):
    """Consume a local review answer, or relinquish focus to the conversation."""
    s = re.sub(r"\s+", "", normalize(text)).strip(",。;!?")
    if not s:
        return None
    if re.fullmatch(
        r"(?:我|先|暂时|今天)*(?:不要|不想|不|别)填(?:写)?(?:今天|昨天)?的?(?:日记|问卷|回顾)了?",
        s,
    ):
        ctx.pop("focus", None)
        return "", "好，先不填了。", None
    if (
        ctx.get("segments")
        and re.search("全天|总量|总数|总时长|合计", s)
        and not (
            duration_events(s)
            or mentions_rating(s)
            or drafts.references_total(s)
            or _START.search(s)
        )
    ):
        return "", "片段还留在草稿里。请分别告诉我全天各有多久。", None
    f = ctx.get("focus", {})
    day = f.get("day")
    if f.get("version") != ctx.get("draft_versions", {}).get(day, "") or day in ctx.get(
        "paused", {}
    ):
        ctx.pop("focus", None)
        f = {}
    guided = f.get("task") == "review" or (f.get("task") == "check" and bool(_STOP.search(s)))
    field = f.get("field", "")
    start = bool(
        _START.search(s)
        and not re.search("不想|不要|别记|不记|[不别]填|跳过|放弃|删除|暂停|不用", s)
    )
    if _RESTART.search(s) and ctx.get("drafts") and not re.search("计划|安排|活动|话题|聊到", s):
        start = True
    explicit = mentions_rating(s)
    if (
        start
        and explicit
        and re.search(r"\d[:点时]|(?:上午|下午|晚上|明天).{0,5}点|空档|有空|想安排|帮我排", s)
    ):
        ctx.pop("focus", None)
        return None
    if (
        (explicit or duration_events(s))
        and "?" not in normalize(text)
        and without_diary_request(s) == s
    ):
        if msg := _two_days(ctx, s):
            return "", msg, None
        if re.search("昨天|昨日", s) and re.search("今天|今日", s):
            ctx.pop("focus", None)
            return "", "这两天的回答没法一一对应。请分开说说各是哪一天的。", None
    if f.get("task") == "date":
        ctx.pop("focus", None)
        if re.fullmatch("今[天日]的?|昨[天日]的?", s):
            s = "边聊边记" + s
            start = True
    if start and re.search("继续|恢复|接着", s) and not ctx.get("resume_note"):
        date = drafts._DATE.search(s)
        rows = ctx.get("drafts", {})
        if not rows or (date and drafts._day(ctx, date[0]) not in rows):
            ctx.pop("focus", None)
            return "", "没有找到对应的草稿。已保存的日记没有变化。", None
    if ctx.get("resume_note") and re.search("继续|恢复|接着", s):
        ctx.pop("focus", None)
        return None
    if drafts._PAUSE.match(s) or re.search("放弃|删除|丢弃|日记原文|日记里", s):
        ctx.pop("focus", None)
        return None
    if f.get("task") in ("conflict", "correct") and field and "?" not in normalize(text):
        if re.fullmatch("(还是)?(保持原值|保留原值|原来的|不改了|用新值|改成之前那档)", s):
            chosen = "用新值" if "新" in s else "保留原值"
            if f["task"] == "conflict":
                result = drafts.command(ctx, chosen)
                DialogueFocus("correct", day, field).bind(ctx)
                return result
        m = re.fullmatch(r"(?:现在|我|明确|请|还是)*(?:改成|改为|更正为)(.+)", s)
        if m and (value := _answer(field, m[1])):
            ctx.pop("focus", None)
            return "", "", drafts.update(ctx, {"day": day, field: value}, confirmed=True)
    if f.get("task") == "date" and not start and not explicit:
        return None
    if not (guided or start) and (date := drafts._DATE.search(s)):
        bound = drafts._day(ctx, date[0]) in ctx.get("drafts", {})
        if (explicit and _STOP.search(s)) or (
            bound and _hint(s) and (_SKIP.search(s) or turn.get("_refused"))
        ):
            start = True
    if not (guided or start):
        if ctx.get("undated") and not re.fullmatch(
            r"(?:是|算|记到|记在|补记|就是)?(?:今天|昨天|昨日|今日|昨晚|今晚)(?:的|吧|的日记|的回顾)?",
            s,
        ):
            ctx.pop("undated", None)
        ctx.pop("focus", None)
        if (
            not start
            and re.fullmatch(r"[0-9.一二两三四五六]+(?:档|分)?", s)
            and (
                not ctx.get("period_window")
                and not (ctx["turns"] and ctx["turns"][-1].get("awaiting"))
            )
        ):
            return "", "这个数字指哪一项？我先不改记录。", None
        return None
    # An activity can describe how the person felt during it. A bare
    # activity without an answer can still end the guided exchange.
    switching = _SWITCH.search(s) or (
        re.search("听歌|看书|打羽毛球", s) and not _hint(s) and not duration_events(s)
    )
    if (
        switching
        and not start
        and not (
            (explicit or mentions_measurement(s) or _answer(field, s.split(",")[0]))
            and (_TOPIC.search(s) or _STOP.search(s))
        )
    ):
        ctx.pop("focus", None)
        if not (explicit or mentions_measurement(s)):
            if _STOP.search(s):
                rest = _STOP.sub("", s).strip(",。;!?了")
                if rest:
                    return rest, "", None
            return None
        if not _STOP.search(s):
            return None
    if re.search(r"明天|后天|前天|上周|下周|昨晚", s) and not switching:
        DialogueFocus("date").bind(ctx)
        return "", "先确认一下，这是今天还是昨天的回顾？", None
    date = drafts._DATE.search(s)
    if date:
        target = drafts._day(ctx, date[0])
        if day != target:
            field = ""
        day = target
    elif start and not day:
        dates = list(ctx.get("drafts", {}))
        if len(dates) != 1:
            DialogueFocus("date").bind(ctx)
            return "", "想回顾今天还是昨天？", None
        day = dates[0]
    if not day:
        return None
    if day in ctx.get("paused", {}):
        if not re.search("继续|恢复|接着", s):
            return None
        drafts.resume(ctx, day)
    skipped = ctx.setdefault("skipped", {}).setdefault(day, [])
    topic = _TOPIC.search(s)
    stopping = _STOP.search(s) or turn.get("_review_action") or topic
    skip = _SKIP.search(s) or _REFUSE.search(s)
    hint = _hint(s)
    skipped_field = ""
    if skip:
        # A skip can refer to a different field than an answer in the same turn.
        segment = next(
            (
                part
                for part in re.split("[,;。!?]", s)
                if _SKIP.search(part) or _REFUSE.search(part)
            ),
            "",
        )
        skipped_field = (
            _hint(segment) or _hint(s[: skip.start()].rstrip(",。;!?").split(",")[-1]) or field
        )
    excluded = set(turn.get("_refused", ()))
    if skipped_field:
        excluded.add(skipped_field)
    for key in sorted(excluded):
        if key not in skipped:
            skipped.append(key)
    speaking = re.split("[,;。!?]", s)
    direct = (
        _answer(field, speaking[0])
        if field
        and not start
        and field not in excluded
        and "?" not in normalize(text).split(",")[0]
        and not re.search(r"不对|并不是|不算|不是我|他说|她说|是假设", s)
        else None
    )
    if guided and not start and re.fullmatch("改成之前那档|用之前那档|恢复原档", s):
        old = ctx.get("draft_changes", {}).get(day, {})
        if len(old) != 1:
            return "", "你指哪一项？可以说出项目和想改的档位。", None
        key, (old_value, _) = next(iter(old.items()))
        result = drafts.update(ctx, {"day": day, key: old_value}, confirmed=True)
        ctx.pop("focus", None)
        return "", "", result
    if re.search("什么意思|怎么算|怎么理解|怎么选|是指|啥意思|包括什么|指什么|哪一档", s):
        if (hint or field) in _MEANING:
            return "", _MEANING[hint or field] + " 可以跳过。", None
    if not (
        start
        or explicit
        or hint
        or date
        or stop_or_number(s)
        or direct
        or stopping
        or skip
        or drafts.references_total(s)
        or re.search(r"更正|说少了|说多了|刚才那段|分钟|小时|刻钟", s)
    ):
        ctx.pop("focus", None)
        return None
    row = {"day": day}
    if direct:
        row[field] = direct
    # Collect values and durations from the same source. A question only
    # disqualifies its own clause; other explicit answers remain applicable.
    own = ",".join(
        m[1]
        for m in re.finditer(
            r"([^,。;!?、]+)([。;!?,、]|$)", unquoted(re.sub(r"\s+", "", normalize(text)))
        )
        if m[2] != "?"
        and self_report(m[1])
        and not re.search("此刻|现在感觉|现在体力|明天|昨天说|先别记|不想记|不打分", m[1])
    )
    dated = own if date else ("今天," if day == ctx["day"] else "昨天,") + own
    values = extract_draft(dated, ctx["day"]) or {}
    if values.get("day") == day:
        if (
            direct
            and field in values
            and direct != values[field]
            and not drafts.explicit_edit(own, field)
        ):
            ctx.setdefault("draft_changes", {}).setdefault(day, {})[field] = [
                direct,
                values.pop(field),
            ]
        row.update(values)
    for key, pattern in RATINGS.items():
        pick = re.search(
            r"(?:"
            + pattern
            + r")(?:我选|我给|选|为|是|算|给|第)*(很低|较低|一般|较高|很高|[一二两三四五1-5]档)(?:$|,)",
            own,
        )
        if pick and key not in row and not re.search("不是|不算|没说|没有|不打分|别填", own):
            row[key] = _answer(key, pick[1])
        if key not in row and (
            pick := re.search(
                r"(?:^|,)(?:今天|昨天)?(?:我)?(?:"
                + pattern
                + r")(?:我给|给|选|是|打|就|:){0,4}([一二两三四五1-5])(?:吧)?(?=$|,)",
                own,
            )
        ):
            row[key] = _answer(key, pick[1])
    for key, pattern in DURATIONS.items():
        choice = re.search(
            r"(?:" + pattern + r")(?:时长)?(?:选|是|为)?(第?[1-6一二两三四五六]档)", own
        )
        if choice:
            row[key] = _answer(key, choice[1])
    for key in excluded:
        row.pop(key, None)
    drafts._amounts(ctx, row, own, excluded=excluded)
    if stopping and not (len(row) > 1 or day in ctx.get("drafts", {})):
        ctx.pop("focus", None)
        return "", "好，先停在这里。", None
    for k in row:
        if k in skipped:
            skipped.remove(k)
    result = drafts.update(ctx, row, note=s)
    if stopping:
        ctx.pop("focus", None)
        msg = "好，先不问了。草稿留在本机，还没保存。"
        if topic:
            from .conversation import local_listener

            msg += "\n" + local_listener(s[topic.start() :], {})
    elif drafts._CORRECTION.search(s) and len(row) > 1 and not drafts.conflict_prompt(ctx, day):
        ctx.pop("focus", None)
        msg = "已更正" + "、".join(drafts._NAMES[k] for k in row if k != "day") + "，还在草稿里。"
    else:
        prefix = "已记到草稿。 " if len(row) > 1 else ""
        if len(row) > 1 and "q4" in result:
            prefix = "已经可以核对保存。 "
        if (
            result.get("q4")
            and not (hint and hint not in result)
            and not drafts.conflict_prompt(ctx, day)
            and all(k in result or k in skipped for k in _ASK)
        ):
            DialogueFocus("check", day).bind(ctx)
            msg = "身体精力已在草稿里。现在可以核对保存，也可以继续补其他项。"
        else:
            msg = _prompt(ctx, day, hint, prefix)
    turn["review_prompt"] = msg
    return "", "", result


def stop_or_number(s):
    return bool(re.fullmatch(r"[\d.一二两三四五六七八九十]+(?:分钟|道题|分|档|个?小时)?", s))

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
    bucket,
    extract_draft,
    minutes_of,
    normalize_durations,
)

_START = re.compile(
    r"(?:一起|来|开始|想|我来)?做(?:一下)?(?:今天|昨天)?的?(?:日记回顾|问卷|回顾)|先问我(?:身体精力|体力|睡眠|专注|情绪)|边聊边记|边聊边填|聊着记|(?:带我|陪我|帮我|开始|想|来|继续|恢复|接着|做一下|做个|填一下|填写)(?:一起)?(?:今天|昨天)?的?(?:回顾|问卷|日记|草稿)|(?:今天|昨天)(?:的)?(?:回顾|问卷)(?:吧|开始|怎么填)?$"
)
_STOP = re.compile(
    r"先到这|先不问|先别问|(?:不用|别|不要|不必)(?:再|继续)?问|不想继续|先停|先这样|就到这|结束回顾|停一下|不问了|不填了|不想答了|停止提问"
)
_REFUSE = re.compile(
    r"(?:不希望|不想|别|不要|不必|无需|不用|不许|先不|不)(?:再|让你|让你帮我|帮我|给我|把这项)?(?:记(?!住我说)|留(?:下|在草稿)|填入|写入|记录|录入|打分)"
)
_SKIP = re.compile(r"略过|跳过|这[题项]不(?:打分|答|记|填)|不回答|说不准|不想答|下一题|先不填")
_SWITCH = re.compile(
    r"聊电影|聊点别的|换个话题|先听|讲.{0,2}笑话|开场白|帮我改|(?:安?排|规划|天气|预测|改约|时段|空档)|几点|怎么跟|听歌|看书|打羽毛球|\d[:点时]|想去"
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
        if _OTHER.search(part) or re.search("别人|如果|不是|没说|假如|我同学|室友", part):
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
        drafts._amounts(ctx, row, s, amounts[row["day"]])
        drafts.update(ctx, row, note=s)
    ctx.pop("focus", None)
    ctx.pop("undated", None)
    return "已分成昨天和今天两份草稿，可以分别核对。"


def handle(ctx, turn, text):
    """Consume a local review answer, or relinquish focus to the conversation."""
    s = re.sub(r"\s+", "", normalize(text)).strip(",。;!?")
    if not s:
        return None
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
        _START.search(s) and not re.search("不想|不要|别记|不记|跳过|放弃|删除|暂停|不用", s)
    )
    explicit = mentions_rating(s)
    if (
        start
        and explicit
        and re.search(r"\d[:点时]|(?:上午|下午|晚上|明天).{0,5}点|空档|有空|想安排|帮我排", s)
    ):
        ctx.pop("focus", None)
        return None
    if explicit and "?" not in normalize(text) and (msg := _two_days(ctx, s)):
        return "", msg, None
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
        if (explicit and _STOP.search(s)) or (bound and _hint(s) and _SKIP.search(s)):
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
    if _SWITCH.search(s) and not start:
        ctx.pop("focus", None)
        if not (explicit or mentions_measurement(s)):
            if _STOP.search(s):
                rest = _STOP.sub("", s).strip(",。;!?了")
                if rest:
                    return rest, "", None
            return None
        if not _STOP.search(s):
            return None
    if re.search(r"明天|后天|前天|上周|下周|昨晚", s) and not _SWITCH.search(s):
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
    stopping = _STOP.search(s)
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
    if skip and skipped_field:
        key = skipped_field
        if key not in skipped:
            skipped.append(key)
    speaking = re.split("[,;。!?]", s)
    direct = (
        _answer(field, speaking[0])
        if field
        and not start
        and field != skipped_field
        and "?" not in normalize(text)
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
        or re.search(r"更正|说少了|说多了|两项都是|刚才那段|分钟|小时|刻钟", s)
    ):
        ctx.pop("focus", None)
        return None
    row = {"day": day}
    if direct and not re.search(r"不记|不存|不保存|不要记录|不用记录|别记|不记录|不想记", s):
        row[field] = direct
        ctx.get("segments", {}).get(day, {}).pop(field, None)
    own = ",".join(
        part
        for part in speaking
        if not _OTHER.search(part)
        and not re.search(
            r"室友说|他让我|她让我|我同学|如果|假如|要是|昨天说|现在|此刻|没说|不是|先别记|不想记|不打分|[“‘]",
            part,
        )
    )
    if not re.search(
        r"不记|不存|不保存|不要记录|不用记录|别记|不记录|不想记", s
    ) and "?" not in normalize(text):
        dated = own if date else ("今天," if day == ctx["day"] else "昨天,") + own
        values = extract_draft(dated, ctx["day"], allow_duration=True) or {}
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
        drafts._amounts(ctx, row, own)
        for key, pattern in RATINGS.items():
            pick = re.search(
                r"(?:"
                + pattern
                + r")(?:我选|我给|选|为|是|算|给|第)*(很低|较低|一般|较高|很高|[一二两三四五1-5]档)(?:$|,)",
                own,
            )
            if pick and key not in row and not re.search("不是|不算|没说|没有|不打分|别填", own):
                row[key] = _answer(key, pick[1])
        if hint in DURATIONS:
            choice = re.search(
                r"(?:社交|交流|运动|活动|走路)(?:选|是|为)?(第?[1-6一二两三四五六]档)", own
            )
            if choice:
                row[hint] = _answer(hint, choice[1])
                ctx.get("segments", {}).get(day, {}).pop(hint, None)
    if skipped_field:
        row.pop(skipped_field, None)
        # A refusal concerns the new value only, never an earlier record.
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
        if "笑话" in s:
            from .conversation import local_listener

            msg += "\n" + local_listener("讲个笑话", {})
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

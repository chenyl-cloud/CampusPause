"""Explicitly dated local diary drafts. No provider calls or implicit persistence."""

import re
import unicodedata
from datetime import timedelta
from typing import NamedTuple

from .guard import mentions_rating
from .runtime import day_value

RATINGS = {
    "q4": r"身体精力|体力|(?<!情绪)(?<!认知)(?<!心理)精力",
    "q2": r"睡眠质量|睡眠|睡得",
    "q3": r"专注(?:力|程度)?|认知精力|注意力",
    "q5": r"情绪(?:精力)?|心情",
}
DURATIONS = {
    "q6_7": "运动|身体活动|锻炼|步行|走路|散步|走去上课|走|跑步|骑行|游泳",
    "q6_6": "社交|聊天?|交流|交谈",
}
SCORE = (
    r"(?:这一?项|的话|方面|我(?:自己)?|自己|就|给|打|评|选|定|请(?:[帮替]我)?(?:填|记|给)|填|算|是|为|有|了|个|得|"
    r"改成|改为|改到|改做|更正为|其实是|应该是|实际上是|才是|评分|:){0,8}"
    r"([1-5一二两三四五])分(?!钟|半|多|之|贝|[0-9])"
)
LENGTH = (
    r"(?:时长|了|共|有|为|约|:)*"
    r"(?:([0-9]{1,2})个?小时(?:([0-9]{1,2})分(?:钟)?|(半))?|"
    r"([0-9]{1,4})分钟|(半)个?小时|(无|没有))"
)
DIGITS = str.maketrans("一二两三四五", "122345")


def normalize_durations(text):
    from .intent import _number

    text = re.sub(r"[一二两三四五六七八九十百零〇]{1,5}(?=个?半?小时|分钟|刻钟)", _number, text)

    # Restrict decimal conversion to durations. A score of 2.5 must never
    # silently become a score of 2 or 5. Keep the 24 hour ceiling.
    def hours(m):
        value = float(m[1])
        mins = value * 60
        return (
            f"{round(mins)}分钟" if 0 < value <= 24 and abs(mins - round(mins)) < 1e-8 else m[0]
        )

    text = re.sub(r"(?<![\d.])(\d{1,2}\.\d{1,4})个?(?:小时|[hH](?![a-zA-Z]))", hours, text)
    text = re.sub(r"(?<!\d)([1-3])刻钟", lambda m: str(int(m[1]) * 15) + "分钟", text)
    return re.sub(r"(\d{1,2})个半小时", r"\1小时半", text)


def minutes_of(match):
    h, extra, half, m, short, _ = match.groups()
    n = int(h or 0) * 60 + int(extra or 0) + int(m or 0) + 30 * int(bool(half or short))
    if n > 1440 or int(extra or 0) > 59:
        return None
    return n


def duration_bin(match):
    return bucket(minutes_of(match))


def bucket(n):
    if n is None or not 0 <= n <= 1440:
        return None
    return (
        1 if n == 0 else 2 if n < 60 else 3 if n < 120 else 4 if n < 240 else 5 if n <= 480 else 6
    )


_DENY = r"(?:拒绝|别|不想|不要|先不|不需要|不用|不许|不希望|不同意|不允许|请勿|禁止|不必|无需|不)"
_WRITE = r"(?:记(?:录)?|保存|写|录|填|存)"
_DIARY = r"(?:日记|这个分数|评分|打分|这次分数|这条分数|这些分数)"
_DECLINE_DIARY = re.compile(
    _DENY
    + r"(?:再|帮我|给我|为我|把[^,。;!?]{1,16}?)?"
    + r"(?:精力)?(?:评分|打分)|(?:精力)?(?:评分|打分)(?:先|这次|本次|暂时)?(?:跳过|略过)|"
    + r"跳过(?:今天的|本次|这次)?(?:精力)?(?:日记|评分|打分)(?:和(?:评分|日记|打分))?|"
    + _DENY
    + r"(?:再|帮我|给我|为我|把[^,。;!?]{1,16}?)?"
    + _WRITE
    + r"[^,。;!?]{0,14}?"
    + _DIARY
    + r"(?:里)?|"
    + _DIARY
    + r"(?:这次|也|就|先){0,4}"
    + _DENY
    + r"(?:再)?"
    + _WRITE
)


_SHORT_DECLINE = re.compile(
    _DENY
    + r"(?:再|帮我|给我)?(?:记(?:录)?|保存|写入|存下来|存)(?:下来|这条|这次|这项|这个|到本地|到本机)?(?:数据|信息|内容|记录|分数)?(?:了|哦|哈|吧|啊|呀|呢|啦|喔){0,3}(?=[,。!?;]|$)"
)


def without_diary_request(text):
    """Do not interpret a refusal to write a diary as a request to fill one."""
    compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    stripped = _DECLINE_DIARY.sub("", compact)
    if mentions_rating(text):
        stripped = _SHORT_DECLINE.sub("", stripped)
    return stripped if stripped != compact else text


def extract_draft(text, day, *, allow_duration=False):
    """None means unrelated, an empty dict means an ambiguous or missing day."""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    if _DECLINE_DIARY.search(s) or (_SHORT_DECLINE.search(s) and mentions_rating(text)):
        return None
    requested = re.search(
        "记日记|填日记|记.{0,6}日记|补记|记一下|记录.{0,15}(?:身体|精力|睡眠|日记)", s
    )
    s = unquoted(s)
    s = ",".join(part for part in re.split("[,。;!?、]", s) if self_report(part))
    if "?" in s or "？" in text or "?" in text:
        return None
    scores = {}
    for k, pattern in RATINGS.items():
        options = set()
        for m in re.finditer("(?:" + pattern + ")" + SCORE, s):
            if re.search("改为|改到|改成|更正|其实是|才是", m[0]):
                options.clear()
            options.add(int(m[1].translate(DIGITS)))
        if options:
            scores[k] = options
    if allow_duration and duration_events(s):
        requested = True
    if not scores and (not requested or re.search("不想填|不要填|不填|不想记", s)):
        return None
    yesterday = bool(re.search("昨天|昨晚|昨日", s))
    today = bool(re.search("今天|今日|今晚", s))
    if yesterday == today or re.search("明天|明日|前天|上周|下周|后天", s):
        return {}
    row = {"day": str(day_value(day) - timedelta(days=int(yesterday)))}
    if allow_duration:
        for field, n, total, span in duration_events(s):
            if total:
                scores.setdefault(field, set()).add(bucket(n))
    for k, options in scores.items():
        if len(options) == 1 and None not in options:
            row[k] = next(iter(options))
    return row


_OTHER = re.compile(
    r"^(?:昨天|今天|刚才|上午|下午|昨天晚上|今天上午|今天下午)?(?:我(?:的)?)?(?:同学|室友|舍友|队友|朋友|同伴|同桌|学长|同事|别人|他|她|老师)(?!和我|跟我|陪我|与我)"
)
_FUTURE = re.compile(
    r"计划|准备|打算|安排|明天|要是|如果|想|等会|待会|希望|假如|将要|有空|或许|假设|可能|去程|回程|返程|路上|"
    r"(?:往返|来回)(?!.*(?:走|步行|跑步|骑行|散步)了)"
)
_LOCAL = re.compile(
    "早上|上午|中午|午休|下午|晚上|傍晚|今早|放学|[早午晚][饭餐]|用餐|吃饭时|饭[前后]|课间|这次|刚才|刚刚|那会儿|后来|另外|又|一段"
)
_WHOLE = re.compile(r"全天|整天|一整天|一天(?:一共|总共|合计|总计)|一天加起来")
_SUM = re.compile("一共|总共|总计|合计|加起来|总数|总量|总时长")


class Amount(NamedTuple):
    field: str
    minutes: int
    daily: bool
    span: tuple


def unquoted(text):
    from .clauses import _QUOTED

    return _QUOTED.sub(lambda m: " " * len(m[0]), text)


def self_report(part):
    return not (
        _OTHER.search(part)
        or re.search(
            r"谁说|他让我|她让我|(?:室友|同学|朋友|他|她)(?:的|说|觉得|自评)|如果|假如|要是|"
            r"没说|没给|不觉得|不是|没有打|举例|比如|刚才说的|假设|不确定|可能是|并非|据说|听说|[“‘「『”’」』\"']",
            part,
        )
    )


def _scope(s, previous):
    if _LOCAL.search(s):
        return False
    if _WHOLE.search(s) or _SUM.search(s):
        return True
    # A single shared heading may govern a bare list, not a second story.
    return bool(
        previous
        and _WHOLE.search(previous)
        and not _LOCAL.search(previous)
        and re.fullmatch(r"(?:社交|聊天|运动|交流|走路|身体活动)(?:时长)?" + LENGTH, s)
        and "了" not in s
    )


def duration_events(text):
    """Only reported, first-person amounts. No implicit addition or rounding."""
    events = []
    prior = ""
    for part in re.finditer(r"[^,;。!?、，]+", unquoted(text)):
        s = normalize_durations(part[0])
        previous, prior = prior, ""
        if _FUTURE.search(s) or not self_report(s):
            continue
        total = _scope(s, previous)
        prior = s
        if re.search("没有步行和其他活动|完全没有身体活动|全天没有任何活动", s):
            events.append(Amount("q6_7", 0, True, part.span()))
            continue
        if re.search(
            r"完全没有社交|(?:全天|整天)(?:都)?没(?:有)?(?:和任何人|跟任何人|与人)?(?:交流|聊天|社交)(?:过)?$",
            s,
        ):
            events.append(Amount("q6_6", 0, True, part.span()))
            continue
        if re.search("没(?:有)?|不是|不到|不确定|并非|不算|没到|还差|不满", s):
            continue
        for field, pattern in DURATIONS.items():
            for match in re.finditer(
                "(?:"
                + pattern
                + r")(?:那一?项|这一?项|那段|我|改为|改成|更正为|聊天?|散步|花了|用了|花|用|大约|约|共|总共|一共|总计|合计|全天|整天|是|加起来|只有|大概|时间|的时间){0,6}"
                + LENGTH,
                s,
            ):
                n = minutes_of(match)
                if n is not None and not re.search(r"^[多到至~—半-]", s[match.end() :]):
                    events.append(Amount(field, n, total, part.span()))
    return events

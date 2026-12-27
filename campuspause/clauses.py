"""Separate local records from requests before either parser consumes the text."""

import re
from dataclasses import dataclass

from .guard import (
    historical_activity,
    mentions_measurement,
    mentions_rating,
    normalize,
    private_context,
)
from .notes import DURATIONS, LENGTH, normalize_durations

_RECALL = re.compile(
    r"(?<!别)(?<!不)(?<!要)记下(?!来)|记一下|补记|记.{0,6}日记|填日记|回顾|记录.{0,10}(?:体力|身体|精力|睡眠|今天|昨天)"
)
_DURATION = re.compile("(?:" + "|".join(DURATIONS.values()) + ")" + LENGTH)
_LIVE = re.compile(
    r"(?:现在|此刻|这会儿?|当前|眼下|刚才|目前).{0,10}?(心情|情绪|体力|身体状态|身体状况|体感|身体精力|精力)(?:是|只有|才|大概|约|给|打|有|为|:)*([一二两三四五1-5])分(?!钟)"
)
_SCORE = re.compile(
    r"(?:身体精力|精力|专注力?|注意力|睡眠(?:质量)?|体力|心情|情绪(?:精力)?|注意力|评分)[^,。;!?]{0,10}?[一二两三四五1-5]分(?!钟)"
)
_PLAN = re.compile(
    r"(?:\d{1,2}:\d{2}|[一二两三四五六七八九十0-9]点|安排|规划|推荐|想[去在走听看跑散读游学运骑自休]|[下放]课|有空|空档|重排|回来|只想聊|听我说|查询天气|预报)"
)
_DIARY_WORD = re.compile(r"日记|评分|打分|身体精力|睡眠质量|情绪精力|专注力|社交时长|运动时长")
# A bare score in the middle of a message may belong to a preceding noun.
_BARE = re.compile(r"(?<![\d:时点])(?:[一二两三四五1-5](?:分(?!钟)|/5|档|级))")
_DATE = re.compile("今天|昨天|昨日|今日|昨晚|今晚|明天|明日|前天|后天")


# For mixed messages the *entire* proposed public text must be ordinary
# planning language. Extra unknown context is not evidence of consent.
_PLAN_TOKEN = re.compile(
    r"[0-9零一二两三四五六七八九十百:：,、~\-—至到点分时半刻个钟]|"
    r"今天|明天|今晚|下午|早上|上午|傍晚|晚上|下课|回来|返回|最晚|出发|预留|之前|之后|"
    r"然后|或者|如果|下雨|不行|就|改成|安排|规划|推荐|顺便|帮忙|帮我|希望|打算|"
    r"散步|散个步|走走|走一圈|小圈|大圈|跑步|慢跑|游泳|骑车|看书|阅读|读书|学习|自习|休息|听歌|"
    r"空档|有空|室内|室外|户外|校园|图书馆|操场|运动|活动|"
    r"[我请你能否想要去不只在和或都与也再还别可先再给有从吧吗去外面]"
)


def safe_planning_text(plan):
    return bool(plan and not _PLAN_TOKEN.sub("", plan))


@dataclass
class Parts:
    request: str
    diary: str = ""
    live: str = ""
    local: bool = False
    mixed: bool = False
    no_external: bool = False
    public: str = ""


def split_message(text, *, continuing=False):
    """Only whitelist a separate request. An uncertain split stays on device."""
    s = re.sub(r"\s+", "", normalize(text))
    s = re.sub(r"(心情|体力|精力|睡眠质量|注意力|专注)[,、](?=[1-5一二两三四五]分(?!钟))", r"\1", s)
    absent = r"(?:今天|昨晚|昨天|今日|昨日|今晚)?(?:完全)?(?:没有|没)(?:运动|社交|锻炼|步行)$"
    activity_report = any(
        re.search(absent, part)
        or (
            _DURATION.search(normalize_durations(part))
            and not _PLAN.search(part)
            and (
                continuing
                or re.search(
                    "运动了|社交了|锻炼了|昨天|已经运动|今天|昨晚|今日|今晚|时长|社交", part
                )
            )
        )
        for part in re.split(r"[,。;!?]+", s)
    )
    if not (mentions_rating(s) or _RECALL.search(s) or activity_report or historical_activity(s)):
        return Parts(text)
    diary, request = [], []
    live = ""
    uncertain = False
    for clause in re.split(r"[,。;!?\n]+", s):
        if not clause:
            continue
        m = _LIVE.search(clause)
        if m and not _RECALL.search(clause):
            n = int(m[2].translate(str.maketrans("一二两三四五", "122345")))
            if m[1] in ("心情", "情绪"):
                live = "我心情不好" if n <= 2 else "我很开心" if n >= 4 else "我心情一般"
            else:
                live = "我很累" if n <= 2 else "我很有精神" if n >= 4 else "我感觉一般"
            tail = clause[: m.start()] + clause[m.end() :]
            if _PLAN.search(tail):
                request.append(tail)
                uncertain = True
            continue
        duration = _DURATION.search(normalize_durations(clause))
        if (
            mentions_rating(clause)
            or _RECALL.search(clause)
            or (duration and not _PLAN.search(clause))
            or re.search(absent, clause)
            or _BARE.search(clause)
            or mentions_measurement(clause)
        ):
            diary.append(clause)
            # A score embedded inside the request is *never* sent, even after editing.
            if _PLAN.search(clause) and _SCORE.search(clause):
                rest = _SCORE.sub("", clause)
                if _PLAN.search(rest):
                    request.append(rest)
                    uncertain = True
            continue
        if _DATE.fullmatch(clause) or _DIARY_WORD.search(
            clause
        ):  # never include diary labels in a proposal
            diary.append(clause)
        else:
            request.append(clause)
    plan = ",".join(request)
    note = ",".join(diary)
    if not live and not _PLAN.search(plan):
        return Parts(text, s, local=True)
    if not live and not note:
        return Parts(text, local=True)
    # The service can understand ordinary planning without seeing even a
    # qualitative translation of the student's score. Merge live cues locally.
    if not _PLAN.search(plan):
        return Parts(plan, note, live, local=True, mixed=bool(plan))
    public = ",".join(
        part
        for part in request
        if not re.fullmatch(r"(?:往返|来回|单程|路上)(?:共计|合计|共|约|需要|要)?\d{1,3}分钟", part)
    )
    unsafe = bool(
        not safe_planning_text(public)
        or not _PLAN.search(public)
        or _BARE.search(plan)
        or _DIARY_WORD.search(plan)
        or mentions_rating(plan)
        or mentions_measurement(plan)
        or private_context(public, text)
        or uncertain
    )
    return Parts(plan, note, live, local=unsafe, mixed=True, no_external=unsafe, public=public)

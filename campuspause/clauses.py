"""Separate local records from requests before either parser consumes the text."""
from dataclasses import dataclass
import re

from .guard import mentions_measurement, mentions_rating, normalize, private_context
from .notes import extract_draft, LENGTH, DURATIONS

_RECALL = re.compile(r"(?<!别)(?<!不)(?<!要)记下(?!来)|记一下|补记|记.{0,6}日记|填日记|回顾|记录.{0,10}(?:体力|身体|精力|睡眠|今天|昨天)")
_DURATION = re.compile("(?:" + "|".join(DURATIONS.values()) + ")" + LENGTH)
_LIVE = re.compile(r"(?:现在|此刻|这会儿?|当前|眼下|刚才|目前).{0,10}?(心情|情绪|体力|身体精力|精力)(?:是|只有|才|大概|约|给|打|有|为|:)*([一二两三四五1-5])分(?!钟)")
_SCORE = re.compile(r"(?:身体精力|精力|专注力?|睡眠(?:质量)?|体力|心情|情绪(?:精力)?|注意力|评分)[^,。;!?]{0,10}?[一二两三四五1-5]分(?!钟)")
_PLAN = re.compile(r"(?:\d{1,2}:\d{2}|[一二两三四五六七八九十0-9]点|安排|规划|推荐|想[去在走听看跑散读游学]|[下放]课|有空|空档|重排|回来|只想聊|听我说|查询天气|预报)")
_DIARY_WORD = re.compile(r"日记|评分|打分|身体精力|睡眠质量|情绪精力|专注力|社交时长|运动时长")
# A bare score in the middle of a message may belong to a preceding noun.
_BARE = re.compile(r"(?<![\d:时点])(?:[一二两三四五1-5](?:分(?!钟)|/5|档|级))")
_DATE = re.compile("今天|昨天|昨日|今日|昨晚|今晚|明天|明日|前天|后天")


@dataclass
class Parts:
    request: str
    diary: str = ""
    live: str = ""
    local: bool = False
    mixed: bool = False
    no_external: bool = False


def split_message(text, *, continuing=False):
    """Only whitelist a separate request. An uncertain split stays on device."""
    s = re.sub(r"\s+", "", normalize(text))
    if not (mentions_rating(s) or _RECALL.search(s) or
            (continuing and _DURATION.search(s.translate(str.maketrans("一二两三四五","122345"))))):
        return Parts(text)
    diary, request = [], []
    live = ""
    uncertain = False
    for clause in re.split(r"[,。;!?\n]+", s):
        if not clause:
            continue
        m = _LIVE.search(clause)
        if m and not _RECALL.search(clause):
            n = int(m[2].translate(str.maketrans("一二两三四五","122345")))
            if m[1] in ("心情", "情绪"):
                live = "我心情不好" if n <= 2 else "我很开心" if n >= 4 else "我心情一般"
            else:
                live = "我很累" if n <= 2 else "我很有精神" if n >= 4 else "我感觉一般"
            tail = clause[:m.start()] + clause[m.end():]
            if _PLAN.search(tail):
                request.append(tail)
                uncertain = True
            continue
        duration = _DURATION.search(clause.translate(str.maketrans("一二两三四五","122345")))
        if mentions_rating(clause) or _RECALL.search(clause) or (
            duration and not _PLAN.search(clause)
        ) or _BARE.search(clause) or mentions_measurement(clause):
            diary.append(clause)
            # A score embedded inside the request is *never* sent, even after editing.
            if _PLAN.search(clause) and _SCORE.search(clause):
                rest = _SCORE.sub("", clause)
                if _PLAN.search(rest):
                    request.append(rest)
                    uncertain = True
            continue
        if _DATE.fullmatch(clause) or _DIARY_WORD.search(clause):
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
    unsafe = bool(_BARE.search(plan) or _DIARY_WORD.search(plan)
                  or mentions_rating(plan) or mentions_measurement(plan)
                  or private_context(plan, text) or uncertain)
    return Parts(plan, note, live, local=unsafe, mixed=True, no_external=unsafe)


def draft_from(parts, day):
    note = parts.diary
    if not note:
        return None
    return extract_draft(re.sub("记下", "记一下", note), day)

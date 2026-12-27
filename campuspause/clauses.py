"""Separate local records from requests before either parser consumes the text."""

import re
import unicodedata
from dataclasses import dataclass

from .guard import (
    mentions_measurement,
    mentions_rating,
    normalize,
    private_context,
)
from .notes import duration_events, _OTHER

_RECALL = re.compile(
    r"边聊边记|边聊边填|(?<!别)(?<!不)(?<!要)记下(?!来)|记一下|补记|记.{0,6}日记|填日记|回顾|记录.{0,10}(?:体力|身体|精力|睡眠|今天|昨天)"
)
_LIVE = re.compile(
    r"(?:现在|此刻|这会儿?|当前|眼下|刚才|目前).{0,10}?(心情|情绪|体力|身体状态|身体状况|体感|身体精力|精力)(?:是|只有|才|大概|约|给|打|有|为|:)*([一二两三四五1-5])分(?!钟)"
)
_SCORE = re.compile(
    r"(?:身体精力|精力|专注力?|注意力|睡眠(?:质量)?|体力|心情|情绪(?:精力)?|注意力|评分)[^,。;!?]{0,10}?[一二两三四五1-5]分(?!钟)"
)
_PLAN = re.compile(
    r"(?:\d{1,2}:\d{2}|[一二两三四五六七八九十0-9]点|安排|规划|推荐|想[去在走听看跑散读游学运骑自休打和找]|改成|改到|换成|不想打|[下放]课|有空|空档|重排|回来|只想聊|听我说|查询天气|预报)"
)
_DIARY_WORD = re.compile(r"日记|评分|打分|身体精力|睡眠质量|情绪精力|专注力|社交时长|运动时长")
# A bare score in the middle of a message may belong to a preceding noun.
_BARE = re.compile(r"(?<![\d:时点])(?:[一二两三四五1-5](?:分(?!钟)|/5|档|级))")
_DATE = re.compile("今天|昨天|昨日|今日|昨晚|今晚|明天|明日|前天|后天")


@dataclass(frozen=True)
class ClauseAnalysis:
    start: int
    end: int
    raw: str
    compact: str
    actor: str
    date: str
    tense: str
    negative: bool
    conditional: bool
    privacy: str
    purpose: str
    evidence: str
    events: tuple
    offsets: tuple
    quoted: bool
    transition: str

    def source(self, start, end):
        """Map a compact, half-open evidence range back to the original text."""
        if not 0 <= start < end <= len(self.offsets):
            raise ValueError("范围无效")
        return self.offsets[start], self.offsets[end - 1] + 1


@dataclass
class Parts:
    request: str
    diary: str = ""
    live: str = ""
    local: bool = False
    mixed: bool = False
    no_external: bool = False
    public: str = ""
    clauses: tuple = ()


_DEPENDENT = re.compile(
    r"刚才的?|分数|那个|按照|鉴于|根据|参考|上述|前面|上面|这样|刚说|记录|因此|所以|[“‘「」”’]|因为|秘密|私人|代号|项目|老师说|室友说|他让我"
)
_COROLLARY = re.compile(
    r"^(?:顺便叫上朋友|顺便约(?:个)?同学|(?:想|我想)?(?:自己|一个人).{1,10}|(?:不行|下雨)就.{1,8}|(?:预留|留)\d+分钟|(?:跑步|游泳|散步|骑车|看书|听歌|自习|运动)(?:和(?:跑步|游泳))?(?:不要|不想|吧)?)$"
)
_TRAVEL = re.compile(r"^(?:往返|来回)(?:共计|合计|总计|共|约|需要|要)?\d{1,3}分钟$")
_ABSENT = re.compile(
    r"(?:今天|昨晚|昨天|今日|昨日|今晚)?(?:完全)?(?:没有|没)(?:运动|社交|锻炼|步行)$"
)


_QUOTED = re.compile(r"""[“‘「『"'].*?[”’」』"']""", re.S)
_TURN = re.compile("但是|不过|其实|后来|可我|还是|改口|不对|算了|照旧|维持|撤回")


def _positions(raw, offset):
    for i, char in enumerate(raw):
        for value in unicodedata.normalize("NFKC", char):
            if not value.isspace() and unicodedata.category(value) not in ("Cf", "Cc"):
                yield offset + i


def analyze(text, continuing=False):
    """Keep source offsets. Never reconstruct an outgoing sentence from tokens."""
    quotes = tuple(match.span() for match in _QUOTED.finditer(text))
    for m in re.finditer(r"[^，,。;；!！?？\n]+", text):
        if not m[0].strip():
            continue
        s = re.sub(r"\s+", "", normalize(m[0]))
        actor = "other" if _OTHER.search(s) else "self"
        date = _DATE.search(s)
        conditional = bool(re.search("如果|假如|假设|要是|万一", s))
        future = bool(re.search("想|等会|打算|计划|准备|明天|有空", s))
        proof = _PLAN.search(s)
        events = tuple(duration_events(s)) if actor == "self" and not future else ()
        measured = mentions_measurement(s)
        diary = bool(
            mentions_rating(s)
            or _RECALL.search(s)
            or _BARE.search(s)
            or _ABSENT.search(s)
            or (
                events
                and not proof
                and (continuing or date or measured or re.search("社交|全天|了|时长|交流", s))
            )
        )
        private = private_context(s, s)
        purpose = (
            "record"
            if diary or measured
            else "plan"
            if proof
            else "supplement"
            if _COROLLARY.fullmatch(s)
            else "chat"
        )
        yield ClauseAnalysis(
            m.start(),
            m.end(),
            m[0],
            s,
            actor,
            date[0] if date else "",
            "past" if measured or events else "future" if future else "present",
            bool(re.search("没|不|别|拒绝", s)),
            conditional,
            "protected" if diary or private or measured else "ordinary",
            purpose,
            proof[0] if proof else "",
            events,
            tuple(_positions(m[0], m.start())),
            any(lo < m.end() and hi > m.start() for lo, hi in quotes),
            match[0] if (match := _TURN.search(s)) else "",
        )


def safe_planning_text(plan):
    return bool(
        plan.strip()
        and _PLAN.search(plan)
        and not (
            _DEPENDENT.search(plan)
            or _BARE.search(plan)
            or _DIARY_WORD.search(plan)
            or mentions_rating(plan)
            or mentions_measurement(plan)
            or private_context(plan, plan)
        )
    )


def trip_request(parts, route):
    """Allow only a self-contained plan followed by two bare, parsed travel costs."""
    if (
        not parts
        or parts.mixed
        or len(parts.clauses) != 3
        or route["action"] != "plan_activity"
        or route.get("period_window")
    ):
        return ""
    plan, outward, inbound = parts.clauses
    legs = route["updates"].get("legs", {})
    if (
        plan.purpose == "plan"
        and plan.privacy == "ordinary"
        and plan.actor == "self"
        and not plan.conditional
        and re.search("想|帮我排|安排|规划", plan.compact)
        and safe_planning_text(plan.raw)
        and re.fullmatch(rf"去程{legs.get('outbound')}分钟", outward.compact)
        and re.fullmatch(rf"(?:回程|返程){legs.get('inbound')}分钟", inbound.compact)
    ):
        return plan.raw.strip()
    return ""


def split_message(text, *, continuing=False):
    clauses = tuple(analyze(text, continuing))
    record = any(c.purpose == "record" for c in clauses)
    if not record and not any(_TRAVEL.fullmatch(c.compact) for c in clauses):
        return Parts(text, clauses=clauses)
    diary, request, public = [], [], []
    live = ""
    uncertain = False
    separated_cost = False
    for idx, c in enumerate(clauses):
        s = c.compact
        m = _LIVE.search(s)
        if m and not _RECALL.search(s):
            n = int(m[2].translate(str.maketrans("一二两三四五", "122345")))
            if m[1] in ("心情", "情绪"):
                live = "我心情不好" if n <= 2 else "我很开心" if n >= 4 else "我心情一般"
            else:
                live = "我很累" if n <= 2 else "我很有精神" if n >= 4 else "我感觉一般"
            tail = s[: m.start()] + s[m.end() :]
            if _PLAN.search(tail):
                request.append(tail)
                uncertain = True
        elif (
            c.purpose == "record"
            or _DATE.fullmatch(s)
            or _DIARY_WORD.search(s)
            or (record and c.events and not c.evidence)
        ):
            if mentions_measurement(s) and not (
                c.events or mentions_rating(s) or _RECALL.search(s)
            ):
                uncertain = True
            diary.append(s)
            if _SCORE.search(s) and _PLAN.search(_SCORE.sub("", s)):
                request.append(_SCORE.sub("", s))
                uncertain = True
        else:
            request.append(s)
            if _TRAVEL.fullmatch(s):
                continue
            if (
                public
                and idx != public[-1][0] + 1
                and all(_TRAVEL.fullmatch(x.compact) for x in clauses[public[-1][0] + 1 : idx])
            ):
                separated_cost = True
            if (
                c.purpose not in ("plan", "supplement")
                or c.actor != "self"
                or c.conditional
                or c.privacy != "ordinary"
                or (public and idx != public[-1][0] + 1 and not separated_cost)
            ):
                uncertain = True
            public.append((idx, c))
    plan = ",".join(request)
    if not _PLAN.search(plan):
        if not live:
            return Parts(
                text,
                ",".join(c.compact for c in clauses) if record else "",
                local=True,
                clauses=clauses,
            )
        return Parts(plan, ",".join(diary), live, local=True, mixed=bool(plan), clauses=clauses)
    raw = text[public[0][1].start : public[-1][1].end].strip() if public else ""
    unsafe = bool(
        uncertain
        or not safe_planning_text(public[0][1].raw if separated_cost else raw)
        or private_context("检查" if separated_cost else raw or "检查", text)
        or (public and public[0][1].purpose != "plan")
    )
    return Parts(
        plan,
        ",".join(diary),
        live,
        local=unsafe or separated_cost,
        mixed=True,
        no_external=unsafe,
        public="" if unsafe or separated_cost else raw,
        clauses=clauses,
    )

"""A deterministic Chinese route for offline use and explicit constraint checks."""

import re
import unicodedata

from . import journey_text, schedule_text
from .clock import clock, minutes
from .weather import CITIES

_DIGITS = "零一二三四五六七八九"
_NUM = r"[零〇一二两三四五六七八九十百]+"
_TIME = re.compile(
    r"(凌晨|早上|上午|中午|下午|傍晚|晚上|今晚|明早)?(?<!\d)(\d{1,2})(?:[:](\d{1,2})|[点时](半|\d{1,2})?分?)"
)
_SPAN = r"(半|\d{1,3})(个?小时|分钟|分|刻钟)(半)?"
_NO = r"(?:不太想|不想|不愿意?|不要|不考虑|拒绝|别|不)"
_OUTDOORS = r"(?:露天|室外|户外|外面|操场|出门|出去)"
_DECLINE_ACTIVITY = re.compile(
    r"(?:不打算|不准备|没打算|没有想|没想|不喜欢|排除|取消|不是|"
    + _NO
    + r")(?:再)?(?:给我)?(?:把|将)?(?:推荐|安排|排|改成|换成|换为|改为|改去|换去)?"
    r"(?:再)?(?:去做|去打|打|去外面|到外面|去操场|去校园|去|绕|走|选|跑)?$"
)
_IF_CLOSED = r"(?:若是?|如果|要是|万一)(?:泳池|游泳馆|泳馆)?(?:不开|没开|关门|闭馆|没票)"
IF_RAIN = re.compile(
    r"(?:(?:如果|假如|万一|要是|若是?|一旦)(?:外面|天气|预报)?(?:会)?(?:下雨|有雨|降雨|下了雨)(?:了)?"
    r"|(?:下雨|有雨|降雨|天气不好|天气不适合|下起雨)(?:了)?(?=的话|[,，]?(?:就|则|改|换|备选)))"
)
FALLBACK = re.compile(
    rf"(?:不行|不成|不方便|不够|放不下|来不及|游不了|去不了|换不了|做不到|赶不上|没法去|否则|不然|备选|或者|实在没空|{_IF_CLOSED}|{IF_RAIN.pattern})"
    r"(?:的话)?[，,]?(?:我|就|则|再|可以|改成|改|是|想|去|自己|换成)*"
)
_ACTS = [
    ("swim", r"游泳|游个泳|泳池|游几圈|游(?=\d{1,3}分|半小时)"),
    (
        "walk",
        r"散步|散个步|散心|走走|走一[走圈]|走[大小]圈|[大小]圈|遛弯|逛逛|溜达|(?<!往返)(?<!单程)(?<!还要)(?<!路上)(?<!需要)(?<!还得)走(?=个?(?:半|\d{1,3})(?:个?小时|分钟|刻钟)(?!到|才到))",
    ),
    ("basketball", r"篮球|打球"),
    ("badminton", r"羽毛球"),
    (
        "run",
        r"跑步|慢跑|跑几圈|夜跑|跑(?=\d{1,3}分|半小时)|(?<=不)跑(?=了|[,。;!?]|$)|(?<=别)跑(?=了|[,。;!?]|$)",
    ),
    ("cycle", r"骑车|骑行|骑单车|骑自行车"),
    ("study", r"自习(?!室)|学习|复习|刷题|写作业|赶作业|背单词|写论文"),
    ("review", r"整理(?:一下)?笔记|复盘笔记"),
    ("pause", r"原地歇会|原地歇一会"),
    ("read", r"读书|看书|读几页|阅读|看小说|读小说|看课外书|读课外书"),
    ("gym", r"健身|撸铁"),
    ("stretch", r"舒展|拉伸"),
    ("music", r"听歌|听音乐"),
    ("rest", r"休息|睡个?午觉|小憩|歇[一会下歇]|发呆|冥想|午睡|打盹"),
    ("meal", r"吃[饭午早晚]|就餐|食堂"),
    ("coffee", r"咖啡"),
    (
        "chat",
        r"和朋友聊|找朋友|聊聊天|找人聊|(?:找|约|跟|和|与)(?:别人|同学|室友|队友)(?:一起)?聊(?:天|聊|会)",
    ),
]


def _number(m):
    s = m[0].replace("两", "二").replace("〇", "零")
    n = 0
    for k, v in [("百", 100), ("十", 10)]:
        if k in s:
            a, s = s.split(k, 1)
            n += (int("".join(str(_DIGITS.index(t)) for t in a if t in _DIGITS) or "1")) * v
    return str(n + int("".join(str(_DIGITS.index(t)) for t in s if t in _DIGITS) or "0"))


def _length(m):
    val, unit, half = m.groups()[-3:]
    return (
        30
        if val == "半"
        else int(val) * (60 if "小时" in unit else 15 if unit == "刻钟" else 1)
        + (30 if half else 0)
    )


_PREP_ITEM = r"(?:换洗|换衣服?|换装|更衣|洗澡|冲洗|冲澡|淋浴|准备|热身|收尾)"
_PREP = _PREP_ITEM + r"(?:(?:和|与|及|加上?|、)?" + _PREP_ITEM + r"){0,3}"


def _costs(s, *, budget=None):
    u = {}
    for key, words in [
        ("travel", "来回|往返|路上|路程|通勤"),
        ("prep", _PREP),
        ("buffer", "预留|留出|留|缓冲|提前留"),
        (
            "duration",
            "至少游|至少走|至少跑|游泳|游|走路|跑步|活动时长|至少|游够|运动|自习|散步|阅读|读书|休息|打球|打篮球|骑行|锻炼|看书|学习|跑|走|羽毛球|篮球|慢跑|健身|听歌|听音乐|午觉|午睡|拉伸|整理笔记|刷题|复习|骑车|骑单车|骑自行车|背单词|吃饭|散个步|逛逛|散心|做图|制图|绘图|画图|专注|专心学习|做题",
        ),
    ]:
        matches = re.finditer(
            "(?P<role>"
            + words
            + r")(?:时间|合计|一共|大概|需要|要|约|共|最少|至少|算|为|是|就|想|留|出|上|满|个|改为|改成|:)*"
            + _SPAN,
            s,
        )
        items = {}
        for m in matches:
            if budget is not None:
                # “往返一共 15 分钟” cannot also mean a 15-minute free window.
                budget[m.start() : m.end()] = " " * (m.end() - m.start())
            items[m["role"]] = _length(m)
        if items:
            u[key] = sum(items.values()) if key == "prep" else next(iter(items.values()))
    m = re.search(r"(?:来回|往返|来去)(?:各|分别|各要)" + _SPAN, s)
    if m:
        u["travel"] = 2 * _length(m)
    m = re.search(r"单程(?:要|约)?" + _SPAN, s)
    if m:
        u["travel"] = 2 * _length(m)
    return u


def _clocks(s):
    when = []
    period = ""
    for m in _TIME.finditer(s):
        period = m[1] or period
        h = int(m[2])
        v = m[3] or m[4] or "0"
        minute = 30 if v == "半" else int(v)
        if h > 23 or minute > 59:
            raise ValueError("时刻无效，请检查小时和分钟")
        if period in ("凌晨", "早上", "上午", "明早"):
            if h == 12 and period == "凌晨":
                h = 0
        elif period == "中午" and h in (10, 11):
            pass
        elif 1 <= h <= 11 and (
            period in ("中午", "下午", "傍晚", "晚上", "今晚")
            or (not period and h < 8 and not m[3])
        ):
            h += 12
        when.append((clock(60 * h + minute), m))
    return when


def _answer_time(s, facts, pending):
    """Only a direct answer to a time question may fill the missing endpoint."""
    if not pending or pending.get("kind") != "clarify":
        return s
    field = pending.get("awaiting", "both")
    period = re.findall(
        "凌晨|早上|上午|中午|下午|傍晚|晚上|今晚|明早|明晚", pending.get("question", "")
    )
    prefix = re.match(r"(?:那就|大约|大概|从|到|就|那|最晚|最迟|截止|我|是)*", s).end()
    clocks = list(_TIME.finditer(s))
    if clocks and clocks[0].start() == prefix:
        point = clocks[0]
        if not point[1] and not point[3] and int(point[2]) < 12:
            hint = period[-1] if period else ""
            if not hint and field == "end" and facts.get("start"):
                start_hour = minutes(facts["start"]) // 60
                if start_hour >= 12 and int(point[2]) < 12:
                    hint = "下午"
                elif start_hour <= int(point[2]):
                    hint = "上午"
            if not hint and field == "start" and facts.get("end") and minutes(facts["end"]) <= 720:
                hint = "上午"
            s = s[:prefix] + ("晚上" if hint == "明晚" else hint) + s[prefix:]
        if field == "end" and len(clocks) == 1 and not re.search("出发|开始|下课|离开|最早", s):
            s = "截止" + s
    span = re.fullmatch(_SPAN + r"(?:左右|吧)?[。!?]?", s)
    if span and field in ("start", "end"):
        delta = _length(span)
        if field == "end" and facts.get("start"):
            return "截止" + clock(minutes(facts["start"]) + delta)
        if field == "start" and facts.get("end"):
            return clock(minutes(facts["end"]) - delta) + "出发"
    return s


def _times(s, facts, now):
    u = {}
    cleanup = re.search(
        r"(?:提前|预留|留出|留)" + _SPAN + r"(?:用于|用来)?(?:收拾|整理东西|还钥匙|打包)", s
    )
    if cleanup:
        u["buffer"] = _length(cleanup)
        s = s[: cleanup.start()] + "," + s[cleanup.end() :]
    when = _clocks(s)
    if len(when) >= 2:
        u.update(start=when[0][0], end=when[1][0])
        if len(when) > 2:
            u["end"] = (
                min(v for v, _ in when[1:] if v > u["start"])
                if any(v > u["start"] for v, _ in when[1:])
                else u["end"]
            )
    elif when:
        val, m = when[0]
        suffix = s[m.end() : m.end() + 16]
        prefix = s[max(m.start() - 8, 0) : m.start()]
        is_begin = bool(
            re.search("现在是|出发|下课|开始|起始", prefix)
            or (
                re.match("出发|开始|下课|离开", suffix)
                and not re.search("最晚|最迟|截止|待到|留到", prefix)
            )
        )
        is_end = (
            re.match(
                r"前|之前|以前|回来|返回|回到|结束|(?:就|还|必须)?(?:要|得)?回|开会|有课|上课|.{0,5}(?:组会|得去开会|要开会)",
                suffix,
            )
            or re.search(
                r"最晚|最迟|截止|结束|回来|返回|要到|回去|待到|留到|组会|改到|提前到|延到|推到|推至|延长到|离开时间|还钥匙",
                prefix,
            )
            or re.match(
                r"(?:我)?(?:就|还)?(?:得|要|须|必须)(?:走|离开|出发去(?:上课|开会|组会|考试|赶车))|(?:就|我)?(?:得|要|须|必须)?(?:还钥匙|离开教室|退房|交钥匙|交还|闭馆)",
                suffix,
            )
            or (
                facts.get("end")
                and re.search(r"(?:改成|改为)$", prefix)
                and re.search("截止|还钥匙|返回|离开|关门|到期|闭馆", s)
            )
        )
        if re.search(r"(?:现在|此刻|目前)(?:起)?(?:到|至|[-~—–])$", prefix):
            u.update(start=now, end=val)
        else:
            u["end" if is_end and not is_begin else "start"] = val
    budget = list(s)
    u.update(_costs(s, budget=budget))
    if re.search(
        r"(?:不用|不必|无需)(?:再)?(?:预留|留时间|留缓冲)|(?:预留|缓冲)(?:时间)?(?:取消|不用|不要)",
        s,
    ):
        u["buffer"] = 0
    window_text = "".join(budget)
    m = re.search(
        r"(提前|推迟|延后|推后|[往向][前后](?:推|调|移|挪|延|顺延)?|顺延)(?:了|个|约)?" + _SPAN, s
    )
    if m and facts.get("end") and "end" not in u:
        # Bind the shift to its own clause. A later “开始不变” cannot retarget it.
        left = re.split("[,。;!?]", s[: m.start()])[-1]
        right = re.split("[,。;!?]", s[m.end() :])[0]
        key = "start" if re.search("出发|开始|下课|起始", left + right) else "end"
        if facts.get(key) and not re.search(r"(?:不要|不想|不用|别|无需|不再|不)(?:再)?$", left):
            u[key] = clock(minutes(facts[key]) + (-1 if "前" in m[1] else 1) * _length(m))
    m = re.search(_SPAN + "(?:之)?后(?:再)?(?:开始|出门|出发)", s)
    if m and "start" not in u:
        u["start"] = clock(minutes(now) + _length(m))
    if "start" in u and "end" not in u and facts.get("span"):
        u["end"] = clock(minutes(u["start"]) + facts["span"])
    if "end" in u and "start" not in u and not facts.get("start"):
        span = re.search(r"(?:有空|一共|总共|可用|只有|有|空档|还有|只剩)" + _SPAN, window_text)
        if span and not re.match(
            r"(?:后|前|以内|用来|的)?(?:给|写|做|准备|往返|预留|运动|休息)", s[span.end() :]
        ):
            u["start"] = clock(minutes(u["end"]) - _length(span))
    if "end" not in u:
        m = re.search(
            r"(?:只剩|还剩|能用|有空|有|空档|一共|可用|空出|给我|接下来|未来|还有|只有|剩下)(?:大概|约|个)?"
            + _SPAN,
            window_text,
        )
        if not m and not any(k in u for k in ["travel", "prep", "buffer", "duration"]) and not when:
            m = re.match(_SPAN, s)
        if m:
            if (
                not when
                and re.search("上午|下午|傍晚|今晚|晚上|中午|明天|明早|下课后", s)
                and not re.search("现在|接下来|未来|此刻", s)
            ):
                u.update(start=None, end=None, span=_length(m))
                return u
            start = (
                u.get("start")
                or (now if re.search("现在|接下来|未来|此刻", s) else facts.get("start"))
                or now
            )
            u.update(start=start, end=clock(minutes(start) + _length(m)))
    return u


_THIRD_PARTY = re.compile(
    r"(?<!和)(?<!跟)(?<!陪)(?<!找)(?<!约)(?<!与)(?<!其)"
    r"(?:我(?:的)?)?(?:室友|舍友|同学|朋友|同伴|队友|老师|同桌|(?:小(?!时|组|圈|憩)|老)[\u4e00-\u9fff]|他|她)(?:们)?"
    r"(?=(?:自己|也|说|叫我|喊我|约我|邀请我|觉得|建议|想|打算|准备|喜欢|不|要|希望|刚|决定|计划|已经|很|感觉|最近|现在|有点|今天|昨天|明天|明早|晚上|上午|下午|后天|挺))"
    r"[^,。;!?]*?(?=[,。;!?]|(?:但|可是|而)?我(?:更|还是|想|要|只|不|自己|打算)|$)"
)


def self_statement(text):
    """Remove reported wishes, not company phrases such as 和室友一起."""
    text = re.sub(
        r"(?:室友|舍友|同学|朋友|老师|家人|别人|他|她)(?:们)?(?:刚刚?|曾)?(?:说|问|告诉我|提到|发来|表示|认为|以为|觉得)[:：]?"
        r"(?:[“「『‘\"'][^”」』’\"']+[”」』’\"']|[^,。;!?]+)",
        "",
        text,
    )
    text = re.sub(
        r"(?:我)?(?:并|从来)?(?:不是说|并非说|只是提到|只是说|只是举例|没(?:有)?说|没(?:有)?想|没表示|没同意|没答应|未同意)[^,。;!?]*",
        "",
        text,
    )
    return _THIRD_PARTY.sub("", text)


def _explicit_permission(text, pattern):
    # A question, condition or quotation cannot reinstate a revoked capability.
    return any(
        re.fullmatch(
            r"(?:我|我现在|请|现在|还是|你|再|那|这次|这次我|同意|重新|已经|帮我|给我)*"
            r"(?:" + pattern + r")(?:再安排|再规划|再重排)?(?:了|吧|一下|啦)?",
            part,
        )
        for part in re.split(r"[,。;!]", self_statement(text))
        if part
    )


# A venue or manner can separate the governing verb from its object.
# Strip only modifiers, never a conjunction, verb or other predicate.
_MODIFIER = re.compile(
    r"(?:(?:在|去|到|沿着?|绕着?|顺着?|沿着)(?:我们)?(?:学校的?|校园的?)?(?:学校|校园|校内|操场|楼下|湖边|河边|图书馆|公园|宿舍|室内|户外|室外|附近|教室|小区|外面|寝室|林荫道|校道)(?:里|内|旁边|附近|外)?"
    r"|环湖|沿湖|戴着?耳机|带着?耳机|安静地?|慢慢地?|独自|一个人|和朋友一起|一起|先去|出去|出门|去趟|去)(?:去)?$"
)


def governor(s):
    for _ in range(4):
        shorter = _MODIFIER.sub("", s)
        if shorter == s:
            break
        s = shorter
    return s


def _goals(s, evidence=None):
    """Resolve polarity for coordinated objects, in utterance order."""
    mentions = sorted(
        (m.start(), m.end(), key)
        for key, regex in _ACTS
        for m in re.finditer(regex, s)
        if not (
            key == "swim"
            and m[0] == "泳池"
            and re.match(
                "(?:今天|明天|已|突然|临时|刚刚){0,3}(?:没开|关门|不开|开放|已开|确认|开着|正常|暂停|闭馆|开不开)",
                s[m.end() :],
            )
        )
    )
    chosen, bans = [], []
    scope = list(s)
    i = 0
    while i < len(mentions):
        left, right, _ = mentions[i]
        j = i + 1
        comma = None
        while j < len(mentions):
            gap = s[right : mentions[j][0]]
            if gap and not re.fullmatch(r"(?:、|,|和|跟|与|或(?:者)?|以及|还有|及)(?:去|打)?", gap):
                break
            if gap.startswith(",") and comma is None:
                if re.search(
                    r"(?:想|喜欢|决定|我要|打算|安排|希望|准备|想要|计划|还是|到\d{1,2}(?:点|:\d\d))[^,。;!?]{0,16}$",
                    governor(s[:left]),
                ):
                    break
                comma = j
            right = mentions[j][1]
            j += 1
        # A comma alone ends a refusal unless a plural predicate follows the list.
        postfix = re.match(
            r"(?:这[两三几]项)?(?:我|都|全部|全都|一概|统统|也|先|就|还是|这次){0,4}(?:不想|不要|不走|不绕|不选|不行(?!就|的话|则|改|换|,)|不去|不考虑|不喜欢|别安排|别排|算了)",
            s[right:],
        )
        if comma is not None and not (postfix and re.search("都|这|全部|统统|一概", postfix[0])):
            j = comma
            right = mentions[j - 1][1]
            postfix = None
        prefix = governor(s[max(0, left - 32) : left])
        negative = bool(postfix or _DECLINE_ACTIVITY.search(prefix))
        if negative:
            # In "不要跑步或者游泳", 或者 belongs to the denial, not to a fallback.
            scope[left:right] = " " * (right - left)
        for pos, end, key in mentions[i:j]:
            kind = key
            if key == "walk" and s[pos:end].endswith(("大圈", "小圈")):
                kind = "long_walk" if "大圈" in s[pos:end] else "short_walk"
            place = re.search(
                r"(?:在|去|到)(?:我们)?(?:学校的?|校园的?)?(学校|校园|校内|操场|公园|小区|图书馆|教室|宿舍|湖边|河边|楼下)(?:里|内|旁边|附近)?(?:去)?$",
                s[:left],
            )
            site = ("校园" if place[1] in ("学校", "校内") else place[1]) if place else None
            if evidence is not None:
                # Keep offsets only until reconciliation. Passing a venue is weak
                # evidence of a goal, unlike a named, directly requested activity.
                weak = (
                    bool(re.search("路过|经过|就在|靠近|从|去过|离开|刚到", prefix))
                    and not negative
                )
                evidence.append(
                    dict(
                        actor="self",
                        target=kind,
                        span=(pos, end),
                        site=site,
                        polarity="deny" if negative else "want",
                        strength="weak" if weak else "explicit",
                    )
                )
            if negative:
                if not site:
                    bans.append(kind)
            else:
                if re.search(r"(?:还是|改成|改为|换成|现在想|重新想|改去)(?:去|想|要)*$", prefix):
                    bans = [k for k in bans if k not in (key, kind)]
                chosen.append((pos, key))
        i = j
    return chosen, bans, "".join(scope)


# A piece of work can be background even if a previous plan is active.
_TASK = r"(?:[\u4e00-\u9fff]{0,6})(?:作业|实验|论文|报告|项目|考试|测试|小测|课程|上课|汇报|会议|组会|答辩)"
_COMPLETION = r"(?:没(?:有)?(?:做完|写完|完成)|(?:做完|写完|完成|结束|交完|交了)(?:了)?)"
_BACKGROUND = re.compile(
    rf"(?:{_COMPLETION}{_TASK}|{_TASK}(?:还|已经|刚刚?|都|已|也)?{_COMPLETION})"
)


_FEEDBACK = re.compile(
    r"没(?:能去|去|完成|做完|来得及|执行|有去|赶上)|(?:做|走|跑|看|读|游|练|骑|听)完了|已完成|完成了|反馈|这次不喜欢|最终没|实际没"
)


NO_WRITE = re.compile(
    r"(?:别|不|不要|不用|无需|不必|不想|禁止|不需要|不允许|请勿)(?:给我|再|帮我|把这次|把这条|把本次)*"
    r"(?:做?反馈|作反馈|记(?!得)(?:录|下来|下|为|入)?(?:反馈|这次|了)?|登记|保存|写入|提交|上报|上传|填写|写进)"
)
_NO_REPLAN = re.compile(
    r"(?:别|不必|不用|无需|不需要|不要|不想|请勿|禁止)(?:再|给我|帮我|重新|另行|去|直接)*"
    r"(?:重排|重算|重新安排|改约|改动计划|调整计划|换计划)"
)
# Require a whole refusal. “别排跑步” excludes a candidate, and
# “来不及就不安排” is a conditional constraint, not a blanket refusal.
_DECLINE_PLANNING = re.compile(
    r"(?:但|不过|还是|那|我|请|先|现在|今晚|今天|明天|暂时|这次|什么都|什么也|就|目前|麻烦|任何活动都|任何安排都|什么安排都|什么活动都){0,8}"
    r"(?:别|不|不用|不想要?|不必|不需要|不要|无需|请勿|停止)"
    r"(?:再|继续|帮我|给我|为我|你|替我|重新|做|提供|任何|制定|活动){0,6}(?:推荐|安排|排|规划|计划|给建议|建议)"
    r"(?:任何|什么|其他|新的|别的|下一项|接下来的|一个)?(?:活动|计划|行程|事情?|任务|建议|方案|东西)?(?:了|吧|啦|哈|啊|哦|呀){0,3}"
)


def _declines_planning(text):
    for part in reversed(re.split("[,。;!?]", text)):
        if _DECLINE_PLANNING.fullmatch(part) or re.fullmatch(
            r"(?:我|今天|先|暂时)*(?:任何|什么|所有)(?:安排|活动|计划|建议)(?:也|都|一律)?(?:不要|不用|不要了|不需要|别排了)",
            part,
        ):
            return True
        if re.search("改为|改成|换成|我想去|还是想|还是帮我|请安排|重新安排", part):
            return False
    return False


_USE_BACKUP = re.compile(
    r"(?:^|[,。;!?])(?:请|那|那就|就|先|还是|我|想|麻烦|给我|帮我|决定|直接)*"
    r"(?:改用|换成|改成|改选|选|选择|换到|按|选用|用)(?:之前的|原来的|刚才的|这个)?备选(?:方案)?"
)
CANCEL = re.compile(
    r"(?:(?:算了|都不要了|这次不去了)[,。!]?)?(?:请|帮我)?"
    r"(?:取消|清空|撤掉|删掉|放弃|作废|撤销)(?:我|今天|明天|这次|这回|刚才|上一个|当前|原来|之前|那个|这个|刚刚|本次|全部|所有|的)*"
    r"(?:活动安排|活动计划|活动|计划|安排)(?:吧|了)?[。!]*$"
)


def opt_outs(text):
    """Apply explicit tool refusals even when a time or task needs clarification."""
    s = self_statement(re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)))
    out = {}
    refusal = r"(?:跳过|略过|跳掉|关闭|关掉|禁用|停用|停止|不允许|不可以|不希望|不同意|不需要|不许|请勿|禁止|勿|别|不必|无需|不要|不用|不想|拒绝|不)"
    tool = r"(?:精力日记|精力预测|精力评分|评分|打分|日记|历史|预测|模型|天气|预报|联网)(?:预报|查询|预测|功能|工具|服务){0,2}"
    verb = r"(?:再|还|被|帮我|给我|去|联网|在线|参考|查看|读取|读|查询|预估|用|使用|看|查|打开|访问|我|当地|实时|一下|的|今天的|昨天的|查阅|调)"
    seq = tool + r"(?:(?:和|或|、|跟|及|以及|或者)" + verb + r"*" + tool + r")*"
    for match in re.finditer(
        refusal
        + verb
        + r"*"
        + seq
        + "|"
        + seq
        + r"(?:都|就|先|也|请|暂时){0,4}"
        + refusal
        + verb
        + r"+"
        + "|"
        + seq
        + r"(?:预报|查询|预测|功能|服务|工具){0,2}(?:先|就|都|也|请|这次|暂时){0,4}(?:跳过|略过|关闭|关掉|关了|禁用|停用|停止|停一下|不要了|别查|不要查|别用|不用了)",
        s,
    ):
        if re.search("天气|预报", match[0]):
            out["skip_weather"] = True
        if re.search("日记|预测|历史|模型", match[0]):
            out["skip_forecast"] = True
    if re.search(
        _NO + r"(?:再|要|去|来|读取|使用|用|看|参考|根据|调用|查|我的|今天的|这次)*"
        r"(?:精力日记|精力预测|日记|历史|预测|模型)",
        s,
    ):
        out["skip_forecast"] = True
    if re.search(
        _NO + r"(?:再|去|帮我|给我|用|调用|联网|查|看|查询|参考|当地|今天的|实时|一下|的)*"
        r"(?:天气|预报)",
        s,
    ) or re.search(r"天气(?:就|先)?(?:别|不必|不要|不用)查", s):
        out["skip_weather"] = True
    return out


def _new_request(route, text):
    """A feeling alone can refresh a plan, but is not a request after completion."""
    if route["action"] == "select_backup":
        return True
    if route["action"] != "plan_activity":
        return False
    clauses = re.split("[,。;!?]", text)

    def declined(part):
        return _NO_REPLAN.search(part) or re.search(
            r"(?:别|不要|不想|不用|不需要|请勿|不必|无需|不)(?:再|给我|帮我|重新|接着|继续|往下)*(?:推荐|安排|规划|建议|排)",
            part,
        )

    # Scope a refusal to its own clause. A later explicit replacement remains
    # actionable; a mood, time reference or exclusion alone is insufficient.
    last_stop = max((i for i, part in enumerate(clauses) if declined(part)), default=-1)
    if last_stop >= 0:
        after = ",".join(clauses[last_stop + 1 :])
        return bool(
            route["updates"].get("activity")
            and re.search(r"改为|换成|改成|想去|我想|就去|给我|安排|推荐|想看|想读", after)
        )
    return bool(
        route["updates"].get("activity")
        or {"start", "end", "span"} & route["updates"].keys()
        or re.search("安排|规划|推荐|改约|重排|做什么|干什么", text)
    )


def _weather_order(s):
    """Turn a paired dry/wet conditional into primary and conditional fallback."""
    wet = r"(?:(?:如果|假如|要是|若)?(?:有雨|下雨|雨天|天气不好)(?:的话)?(?:则|就)?)"
    dry = r"(?:(?:如果|假如|要是|若)?(?:不下雨|没雨|无雨|晴天|天气好)(?:的话)?(?:则|就)?)"
    clause = r"([^,。;!?]+)"
    s = re.sub(
        wet + clause + "[,。;](?:" + dry + "|否则)" + clause, lambda m: m[2] + ",下雨就" + m[1], s
    )
    s = re.sub(dry + clause + "[,。;]" + wet + clause, lambda m: m[1] + ",下雨就" + m[2], s)
    return re.sub(r"(?:如果|假如|要是|若)?(?:不下雨|没雨|无雨)(?:的话)?就", "", s)


_ONE_OPTION = re.compile(
    r"二选一|(?:只|仅)(?:保留|要|留)主选|"
    r"(?:(?:只|仅)(?:要|留|保留|给我)|(?:选|挑)(?:出)?)(?:一|1)(?:个|项)"
    r"(?:合适的)?(?:建议|方案|活动|选择)?(?:就好|就行)?(?:吧|呗)?(?=[,。;!?]|$)|"
    r"(?:别|不用|不想|不要|不再|不需要|不接受|取消|去掉|删掉|无需)(?:再|给我|提供|留|推荐|列|安排|给|要|任何){0,4}备选(?:方案|活动)?|"
    r"备选(?:活动|方案)?(?:先|就)?(?:不要了?|取消|不用了?|算了|去掉|删掉|撤掉|移除)|"
    r"(?:只|仅)(?:要|需|需要|给我|给|想要|保留|推荐){0,3}(?:一|1)个(?:建议|方案|活动|选择)"
)
_ADD_BACKUP = re.compile(
    r"(?:^|[,。;!?])(?:请|帮我|我|那|能否|能不能|能|这次|也|可以|再|另|还|想|需要|希望){0,6}"
    r"(?:给|留|要|加|添加|提供|推荐|列|安排|补|恢复)(?:我)?(?:一|1)?(?:个|项|种)?(?:新的)?备选"
)
_BACKUP_EDIT = re.compile(
    r"备选(?:活动|方案)?(?:的)?(?:时间|时长|来回|往返|路程|换洗|准备|收尾|改为|改成|持续)"
)


def _cost_edits(s):
    """Costs attached to a named backup cannot overwrite the primary's costs."""
    s = re.sub(r"(?<=备选)活动的时长", "活动时长", s)
    s = re.sub(r"(?<=备选)的?(?:时间|时长)", "活动时长", s)
    return s


# “好了一点” is a degree, while “下午一点”“十一点” and
# “一点到两点” denote real times. Keep the latter for the clock parser.
_DEGREE = re.compile(
    r"(?:[松短长晚早近远多慢少轻快好静差累低小大高细缓久宽紧迟远闲]|"
    r"[多少再][读看走睡跑留歇学玩]|清净|暖和|清凉|凉快|随意|清静|缓过来|提前|推迟|延后|舒服|好受|省时|"
    r"[往向][前后](?:推|调|移|挪|延)?|稍微|稍稍|好转|轻松|平静|冷静|放松|放空|休息|开心|消气|[消好静慢少累大小差低高松短轻快多]了|"
    r"(?:好受|缓和|轻松|冷静|放松|缓过来|平静|好转|舒服|恢复|开心|消气)了)$"
)


def _degree_words(text):
    def substitute(match):
        if re.match(r"(?:儿)?(?:也|都)(?:没|不)", text[match.end() :]):
            return "完全"
        if match[0] == "一点点" or re.match(
            r"(?:儿|力气|精神|希望|精力|余地|余量|空间|信心|心情|勇气|耐心|动力|兴趣|好感|胃口|睡意|都没有)",
            text[match.end() :],
        ):
            return "些"
        if not _DEGREE.search(text[: match.start()]):
            # A bare "一点" with an adjective or a following modifier is an
            # amount. Keep standalone times and explicit periods intact.
            if not re.search(
                r"凌晨|中午|上午|下午|早上|晚上|明天|今晚|改到|从|到|约在|改成|最晚|最迟|截止",
                text[max(0, match.start() - 3) : match.start()],
            ):
                if re.match(r"的|地|些|点", text[match.end() :]) or re.search(
                    r"安稳|自在|舒适|舒坦|耐心|省心|省力|安静|安全|轻巧|安逸|柔和|自然|温暖|好玩|悠闲|轻快|暖心|随和|简单|凉爽|轻柔|平和|方便|偏僻|安宁",
                    text[max(0, match.start() - 2) : match.start()],
                ):
                    return "些"
            return match[0]
        if re.match(
            r"(?:到|至|-|~)(?:下午|早上|上午|晚上)?[0-9一二两三四五六七八九十]+[点时:]|半(?!小时)|[0-9一二三四五六七八九十]",
            text[match.end() :],
        ):
            return match[0]
        return "些"

    return re.sub(
        r"(?<![零〇一二两三四五六七八九十百])一点点?", substitute, text.replace("有一点", "有些")
    )


# "自己决定" does not mean "go alone". Share the same scope for both polarities.
_ALONE = r"(?:独自|一个人|独处|自己(?=去|走|静|歇|待|呆|看书|读书|自习|散步|休息|听歌|听音乐|运动|跑步|学习|阅读|凉快|放松))"
_LISTEN = re.compile(
    r"想(?:跟你|和你)(?:聊聊|说说|吐槽)|想(?:找人|找个人)?说说|(?:别|不用|不需要)(?:再)?(?:给我|给|提)建议|"
    r"(?:只|就)想(?:倾诉|聊聊|说说|吐槽|抱怨|说几句)|先听我|听我说|听我讲|陪我聊|让我说完|别分析|别给建议|不用建议|先别安排|听我吐槽|能听听我"
)
_EXPLAIN = re.compile(
    r"(?:为什么|为啥|凭什么|为何|解释一下|解释下|(?<!想)(?<!找人)说说|怎么(?:会|又|还|这样|这么|给我|没|把|是|只|让我|就|问))[^。!?;]{0,14}"
    r"(?:安排|排|选|推荐|建议|这段|时段|时间|让我|叫我|问我|小时|分钟|用满|留空|余量|问.*几点|看书|散步|独处|备选|主选|休息)|"
    r"(?:你|刚才|之前)(?:为什么)?(?:会)?(?:排|选|推荐).{1,12}(?:理由|原因|依据)|"
    r"(?:推荐|建议|安排|排这个|这么排|这样排|这次|这个计划|选这个|选它).{0,8}(?:原因|理由|依据|怎么想)|"
    r"怎么又问|怎么没排满|怎么安?排的|怎么选的|为啥是这个|为什么是这个|(?:刚才|之前|上次).{0,5}不是说.+吗"
)
# A chat with someone else can be a proposed activity or the background
# to a request. Only the latter permits dropping the introductory clause.
_PAST_CHAT = re.compile(
    r"(?:跟|和|与|找)(?:同学|室友|朋友|别人|队友)聊(?:完天?|天[以之]?后|了|天的?时)|"
    r"(?:刚刚?|之前|后来|上次|刚才|昨天).{0,9}(?:同学|室友|朋友|别人|队友)聊天"
)
_CHAT_QUESTION = re.compile(
    r"^(?:我想|咱们|我们|一起|先|来|随便|简单|就|可以)*聊(?:聊|天|聊天|几句|会儿?)(?:吧|吗|嘛|好不好|好吗|呀)?[!?。]*$|"
    r"(?:跟我|和我|陪我|找你|跟你|和你)(?:随便|简单|再|先)?聊|(?:说|讲)(?:个|一个)?笑话|"
    r"(?:和你|跟你)(?:聊天|聊聊)|(?:想|要|跟|向|给).{0,6}道歉.{0,12}(?:怎么说|开口)|"
    r"(?:帮我|替我)(?:把|将).{0,12}(?:话|短信|消息|邮件|措辞).{0,5}(?:改|润色)|"
    r"(?:怎么|怎样|如何)(?:道歉|和解|才能|和好|跟|(?:向|和|对).{0,6}(?:说|开口|道歉|沟通|谈|解释|提)|开口|回(?:应|复|他|她)|面对|安慰|提高|说服|理解|学会|坚持)|"
    r"怎么说(?:才|比较|更|能|呢|好|合适)|(?:我要|我该|我应该)?怎么做才(?:好|合适)|你觉得呢|我想跟你聊|我想聊聊|"
    r"(?:为什么|为啥|怎么)(?:我|你|会|有点|感觉|这么|那么)*(?:难过|难受|开心|焦虑|烦|累|伤心)|"
    r"(?:有什么|教我|分享|给点).{0,20}(?:技巧|窍门|方法|诀窍)|不是要排活动|你(?:能|会|可以)做什么|"
    r"(?:帮我|替我)(?:组织|斟酌|想想).{0,6}(?:语言|措辞|怎么说)|"
    r"(?:帮我|替我)(?:写|改|润色|起草).{0,12}(?:话|消息|短信|邮件|文案|措辞)|^(?:谢谢你?|在吗|你好|嗨|哈喽|多谢)[!?。]*$"
)


def _explanation(s, pending):
    if re.search(
        r"怎么(?:给我|帮我|来|重新)?(?:安?排|规划)(?:好|才好|比较好|合适|合理|一下)?(?:呢|啊|呀|嘛)?[。?!]*$",
        s,
    ):
        return None
    dispute = bool(
        pending
        and re.search("不是(?:说|要|从)?", s)
        and re.search("吗|[?]", s)
        and len(_TIME.findall(s)) == 2
    )
    if (
        not dispute
        and not _EXPLAIN.search(s)
        and not (
            pending
            and pending.get("kind") in ("plan", "review", "clarify")
            and re.fullmatch(
                r"(?:那|这|这是)?(?:为什么|为啥|怎么回事|怎么想的|说说理由|解释一下)(?:啊|呢|呀)?[。!?]*",
                s,
            )
        )
    ):
        return None
    if re.search(
        r"(?:请|帮我|给我|还是|现在|那就|重新|直接|我要|我想|那|,)(?:改到|改成|改为|换成|重排|重新排|换一个|取消)|(?:^|[,。!?])(?:改成|改到|改为|换成|重排|重新安排|取消安排)",
        s,
    ):
        return None
    try:
        times = [time for time, _ in _clocks(s)]
    except ValueError:
        times = []
    return dict(
        action="review",
        explain=True,
        local_only=True,
        updates={},
        quoted=times if len(times) == 2 else [],
        about_question=bool(re.search("问|追问|多个时段", s)),
    )


def understand(text, facts, now, *, split=True, pending=None):
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))
    s = _degree_words(s)
    s = s.replace("明晚", "明天晚上").replace("提早", "提前")
    s = re.sub(r"(?<![\d:点时])(\d{1,2})(?=(?:到|至|[-~—–])\d{1,2}点)", r"\1点", s)
    s = s.replace("点一刻", "点15分").replace("点三刻", "点45分")
    s = s.replace("同一时间", "相同时段").replace("同一时段", "相同时段")
    s = re.sub(_NUM + r"(?=点|时(?!段|间)|分钟|分|个?小时|刻钟|前|到|$)", _number, s)
    s = re.sub(_NUM + r"(?=个半小时)", _number, s)
    s = re.sub(r"(\d{1,2})个半小时", r"\1小时半", s)
    # Only normalize minute digits after an actual hour, e.g. 十点十五.
    s = re.sub(r"(?<=\d[点时])" + _NUM, _number, s)
    if pending and pending.get("missing_task"):
        answer = re.fullmatch(
            r"(?:报告|作业|实验|论文|必做任务|任务)?(?:大约|大概|需要|要|约|估计)*("
            + _SPAN
            + r")(?:左右|吧)?[。!]?",
            s,
        )
        if answer:
            s = answer[1]
    if pending and pending.get("missing_task") and re.fullmatch(_SPAN + r"[。!]?", s):
        saved = pending["question"]
        needle = pending["missing_task"]
        normalized = re.sub(r"\s+", "", unicodedata.normalize("NFKC", saved))
        if needle in normalized:
            expanded = normalized.replace(needle, needle + s.rstrip("。!"), 1)
            route = understand(expanded, facts, now, pending=None, split=False)
            route["local_only"] = True
            return route
    if _PAST_CHAT.search(s):
        background = re.split(r"[,。;!?]", s, maxsplit=1)
        if (
            len(background) == 2
            and _PAST_CHAT.search(background[0])
            and not _TIME.search(background[0])
        ):
            rest = background[1].lstrip(",。;!?")
            if rest and (
                _TIME.search(rest)
                or _explanation(rest, pending)
                or re.search(
                    r"改成|改到|换成|改为|重排|安排|取消|提前|推迟|延后|截止|我要|想去|想自己|想一个人|天气|反馈|预测",
                    rest,
                )
            ):
                s = rest
        if _PAST_CHAT.search(s) and not re.search("重排|排个|帮我排|改成|改到|改为|帮我安排", s):
            return dict(
                action="listen", updates={}, listen_only=True, local_only=bool(_TIME.search(s))
            )
    # A participant in a disagreement does not become a companion for an activity.
    if (
        pending
        and pending.get("listening")
        and re.search(
            r"(?:他说|她说|同学说|队友说|同伴说|凭什么|冤枉|误会|委屈|明明).{0,18}(?:我|他|她)|(?:一个人|自己).{0,12}(?:做完|忙到|做了)",
            s,
        )
        and not re.search(
            r"反馈|活动|打卡|上次安排|计划|重排|帮我排|改约|(?:想|要)(?:去|待|呆|静)", s
        )
    ):
        return dict(
            action="listen",
            updates={},
            listen_only=True,
            continuing=True,
            local_only=bool(_TIME.search(s)),
        )
    if _CHAT_QUESTION.search(s) and not (
        _TIME.search(s)
        or _FEEDBACK.search(s)
        or re.search(r"规划|重排|查询|预报|天气|精力预测|取消安排|确认|帮我安?排", s)
    ):
        return dict(action="listen", updates={}, listen_only=True)
    # A question followed by an explicit new instruction contains two windows.
    # Resolve only the new command; a question alone remains read-only.
    correction = re.split(
        r"[?,。;!](?=(?:请|帮我|那就|给我)?(?:改到|改成|改为|换成|重新安排|重排|取消安排))", s, 1
    )
    if len(correction) == 2 and _explanation(correction[0], pending):
        s = correction[1]
    why = _explanation(s, pending)
    if why:
        return why
    field = "end" if re.search("截止|结束|回来|返回|得走|离开", s) else "start"
    if (
        facts.get(field)
        and not _TIME.search(s)
        and re.search(
            r"(?:开始|出发|下课|起始|截止|结束|回来|返回|得走|离开).{0,8}(?:提前|早|推迟|延后|晚|[往向][前后](?:推|调|移|挪|延)?)些|"
            r"(?:早|晚|提前|推迟)些(?:出发|开始|结束|回来|返回|离开)",
            s,
        )
    ):
        if re.search(r"(?:不想|不要|不用|不必|别|不)(?:再)?(?:提前|早|推迟|延后|晚)", s):
            return dict(
                action="listen", updates={}, local_only=True, response="好，原来的时间不变。"
            )
        shift = -1 if re.search("提前|早些|[往向]前", s) else 1
        label = "开始" if field == "start" else "结束"
        return dict(
            action="clarify",
            local_only=True,
            updates={},
            adjustment=dict(field=field, direction=shift),
            reason=f"原来是 {facts[field]} {label}。想{'提前' if shift < 0 else '推迟'}几分钟？也可以直接告诉我新的{label}时间。",
        )
    if pending and pending.get("adjustment"):
        edit = pending["adjustment"]
        field = edit["field"]
        span = re.fullmatch(r"(提前|延后|推迟|就|那就)?" + _SPAN + r"(?:左右|吧)?[。!?]?", s)
        value = re.fullmatch(
            r"(?:那就|改成|换成|就在|就|改到|改为|换到|最迟|最晚|提前到|推迟到|延后到)?(?:凌晨|上午|下午|早上|晚上|中午|傍晚)?\d{1,2}(?:点(?:半|\d{1,2}分?)?|:\d{2})(?:好了|吧|就好)?[。!?]?",
            s,
        )
        if span and facts.get(field):
            direction = {"提前": -1, "延后": 1, "推迟": 1}.get(span[1], edit["direction"])
            new = minutes(facts[field]) + direction * _length(span)
            if (
                not 0 <= new < 1440
                or (field == "start" and facts.get("end") and new >= minutes(facts["end"]))
                or (field == "end" and facts.get("start") and new <= minutes(facts["start"]))
            ):
                return dict(
                    action="clarify",
                    local_only=True,
                    updates={},
                    adjustment=edit,
                    reason="这个改法会跨天或让结束早于开始。想改到当天几点？",
                )
            s = clock(new)
        if value or span:
            s = ("开始" if field == "start" else "截止") + s
    own = self_statement(s)
    if own != s and not own.strip(",。;!?"):
        return dict(action="listen", updates={}, local_only=True)
    s = re.sub(
        r"(?:刚刚?|已经|刚才)(?:去|打)?(?:跑步|走路|游泳|骑行|散步|打球|自习)(?:结束|回来|回来了)(?=[,。;!?])",
        "",
        own,
    )
    intended_day = (
        "tomorrow" if re.search("明天|明早", s) else "today" if re.search("今天|今晚", s) else None
    )
    if intended_day and intended_day != facts.get("when", "today"):
        facts = {
            k: v
            for k, v in facts.items()
            if k
            not in (
                "agenda",
                "pending_event",
                "pending_position",
                "pending_begin",
                "track_here",
                "walk_history",
                "legs",
                "latest",
                "pool_hours",
            )
        }
    if facts.get("agenda"):
        s = schedule_text.task_text(s, facts["agenda"])
    if _BACKGROUND.search(s) and not re.search(r"反馈|这次计划|刚才的安排|记成|登记", s):
        # A task still to do ("得先完成报告") is different from reported past work.
        s = _BACKGROUND.sub(
            lambda m: (
                m[0] if re.search(r"先|还要|需要|得|必须|要|再|然后", s[: m.start()][-2:]) else ""
            ),
            s,
        )
        if not re.search(r"[\u4e00-\u9fff\d]", s.strip("我已刚经了,。;!?")):
            return dict(action="listen", updates={}, local_only=True)
    if CANCEL.fullmatch(s) or any(
        CANCEL.fullmatch(p)
        or re.fullmatch(
            r"(?:请|当前|刚才|今天|明天|这次|这回|本次|原来|的|把)*(?:计划|安排)(?:请|先)?(?:取消|作废|撤销)(?:掉|了|吧)?",
            p,
        )
        for p in re.split(r"[,。;!?]", s)
        if p
    ):
        return dict(action="cancel", updates={}, local_only=True)
    if _NO_REPLAN.search(s) and (not _FEEDBACK.search(s) or NO_WRITE.search(s)):
        return dict(
            action="listen", updates={}, local_only=True, response="未记录反馈，当前安排保持不变。"
        )
    event = _FEEDBACK.search(s)
    if NO_WRITE.search(s) and (event or re.search(r"记(?:录|反馈|下来)|写入|登记|保存", s)):
        if split:
            parts = re.split("[,。;!?]", s)
            rest = ",".join(
                p for p in parts if p and not (NO_WRITE.search(p) or _FEEDBACK.search(p))
            )
            if rest:
                follow = understand(rest, facts, now, split=False)
                if _new_request(follow, rest):
                    return dict(follow, local_only=True, no_record=True)
        return dict(
            action="listen", updates={}, local_only=True, response="未记录反馈，当前安排保持不变。"
        )
    if not event and _declines_planning(s) and not _LISTEN.search(s):
        return dict(
            action="listen",
            updates={},
            local_only=True,
            response="好，先不安排新的活动。想聊聊的话，我在听。",
        )
    completed = bool(event and re.search(r"完了|已完成|完成了", event[0]))
    if split and event:
        separator = re.search("[,。;!?]", s[event.end() :])
        if separator:
            end = event.end() + separator.start()
            rest = s[end + 1 :]
            follow = understand(rest, facts, now, split=False)
            if follow["action"] == "plan_activity" and _new_request(follow, rest):
                report = understand(s[:end], facts, now, split=False)
                if report["action"] == "feedback":
                    if report["reason"] == "done" and follow["updates"].get("feeling") == "tired":
                        report["followup_feeling"] = follow["updates"].pop("feeling")
                    report.update(followup=follow, local_only=True)
                    return report
    if schedule_text.undo(s):
        return dict(action="undo", updates={}, local_only=True)
    # A subsequent class specified as 八点到九点 within 20:00–22:00
    # inherits the established period. Explicit morning/24-hour times win.
    if (
        facts.get("start")
        and facts.get("end")
        and (
            facts.get("pending_event")
            or re.search("课|组会|会议|班会|例会|会改|会延|会提前|会推|会顺|讲座|答辩|开会", s)
        )
    ):
        clocks = list(_TIME.finditer(s))
        if (
            len(clocks) == 2
            or (len(clocks) == 1 and (facts.get("pending_event") or facts.get("agenda")))
        ) and all(not m[1] and not m[3] and 0 < int(m[2]) <= 12 for m in clocks):
            i, j = minutes(facts["start"]), minutes(facts["end"])
            if (i >= 720 or j <= 720) and not re.search("明天|明日|今晚|今天", s):
                pos = clocks[0].start()
                s = s[:pos] + ("晚上" if i >= 720 else "上午") + s[pos:]

    def duration(w):
        return _length(re.fullmatch(_SPAN, w))

    try:
        s, venue = journey_text.venue(s, _clocks)
        s, changes, issue = schedule_text.parse(
            s,
            facts.get("agenda"),
            _clocks,
            duration,
            facts.get("pending_event"),
            facts.get("pending_position"),
            facts.get("pending_begin"),
        )
    except ValueError as exc:
        changes, issue = {}, str(exc)
    if issue:
        return dict(
            action="clarify",
            updates={},
            local_only=True,
            reason=issue,
            missing_task=changes.get("missing_task") if changes else None,
        )
    # "除了散步都不要" accepts the exception. The trailing negation
    # does not apply to the mention preceding it.
    s = re.sub(
        r"除了?([^,。;!?]{1,12}?)(?:以外|之外)?,?(?:其他的?|别的|其余)?(?:一概|都|全)(?:不想要?|不要|不考虑|不行|别安排)",
        r"只允许\1",
        s,
    )
    # Some conditional fallbacks are a request to leave the slot empty.
    abstain = re.search(
        r"(?:如果|万一|要是|若)?(?:下雨|有雨|来不及|不够时间|天气不好|不行)(?:了|的话)?"
        r"(?:就|则|干脆)?(?:别安排|不安排|不去了|算了|不出门|取消|放弃|不去|先不去)(?:了|吧)?(?=[,。;!?]|$)",
        s,
    )
    if abstain:
        s = s[: abstain.start()] + "," + s[abstain.end() :]
    single = _ONE_OPTION.search(s)
    s = _ONE_OPTION.sub(",", s)
    s = journey_text.wording(_weather_order(_cost_edits(s)))
    # Keep the request prefix out of a new backup's activity and price.
    s = re.sub(
        r"(^|[,。;!?])(?:那|就|再|请|帮我|另外|还|想|我){0,6}(?:加|增加|添加|安排|留)(?:一|1)?(?:个|项)?"
        r"([^,。;!?]{1,42}?)的备选(?:方案|活动)?(?:吧|呗|吗)?(?=[,。;!?]|$)",
        r"\1备选是\2",
        s,
    )
    # Bind a trailing “作备选” to its own clause before assigning locations and costs.
    s = re.sub(
        r"(^|[,。;!?])([^,。;!?]{1,42}?)(?:可以)?(?:作为|作|当作|当|做|是|列为|算)备选(?:方案)?(?:吧|呗|吗)?(?=[,。;!?]|$)",
        r"\1备选是\2",
        s,
    )
    s, fields = journey_text.mask(s, duration)
    try:
        clock_text = _answer_time(s, facts, pending)
        u = _times(clock_text, facts, now)
        times = list(_TIME.finditer(clock_text))
        bare_pair = (
            (intended_day or facts.get("when")) == "tomorrow"
            and len(times) == 2
            and all(not m[1] and not m[3] and 1 <= int(m[2]) <= 6 for m in times)
            and not re.search("凌晨|上午|早上|下午|中午|午觉|午睡|傍晚|今晚|晚上|明早", clock_text)
            and not (facts.get("when") == "tomorrow" and facts.get("start") and facts.get("end"))
        )
    except ValueError as exc:
        return dict(
            action="clarify", updates={}, local_only=True, reason=f"{exc}。请给出同一天内的时段。"
        )
    u.update(changes)
    if re.search(r"连续|整整|不能拆|一段完整|连着", s) and not re.search(
        "不要求连续|不必连续|不用连续", s
    ):
        u["exclusive"] = True
    if single:
        u["no_backup"] = True
    elif _ADD_BACKUP.search(s) and facts.get("activity"):
        u.update(no_backup=False, exclusive=False)
    evidence = []
    matches, rejected, scope = _goals(s, evidence)
    if (
        matches
        and not u
        and not rejected
        and re.search(r"(?:多久|多长时间|几分钟|多少分钟|要多长|耗时多少)", s)
        and not re.search(r"安排|规划|改为|改成|换成", s)
    ):
        return dict(action="duration", updates={}, goal=matches[0][1], local_only=True)
    scoped = {}
    for mention in evidence:
        site, key = mention["site"], mention["target"]
        if mention["polarity"] == "deny" and site:
            scoped.setdefault(key, []).append(site)
    if scoped:
        u["avoid_at"] = scoped
    location_scope = s
    fallback = FALLBACK.search(scope)
    if matches or _BACKUP_EDIT.search(scope):
        primary = [m for m in matches if not fallback or m[0] < fallback.start()]
        alternative = [m for m in matches if fallback and m[0] >= fallback.start()]
        if primary:
            switches = list(re.finditer("改成|改为|换成|现在想|还是去|重新想|改去", s))
            later = [m for m in primary if switches and m[0] >= switches[-1].end()]
            u["activity"] = min(later or primary)[1]
        elif matches and not facts.get("activity") and not alternative:
            u["activity"] = min(matches)[1]
        if (
            facts.get("no_backup")
            and u.get("activity")
            and not alternative
            and not re.search("不限活动|其他活动也行|给我备选", s)
        ):
            u["no_backup"] = True
            if facts.get("exclusive"):
                u["exclusive"] = True
        if fallback and not alternative and _BACKUP_EDIT.search(scope):
            if not facts.get("alternative"):
                return dict(
                    action="clarify",
                    updates={},
                    local_only=True,
                    reason="请先指明哪项活动是备选，再调整它的耗时。",
                )
            alternative = [(fallback.end(), facts["alternative"])]
        if alternative:
            where, u["alternative"] = min(alternative)
            if facts.get("no_backup") and not single:
                u["no_backup"] = False
            # "下雨就只在室内阅读" restricts the backup. A separate
            # clause such as "全程只考虑室内" still applies to both.
            end = re.search(r"[,。;!?]", s[where:])
            tail = s[where + end.start() :] if end else ""
            location_scope = s[: fallback.start()] + tail
            # A return trip or duration after “不行就…” belongs to the backup.
            # The deadline and reserved minutes still apply to both.
            primary_costs = _costs(s[: fallback.start()])
            alt_costs = _costs(s[fallback.end() :])
            for field in ("travel", "prep", "duration"):
                if field in primary_costs:
                    u[field] = primary_costs[field]
                elif field in alt_costs:
                    u.pop(field, None)
            if "图书馆" in s[fallback.end() : where] and u["alternative"] in (
                "read",
                "study",
                "review",
            ):
                alt_costs["library"] = True
            alt_costs.pop("buffer", None)
            if alt_costs:
                u["alternative_costs"] = alt_costs
    try:
        journey_text.resolve(
            s, u, facts, fallback, fields, duration, selecting=bool(_USE_BACKUP.search(s))
        )
    except ValueError as exc:
        return dict(action="clarify", updates={}, local_only=True, reason=str(exc))
    if any(
        not int(key == "duration") <= values[key] <= 720
        for values in (u, u.get("alternative_costs", {}))
        for key in ("duration", "travel", "prep", "buffer")
        if key in values
    ):
        return dict(
            action="clarify",
            updates={},
            local_only=True,
            reason="请核对时间。活动需 1 到 720 分钟，往返、准备和预留各为 0 到 720 分钟。",
        )
    if (
        abstain
        or single
        or re.search(
            r"(?:只|仅)(?:想|要|考虑|接受|能|允许|安排|推荐|限|去|在|选|走|愿意)?(?:选|去|在|到|室内|室外|户外|屋里|图书馆|操场|的|打|一个人|和朋友|走){0,6}"
            r"(?:" + "|".join(pattern for _, pattern in _ACTS) + r")|不要(?:推荐)?其他活动",
            location_scope,
        )
    ) and (u.get("activity") or facts.get("activity") not in ("auto", None)):
        u["exclusive"] = True
        # Picking a single result in a later turn still requires both
        # weather branches and their costs to participate in filtering.
        if single and not matches and facts.get("alternative") and "备选" not in single[0]:
            u["alternative"] = facts["alternative"]
        if specific := re.search(
            r"(?:只|仅)(?:想|能|允许|选|要|接受|安排|考虑|走|去|在|室外|户外|绕){0,5}(小圈|大圈)",
            location_scope,
        ):
            u["only_walk"] = "short_walk" if specific[1] == "小圈" else "long_walk"
    elif re.search(r"其他(?:活动)?也行|可以(?:安排|推荐)别的|不限活动", s):
        u["exclusive"] = False
    # A fresh, affirmative request can reverse a prior rejection. An object
    # mentioned in a question or repeated by a provider is not permission.
    if u.get("activity") and matches:
        goal = u["activity"]
        for mention in evidence:
            if (
                mention["target"]
                in (
                    goal,
                    "long_walk" if goal == "walk" else goal,
                    "short_walk" if goal == "walk" else goal,
                )
                and mention["polarity"] == "want"
                and mention["site"]
            ):
                site = mention["site"]
                if goal in ("walk", "run") and site not in ("校园", "操场"):
                    u["activity_site"] = site
                elif goal in ("walk", "run") and facts.get("activity_site"):
                    u["activity_site"] = "校园"
                if (
                    site in facts.get("avoid_at", {}).get(goal, [])
                    and re.search("还是|改成|改为|改主意|重新|现在想", s[: mention["span"][0]])
                    and not re.search("如果|假如|假设|要是|万一|是否", s)
                ):
                    u["restore_at"] = {goal: [site]}
                break
    if facts.get("avoid") and u.get("activity"):
        goal = u["activity"]
        at = next(pos for pos, key in matches if key == goal)
        clause = re.split("[,。;!?]", s[:at])[-1] + re.split("[,。;!]", s[at:])[0]
        if not re.search(
            "如果|假如|假设|要是|万一|是否|能不能|想不想|吗|[?]|提到|举例|转述|说过|没说|没想|没打算|不是说|他说|意思是|[“「『]",
            clause,
        ) and (
            re.search(r"不是[^,;。!?]*[,;。]?(?:而是|是|要|我想)(?:去|改为)?$", s[:at])
            or re.search(
                r"(还是|改成|改为|改去|换成|改主意|只(?:允许|要|想|能|考虑|接受|去|选|走|安排)?|想|我要|我决定|就去|可以安排)(?:了|去|我|要|想|打|,|和朋友|和同学|一起|跟朋友|室内|室外|在|户外)*$",
                governor(s[:at]),
            )
            and not re.search(
                "如果|假如|假设|要是|万一|是否|能不能|想不想", re.split("[,。;!?]", s[:at])[-1]
            )
        ):
            u["restore"] = [goal]
            if goal == "walk" and re.match("走?[大小]圈", s[at:]):
                u["restore"].append("long_walk" if "大圈" in s[at : at + 3] else "short_walk")
        elif goal in facts["avoid"]:
            u.pop("activity", None)
    if rejected:
        u["avoid"] = list(dict.fromkeys(rejected))
    if re.search(_NO + r"(?:再)?(?:给我)?(?:推荐|安排)?(?:运动|锻炼)|不想动", s):
        u["avoid"] = list(
            dict.fromkeys(
                u.get("avoid", [])
                + ["walk", "swim", "run", "stretch", "badminton", "basketball", "cycle", "gym"]
            )
        )
    if re.search(
        "一起|结伴|和朋友|和同学|跟朋友|跟同学|约人|搭子|找人陪|有人陪|找人聊|找朋友聊|(?:找|约|跟|和|与)(?:别人|同学|室友|队友)(?:一起)?聊",
        s,
    ):
        u["company"] = "together"
    if re.search(
        rf"{_ALONE}|不想见人|(?:不要|别|不想)(?:安排)?(?:要|需要)?(?:见人|碰面|约人)|不想社交|不想和|不想跟|(?:别|不想|不要)找(?:人|别人|同学|室友|队友|朋友)聊",
        s,
    ) or re.search(_NO + r"(?:再|和别人|找个?|约)?(?:搭子|结伴|一起|人陪)", s):
        u["company"] = "solo"
    if re.search(rf"(?:不想|不愿|不要)(?:再)?(?:我)?(?:{_ALONE}|落单)", s):
        u["company"] = "together"
    if (
        u.get("company") == "solo"
        and not u.get("activity")
        and re.search(
            r"(?:一个人|自己)(?:待|呆|静)|独自静|独处|不想见人|别安排(?:要|需要)?(?:见人|碰面)", s
        )
    ):
        u["activity"] = "auto"
    if scoped:
        local_clauses = re.split(r"[,。;!?]", location_scope)
        location_scope = ",".join(
            part
            for part in local_clauses
            if not (
                re.search("不|没|别|拒绝", part)
                and any(place in part for sites in scoped.values() for place in sites)
            )
        )
    location = re.sub(r"(?:返回|赶回|回到|回|到)宿舍", "", location_scope)
    revised = re.split(r"改主意了?|(?<!不想)(?<!不要)(?<!别)(?<!给我)(?:改成|改为|换成)", location)
    if len(revised) > 1 and re.search(_OUTDOORS + "|室内|宿舍|图书馆", revised[-1]):
        location = revised[-1]
    if re.search(_NO + r"(?:再|用|给我|到|去|在|往|安排|排|推荐|考虑){0,4}" + _OUTDOORS, location):
        u["place"] = "inside"
    elif (
        re.search(
            _NO + r"(?:再|去|在|待在|到|安排|推荐|改成|换成|给我|转为|改为){0,5}室内", location
        )
        or re.search("室内(?:的)?(?:就|还是)?(?:算了|不考虑|不去)", location)
        or re.search(
            r"(?:只|仅)(?:考虑|想|愿意|在|待在|去|接受|安排|允许|要)*" + _OUTDOORS, location
        )
    ):
        u["place"] = "outside_only"
    elif re.search(
        r"(?:只|仅|就待|留在|都在|全程)(?:考虑|想|愿意|在|去|待在|留在|接受|安排|允许|要)*(?:室内|宿舍|图书馆)",
        location,
    ):
        u["place"] = "inside"
    elif re.search("室内|宿舍|图书馆", location) and not u.get("alternative"):
        u["place"] = "inside"
        if re.search("图书馆|宿舍", location) and u.get("activity"):
            u["venue_only"] = True
    elif re.search(r"(?:去|在|到|想|要|改成|改为|可以)" + _OUTDOORS, location):
        # A weather observation (e.g. 外面天晴了) does not revoke a refusal.
        u["place"] = "outside_only" if facts.get("place") == "outside_only" else "outside"
    if "图书馆" in location and u.get("activity", facts.get("activity")) in (
        "read",
        "study",
        "review",
    ):
        u["library"] = True
    elif facts.get("library") and re.search("宿舍|原地|教室", location):
        u["library"] = False
    if re.search("不.*?淋雨|避雨|怕下雨", s):
        u["avoid_rain"] = True
    if re.search("正在下雨|外面下雨|下雨了|开始(下|飘)雨", IF_RAIN.sub("", s)):
        u["wet_now"] = True
    if re.search("雨停|天晴了|没下雨|没有下雨|现在无雨|目前无雨|确认无雨|现在是晴天", s):
        u["wet_now"] = False
    present = ",".join(
        part
        for part in re.split(r"[,。!?;]", s)
        if not re.search(
            r"昨天|昨晚|前天|上周|如果|假如|要是|会不会|可能会|(?:室友|他|她|朋友|同学)(?:最近|现在|今天|很|说|感觉|有点|挺)",
            part,
        )
    )
    if re.search(
        "累|疲惫|乏力|没力气|犯困|没精神|精力不够|精疲力竭|筋疲力尽|没劲|提不起劲", present
    ):
        u["feeling"] = "tired"
    if re.search(
        "不累|不太累|精神(很|挺|还|蛮|特别)?好|精神不错|精力(?:很|挺|蛮|特别)?好(?!多了)|精力充沛|不困|有精神|精神饱满",
        present,
    ):
        u["feeling"] = "good"
    if re.search(
        r"(?:没(?:有)?|(?:并)?不)(?:是|感觉|觉得)?(?:自己)?(?:很|太|特别|那么|非常)?(?:有精神|精神(?:很|挺)?好|精力好)",
        present,
    ):
        u["feeling"] = "unknown"
    mood_words = re.sub(
        r"(?:并不|不再|没那么|不太|不|没有)(?:是|觉得|感觉)?(?:很|特别|非常|太)?(?:沮丧|焦虑|烦躁?|低落|难过|委屈|开心|高兴)",
        "",
        present,
    )
    if re.search(
        r"心情不太?好|心情(?:很|有点|特别)?糟|心里(?:有点|很)?堵|沮丧|难过|烦|低落|吵架|吵了一架|吵起来|争执|别扭|委屈|焦虑|压力大",
        mood_words,
    ):
        u["mood"] = "down"
    elif re.search(
        r"(?:并不|不是|不太|不|没有)(?:感觉|觉得)?(?:很|太|特别|非常)?(?:开心|高兴)", present
    ):
        u["mood"] = "neutral"
    elif re.search("开心|心情好|高兴", mood_words):
        u["mood"] = "up"
    if re.search(
        "(?:不是|没(?:有)?觉得|不觉得)(?:自己)?(?:很|太|特别|那么|非常)?累|没那么累|不再累|没有那么累|不怎么累|缓过来了|体力好多了|没那么疲惫|不太累了|(?:坐|歇|睡|休息)[^,。!?;]{0,8}(?:好多了|好些了)|体力恢复",
        present,
    ):
        u["feeling"] = "unknown"
    if re.search(
        r"气消了|消气了|平静了|心情(?:现在|已经)?(?:好多了|好些了)|没那么(?:难过|低落|烦)|心情一般|不(?:再)?低落",
        present,
    ):
        u["mood"] = "neutral"
    if re.fullmatch(r"(?:我|现在|已经|感觉|比刚才|嗯|[,。!])*好多了[。!,]*", present):
        affected = [k for k, v in (("mood", "down"), ("feeling", "tired")) if facts.get(k) == v]
        if len(affected) == 1:
            u[affected[0]] = "neutral" if affected[0] == "mood" else "unknown"
        elif len(affected) > 1:
            return dict(
                action="listen",
                updates={},
                local_only=True,
                response="感觉好些就好。你说的是心情、体力，还是两者都有好转？",
            )
    if "long_walk" in rejected or "short_walk" in rejected:
        u["preference"] = "auto"
        if "activity" not in u:
            u["activity"] = "walk"
    if "long_walk" not in rejected and re.search(
        "大圈|长版|长一点|长些|远些|正常长度|按平时|常规版|(?<!不想)(?<!别)(?<!不要)多(?:走|读|看|学)(?:一会|些|点)|(?<!不想)(?<!别)(?<!不要)(?:走|读|看|学)久(?:些|点|一些)",
        scope,
    ):
        u["preference"] = "long"
    if "short_walk" not in rejected and re.search(
        "小圈|短版|短一点|短一些|短些|短的|少走(?:一会|些|点)?|(?:别|不想|不要)(?:多走|走太久|走久)",
        scope,
    ):
        u["preference"] = "short"
    if re.search("都可以|都行|随便|没有偏好|你来选|帮我选", s):
        u["preference"] = "auto"
    automatic = bool(re.search("恢复自动|回到自动|按预测(?:来|排序|安排)|取消体感|清除体感", s))
    if automatic:
        u.update(feeling="unknown", preference="auto")
    if re.search("泳池|游泳馆|泳馆", s):
        if re.search(_IF_CLOSED, s) or re.search(
            r"(?:泳池|泳馆)[^,。!?]{0,12}(?:开(?:放)?吗|是否|有没有|开不开|不确定|可能|好像|听说|开(?:放)?[?])|如果泳池",
            s,
        ):
            u["pool"] = "unknown"
        elif re.search("没开|关门|不开|暂停开放|没票|闭馆|已关", s):
            u["pool"] = "closed"
        elif re.search("确认开放|泳池开放|已开|开着|正常开放|确定开|确认.*开门", s):
            u["pool"] = "open"
    if re.search("换一个|换个活动|改个建议|别的选择|换一项|换个建议", s):
        u["another"] = True
    for city in CITIES:
        if city in s:
            u["city"] = city
            break
    if "city" not in u and (
        re.search(
            r"(?:我(?:现在)?在|城市是|地点是|位置是|^)[\u4e00-\u9fff]{2,7}市(?=[,。!？?]|$|\d|的|下午|晚上|明天|今天|天气)",
            s,
        )
        or re.search(
            r"^(?:查询|看看|查一下|查)?[\u4e00-\u9fff]{2,5}市(?:未来|明天|今天|的)?天气", s
        )
    ):
        u["unsupported_city"] = True
    if intended_day == "tomorrow" or "明晚" in s:
        u["when"] = "tomorrow"
    elif intended_day == "today":
        u["when"] = "today"
    if re.search("相同时段|时间不变|还是这个时间|一样的时段|同样时间", s):
        u["keep_slot"] = True
    if re.search(
        _NO
        + r"(?:再|要|去|来|读取|使用|用|看|参考|根据|调用|我的)*(?:精力日记|日记|历史|预测|模型)",
        s,
    ):
        u["skip_forecast"] = True
    elif _explicit_permission(
        s, "重新预测|参考预测|使用模型|用(我的)?历史|开启预测|允许预测|可以预测"
    ):
        u["skip_forecast"] = False
    if re.search(_NO + r"(?:再|去|查|看|联网查|查询|参考)*(?:天气|预报)", s):
        u["skip_weather"] = True
    elif _explicit_permission(s, "重新查天气|允许查天气|可以查天气|恢复天气查询"):
        u["skip_weather"] = False
    if _USE_BACKUP.search(s) and not event:
        return dict(action="select_backup", updates=u, local_only=True)
    if u.get("unsupported_city"):
        return dict(action="unknown_city", updates=u)
    if (
        re.search(
            "备选(是|有|方案|呢)|计划详情|刚才(怎么|为什么)|为什么(会|要|这样|这么)?(推荐|安排|选|排)|解释一下(这|刚才|推荐)|上一个(建议|计划)",
            s,
        )
        and not u
    ):
        return dict(action="review", updates={})
    personal_story = (
        re.search(
            r"争执|吵架|吵了|吵过|拌嘴|闹了?矛盾|闹翻|闹掰|冷战|被.{0,5}误会|起了冲突|好委屈|想聊聊|嫌我|说我偷懒|跟[他她]吵",
            s,
        )
        and not (
            matches
            or changes
            or single
            or automatic
            or rejected
            or set(u) - {"mood", "feeling", "company"}
        )
        and not re.search(
            "天气|预测|反馈|推荐|规划|安排|重排|出发|改约|改到|改成|有空|空档|几点|独处|自己待|一个人待|结伴|想一起",
            s,
        )
    )
    if (_LISTEN.search(s) or personal_story) and not event:
        return dict(
            action="listen",
            listen_only=True,
            updates={k: v for k, v in u.items() if k in ("mood", "feeling")},
        )
    if event and not re.search(r"不(?:用|必|要)?(?:记|记录|写入)?反馈|不作反馈|别记反馈", s):
        if completed and not re.search("没完成|没做完|没走完|没有完成|还没", s):
            reason = "done"
        elif re.search("临时|加课|开会|组会|冲突|有事|来不及", s):
            reason = "conflict"
        elif re.search("关门|场地|没开|闭馆", s):
            reason = "venue"
        elif "不喜欢" in s:
            reason = "dislike"
        elif u.get("feeling") == "tired":
            reason = "tired"
        elif re.search("做完了|已完成|完成了", s):
            reason = "done"
        else:
            reason = "other"
        return dict(
            action="feedback",
            updates={},
            reason=reason,
            goal=matches[0][1] if matches else None,
            variant="short_walk" if "小圈" in s else "long_walk" if "大圈" in s else None,
            followup_feeling="tired" if reason == "done" and u.get("feeling") == "tired" else None,
            choice="backup" if "备选" in s else None,
        )
    wants_plan = bool(
        matches
        or changes
        or automatic
        or rejected
        or single
        or "no_backup" in u
        or "alternative_costs" in u
        or (
            facts.get("start")
            and (u.get("pool") or (u.get("skip_weather") and ("start" in u or "end" in u)))
        )
        or re.search(
            "安排|帮我排|给我排|怎么排|可以排了|继续排|回到刚才|规划|计划|活动|推荐|做什么|改约|调整|重排|改为|换一个|放松|怎么办|建议|干什么|干点|做点",
            s,
        )
    )
    if not wants_plan and re.search("天气|温度|几度|多少度|降水|降雨|会下雨|预报|下不下雨", s):
        return dict(action="get_weather", updates=u)
    if not wants_plan and re.search(
        "预测|精力怎么样|精力如何|精力状态|看.*精力|概率|评分|低精力|会不会累", s
    ):
        return dict(action="forecast_energy", updates=u)
    if (
        not wants_plan
        and not (facts.get("activity") and u)
        and not any(k in u for k in ("start", "end", "place", "company"))
    ):
        # A generic message can be answered directly without sending plan context.
        # Keep the tool route for indirect activity requests the local vocabulary missed.
        if not u and not re.search(
            r"想|准备|打算|希望|需要|空闲|时段|剩下|去|能不能|能否|可以|带我|周围|附近|去哪|来点|上次|刚才的|换成|改一下",
            s,
        ):
            return dict(action="listen", updates={}, listen_only=True)
        return dict(action="listen", updates=u)
    for item in evidence:
        at = item["span"][0]
        item.update(
            day=u.get("when", facts.get("when", "today")),
            role="backup" if fallback and at >= fallback.start() else "primary",
            conditional=bool(IF_RAIN.search(s[:at])),
        )
        if item["target"] in u.get("restore", ()):
            item["polarity"] = "restore"
    route = dict(action="plan_activity", updates=u, mentions=evidence)
    if bare_pair and "start" in u and "end" in u:
        route["period_window"] = [u["start"], u["end"]]
        route["local_only"] = True
    u.update(venue)
    if (
        "pending_event" in u
        or facts.get("pending_event")
        or fields
        or venue
        or u.get("check_visit")
        or u.get("walk_history")
    ):
        route["local_only"] = True
    if "end" in u and set(u) <= {"end", "when"} and re.search("组会|班会|例会|会议|开会", s):
        # A shifted deadline alone does not require a meeting name or its details.
        route["message"] = "返回截止时间已变，按原活动重排。"
    elif changes:
        route["message"] = (s.strip("，,。!?") + "，按已核对的日程重新安排。").lstrip("，")
    return route

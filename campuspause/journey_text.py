"""Extract place hours and directed travel from normalized Chinese on the device.

Use only enumerated labels and integer minutes in planning records. No address
or building identifier is needed. Mask recognized costs before parsing the
remaining activity and free time so a minute never receives two roles.
"""

import re

from .itinerary import PAIRS, WALKS, merge_costs
from .schedule_text import _RANGE, _SPAN


def venue(s, read_clocks):
    pattern = rf"(?:游泳馆|泳池|泳馆)(?:今天|明天|的|是|从|开放时间|营业时间|开放|只在|:)*(?P<period>{_RANGE})(?:开放|营业|开门|可用)?"
    m = re.search(pattern, s)
    if not m:
        return s, {}
    a, b = read_clocks(m["period"])
    if a[0] >= b[0]:
        raise ValueError("泳池开放时间需要在同一天内，且结束晚于开始。")
    uncertain = re.match(r"(?:吗|么|[?])", s[m.end() :]) or re.search(
        "如果|假设|听说|好像|不确定|可能", s[: m.start()][-6:]
    )
    if uncertain:
        return s[: m.start()] + "泳池开不开" + s[m.end() :], {"pool": "unknown", "pool_hours": None}
    return s[: m.start()] + "泳池开放" + s[m.end() :], {
        "pool": "open",
        "pool_hours": dict(start=a[0], end=b[0]),
    }


def wording(s):
    """Move the duration next to the activity without treating a budget as a cost."""
    s = _spoken_legs(s)
    books = r"(?:课外书|专业书|小说|杂志|教材|书)"
    s = re.sub(rf"(?:读|看)(?:足|满)?({_SPAN})(?:的)?{books}", r"阅读\1", s)
    s = re.sub(rf"(?:读|看){books}(?={_SPAN})", "阅读", s)
    s = re.sub(rf"读(?:足|满)({_SPAN})", r"阅读\1", s)
    s = re.sub(
        rf"(?:想|排|安排|做|进行|给我安排|来)(?:一段|个)?({_SPAN})(?:的)?(阅读|休息|慢跑|看书|自习)",
        r"想\2\1",
        s,
    )
    s = re.sub(rf"(?<!乘)(?:坐着歇|坐下歇|坐|歇)(?={_SPAN})", "休息", s)
    s = re.sub(
        rf"(阅读|休息|自习|看书|慢跑)(?:还是得?|需要|要|得|连着|整整|连续|做|保持|足|够)+(?={_SPAN})",
        r"\1",
        s,
    )
    s = re.sub(r"(?<!不)走不完(大圈|小圈)(?:就|再)", r"\1来不及就", s)
    # Normalize two named choices followed by an explicit preference.
    pair = rf"(慢跑|跑步|散步|阅读|自习|休息)({_SPAN})[和与](散步走|慢跑|跑步|阅读|自习|休息)({_SPAN})(的?[大小]圈)?都(?:行|可以)[,。]?(?:我)?(?:更想|优先|首选)(慢跑|跑步|散步|阅读|自习|休息)"

    def ordered(m):
        a = m[1] + m[2]
        b = m[3] + m[4] + (m[5] or "")
        return (b + ",备选" + a) if b.startswith(m[6]) else (a + ",备选" + b)

    return re.sub(pair, ordered, s)


_LOC = r"(?:操场|体育场|运动场|教学楼|宿舍|寝室|图书馆|阅览室|泳池|校门口?|教室|下一间教室|下一个教室|下一节课|下一栋楼|食堂|宿舍楼|体育馆|活动室|健身房|目的地|场馆|球场)"
_LINK = r"(?:时间|路上|大概|大约|需要|需|约|得|要|是|用时|用|走|还|也|花|各|:|改成|改为|改到|变成|变为|只要|需要走){0,5}"
_TRAVEL_MODE = r"(?:步行|走路|走|骑自行车|骑车|骑单车|骑行|坐车|乘车)"
_DEST = r"(?:泳池|泳馆|游泳馆|操场|体育场|球场|阅览室|图书馆|体育馆|教学楼|健身房|教室)"


def _spoken_legs(s):
    """Give travel time its own role before looking for activity durations."""
    s = re.sub(
        rf"(单程|往返|来回|路上|路程|通勤|去程|回程|返程|过去|回来|回去)(?:还|要|需|需要|得|总共|一共|大约|约|共)*{_TRAVEL_MODE}(?={_LINK}{_SPAN})",
        r"\1",
        s,
    )
    s = re.sub(
        rf"(?:从?{_LOC})?(?:要|得|需要)?{_TRAVEL_MODE}({_SPAN})(?:才|就|还)?(?:能|可以)?(?:走|骑)?(?:到达?|去){_DEST}",
        r"去程\1",
        s,
    )
    s = re.sub(rf"{_TRAVEL_MODE}(?=回来|回去|返程|回程)", "", s)
    s = re.sub(rf"(?:从?{_LOC})?{_TRAVEL_MODE}(?:去|到){_DEST}{_LINK}({_SPAN})", r"去程\1", s)
    # Do not confuse “去泳池游 20 分钟” with an outbound cost.
    s = re.sub(
        rf"(?<!泳池)(?<!操场)(?<!图书馆)(?<!阅览室)(?:从?(?:宿舍|教学楼|教室|寝室))?(?:去|到){_DEST}(?:还|要|需|需要|得|大约|约|共)*{_TRAVEL_MODE}{_LINK}({_SPAN})",
        r"去程\1",
        s,
    )
    # “骑车去泳池游泳” names the means of getting there, not a cycling
    # workout. Keep the destination and any separately stated travel costs.
    if re.search(r"游泳(?!馆)|游\d+分|阅读|看书|读书|自习(?!室)|打球|跑步|健身(?!房)|吃饭", s):
        s = re.sub(rf"(?<!不)(?<!别)(?<!不要)(?<!不想){_TRAVEL_MODE}(?=(?:去|到){_DEST})", "", s)
    return s


# Each pattern has exactly one named 'span'. Prefer paired and specific forms.
_FIELDS = (
    (
        "both",
        r"(?:过去(?:和|与|、)?回来|去程(?:和|与|、)?(?:回程|返程)|来回|去回|往返)(?:分别)?各"
        + _LINK,
    ),
    (
        "inbound",
        rf"(?:返程|回程|回去|回来|(?:从)?{_LOC}(?:走到|走回|回到?|返回|到|去|赶到)(?:下一间教室|下一个教室|下一节课|教室|教学楼|宿舍|寝室|校门口?|宿舍楼)|(?:从)?(?:操场|泳池|阅览室|体育场|图书馆)(?:走到|去|走回|回到?|到){_LOC})"
        + _LINK,
    ),
    (
        "outbound",
        rf"(?:去程|(?:走|跑|骑车)?过去|去时|去的路上|走到{_LOC}|(?:教室|宿舍|教学楼|寝室)(?:走到|去|到){_LOC})"
        + _LINK,
    ),
    (
        "before",
        r"(?:下水前(?:的)?(?:准备|更衣|换衣服?)?|换衣服?下水|泳前准备|跑前(?:的)?(?:准备|热身)|开始前(?:准备|热身))"
        + _LINK,
    ),
    (
        "after",
        r"(?:游完(?:后)?|上岸后?|出水后?|跑完(?:后)?|跑后|运动后|结束后)(?:的|换衣服?|冲澡|洗澡|换装|更衣|拉伸|放松|要留|需要留|预留|留出|留|收尾){0,5}"
        + _LINK,
    ),
    ("after", r"出来(?:再|还)?(?:要|花|用|要花)"),
)
_LEGS = [(name, re.compile(prefix + rf"(?P<span>{_SPAN})")) for name, prefix in _FIELDS]


def has_legs(text):
    """Same recognition for local-only messages, including conversational asides."""
    s = re.sub(r"\s+", "", text)
    # Only presence matters here. Actual minute values are parsed in intent.
    s = re.sub(r"[零一二两三四五六七八九十百]+(?=个?小时|分|刻钟)", "1", s)
    return _spoken_legs(s) != s or any(pattern.search(s) for _, pattern in _LEGS)


def mask(s, duration):
    fields = []
    for key, pattern in _LEGS:
        for m in list(pattern.finditer(s)):
            n = duration(m["span"])
            fields.append((m.start(), key, n))
            end = m.end()
            if key == "after":
                suffix = re.match(r"(?:用来|进行)?(?:拉伸|换好|收尾|放松|换衣服?)", s[end:])
                if suffix:
                    end += suffix.end()
            s = s[: m.start()] + " " * (end - m.start()) + s[end:]
    return s, fields


def directional(fields, part, duration, prior):
    patch = {}
    legs = {}
    for _, key, value in fields:
        if key == "both":
            legs.update(outbound=value, inbound=value)
        else:
            legs[key] = value
    # When a split was given, “收尾改为…” changes just that leg. A
    # combined field such as “准备和收尾共…” replaces both with a new total.
    pair = {
        role: re.search(
            r"(?<!和)(?<!与)(?<!及)(?<!、)(?<!备)(?<!尾)" + word + _LINK + rf"({_SPAN})", part
        )
        for role, word in (("before", "准备"), ("after", "收尾"))
    }
    if any(k in legs or k in prior.get("legs", {}) for k in pair) or all(pair.values()):
        for role, m in pair.items():
            if m:
                legs[role] = duration(m[1])
        if any(pair.values()) and "before" in legs and "after" in legs:
            # An isolated “收尾6分钟” can have been read as an aggregate.
            patch["prep"] = legs["before"] + legs["after"]
    if legs:
        patch["legs"] = legs
    if not ("outbound" in legs or "inbound" in legs) and re.search(
        r"(?:无需|不必|不用|不需要|不计|没有)(?:再|额外)?(?:赶路|往返|路程|路上时间|通勤)"
        r"|(?:来回|往返|进出操场)(?:不用|不需要)(?:花|费)?时间|出发和结束都在(?:这里|原地|这儿)|已(?:经)?到(?:了)?(?:操场|运动场|体育场)",
        part,
    ):
        patch["travel"] = 0
    if not ("before" in legs or "after" in legs) and re.search(
        r"(?:不用|无需|不必|不需要)(?:再|另外|额外)?(?:换衣服?|更衣|准备|换装|换洗)", part
    ):
        patch["prep"] = 0
    return patch


def walking(part, duration, history):
    """Resolve personal loop lengths separately from the order requested today."""
    sizes = {}
    mentioned = []
    for name, kind in zip(("大圈", "小圈"), WALKS):
        for m in re.finditer(name, part):
            mentioned.append((m.start(), kind))
            before, after = part[: m.start()], part[m.end() :]
            price = re.match(
                rf"(?:[,。]?(?:我|的|要|是|得|打算|走|起来|散步|用|需要|大约|约|分钟数|花|时间|今天|:)){{0,8}}({_SPAN})",
                after,
            )
            if not price:
                price = re.search(rf"(?:走|散步)({_SPAN})的?$", before)
            if price:
                sizes[kind] = duration(price[1])
    sizes = {**history, **sizes}
    if not sizes or not mentioned:
        return {}
    order = list(dict.fromkeys(kind for pos, kind in sorted(mentioned)))
    preferred = re.search(r"(?:想|优先|首选|选择|改成)(?:去|走|绕|个|一个){0,3}(大圈|小圈)", part)
    if preferred:
        key = "long_walk" if preferred[1] == "大圈" else "short_walk"
        order.sort(key=lambda x: x != key)
    return dict(walk_choices=order, walk_minutes=sizes)


def deadline(s):
    if not re.search("几点|何时|什么时候|最迟何时|帮我算|怎么倒推|最晚时间", s):
        return None
    if re.search(r"最晚[^,。;!?]{0,22}?(?:出发|出门|动身)", s):
        return "depart"
    if re.search(r"最晚[^,。;!?]{0,20}?(?:离开|走人|出馆|从[^,。;!?]{1,9}(?:去|回|走))", s):
        return "leave"
    return None


def apply_segments(costs, patch):
    """A total and its legs supplied together must be mutually consistent."""
    legs = patch.get("legs", {})
    for total, pair in PAIRS.items():
        if (
            total not in patch
            and total in costs
            and all(k in legs for k in pair)
            and costs[total] != sum(legs[k] for k in pair)
        ):
            raise ValueError("往返或准备的分段耗时与合计不一致，请核对后再安排。")
    costs.update(patch)


def resolve(s, u, facts, split, fields, duration, selecting=False):
    """Bind two independent sets of costs, or two allowed lengths of one goal."""
    goal = u.get("activity", facts.get("activity"))
    alt = u.get("alternative")
    last_backup = facts.get("alternative_costs", {})
    known = last_backup.get("legs", {})
    partial = any(
        (a in known) != (b in known) for a, b in (("outbound", "inbound"), ("before", "after"))
    )
    if (
        not alt
        and facts.get("alternative")
        and fields
        and ("备选" in s or (partial and "activity" not in u and "主选" not in s))
    ):
        u["alternative"] = facts["alternative"]
        u["alternative_costs"] = directional(fields, s, duration, last_backup)
        return
    if alt and split:
        left, right = s[: split.start()], s[split.end() :]
        main = [f for f in fields if f[0] < split.start()]
        other = [f for f in fields if f[0] >= split.end()]
    else:
        left, right, main, other = s, "", fields, []
    # A trailing venue detail may follow the *other* branch after weather
    # clauses are reordered. Bind only this explicit statement to the track.
    track = re.compile(r"进出操场(?:不用|不需要)(?:花|费)?时间")
    if alt and goal in ("run", "walk") and alt not in ("run", "walk") and track.search(right):
        left, right = left + ",进出操场不用花时间", track.sub("", right)
    elif alt in ("run", "walk") and goal not in ("run", "walk") and track.search(left):
        left, right = track.sub("", left), right + ",进出操场不用花时间"
    promoting = goal and goal == facts.get("alternative") and goal != facts.get("activity")
    apply_segments(
        u, directional(main, left, duration, last_backup if promoting or selecting else facts)
    )
    if promoting:
        u.update(merge_costs(last_backup, u))
    if alt:
        prices = u.setdefault("alternative_costs", {})
        apply_segments(
            prices, directional(other, right, duration, facts.get("alternative_costs", {}))
        )
        if not prices:
            u.pop("alternative_costs")
    if alt and re.search(r"(?:雨天|下雨|有雨)(?:时|也|能|可以|可|用|的|备选|另){1,8}备选", s):
        u["indoor_backup"] = True
    if place := deadline(s):
        u["latest"] = place
    if goal == "swim" and re.search(
        "来不来得及|来得及吗|能不能去|能赶上吗|时间够吗|够不够|能直接定", s
    ):
        u["check_visit"] = True
    if goal in ("run", "walk") and (
        u.get("travel") == 0
        or re.search(r"(?:就在|都在|已经在|我在|已到|已在)(?:操场入口|跑道上|体育场|操场上)", s)
    ):
        u["track_here"] = True
    onsite = u.get("track_here", facts.get("track_here"))
    if (
        onsite
        and not main
        and goal in ("run", "walk")
        and not u.get("legs")
        and not facts.get("legs")
    ):
        u.setdefault("travel", 0)
    if onsite and alt in ("run", "walk") and not other:
        u.setdefault("alternative_costs", {}).setdefault("travel", 0)
    if alt and alt == goal:
        # A shorter version is only permitted by explicit wording, never invented.
        n = u.get("alternative_costs", {}).get("duration")
        if other:
            u.update(directional(fields, s, duration, facts))
        for key in ("travel", "prep"):
            if key in u.get("alternative_costs", {}):
                u.setdefault(key, u["alternative_costs"][key])
        if (
            (goal != "walk" or not re.search("[大小]圈", s))
            and n
            and n < (u.get("duration") or facts.get("duration") or 0)
        ):
            u["shorter"] = n
        u.pop("alternative", None)
        u.pop("alternative_costs", None)
    if "walk" in (goal, alt):
        part = s if goal == alt else left if goal == "walk" else right
        walk = walking(part, duration, facts.get("walk_history", {}))
        if walk:
            target = u if goal == "walk" else u.setdefault("alternative_costs", {})
            target.update(walk)
            u["walk_history"] = walk["walk_minutes"]
            selected = walk["walk_choices"][0]
            if selected in walk["walk_minutes"]:
                target["duration"] = walk["walk_minutes"][selected]
    if re.search("只给我这一个|只要这一个|只给一个|只安排一个|不用给别的选项|不需要别的选项", s):
        u.update(no_backup=True, exclusive=True)

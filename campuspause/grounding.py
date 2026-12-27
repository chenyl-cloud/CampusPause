"""Reconcile a provider proposal with the user's current message, without storing quotes."""

import re
import unicodedata

from .intent import FALLBACK, self_statement

# A quote alone is insufficient: “想去游泳” is not evidence for an indoor-only
# constraint. These broad cues guard the subject of a quote. The provider still
# has to resolve intent, alternatives and the meaning of an unfamiliar phrase.
CUES = {
    "place": {
        "inside": r"屋里|室内|屋内|室内场地|待在楼里|留在楼里|室内的",
        "outside": r"室外|户外|外头|露天|出门|外边",
    },
    "company": {
        "together": r"搭子|作伴|结伴|陪我|陪着|相约|同伴|有人陪|一块儿?|一起|人陪",
        "solo": r"清静|独处|独自|自己|单独|独来独往|一个人",
    },
    "feeling": {
        "tired": r"累|疲|困|倦|乏|抽空|没电|电量.{0,4}(?:低|空|底)|透支|耗尽|蔫|没劲|灌.{0,2}铅|撑不住|打哈欠",
        "good": r"满血|满电|精神|活力|来劲|有劲|有力气|充沛|状态.{0,3}(?:好|棒)|生龙活虎",
    },
    "preference": {
        "short": r"短|省时|省点时间|一小段|轻量|速战速决|少走|小圈|精简",
        "long": r"长|久|常规|完整|多走|大圈|平时|标准版",
    },
    "mood": {
        "down": r"堵|郁|烦|萎靡|闷|丧|乱|低落|伤心|压抑|难受|糟|难过|焦虑|失落|沮丧|担心|委屈",
        "up": r"开心|快乐|雀跃|高兴|愉快|舒畅|愉悦|美滋滋|兴奋",
    },
}
GOALS = {
    "walk": "走|逛|踱|遛|散心|散步|溜达|压马路|转转|兜圈",
    "study": "刷题|习题|课业|试卷|卷子|备考|论文|单词|功课|作业|学习|自习|报告|复习",
    "read": "读|书|翻|小说|漫画|杂志|文献",
    "review": "笔记|复盘|知识点|错题",
    "rest": "休息|躺|歇|睡|小憩|放空|闭目|冥想|发呆|打盹",
    "pause": "歇|小憩|休息|喘口气|缓缓",
    "chat": "聊天|聊聊|聊一聊|说说话|谈心|唠嗑|倾诉",
    "music": "听歌|音乐|歌单|耳机",
    "stretch": "拉伸|伸展|舒展|松松筋骨",
    "meal": "饭|餐|食堂|吃点|填饱肚子",
    "coffee": "咖啡|拿铁|美式",
    "run": "跑|慢跑",
    "cycle": "骑|单车",
    "swim": "游泳|游个泳|游几圈|泳池|水里游",
    "basketball": "投篮|篮球|打球",
    "badminton": "羽毛球|打羽球",
    "gym": "健身|力量训练|举铁|撸铁",
}
MINUTE_ROLES = {
    "travel": r"往返|来回|双程|两趟",
    "prep": r"更衣|换洗|冲淋|准备|收尾",
    "buffer": r"预留|留足|留出|机动|缓冲",
    "duration": r"活动本身|水里待|游泳|慢跑|散步|看书|阅读|读书|练习|自习|专注",
}


def compact(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def supported(key, value, quote, question):
    text, span = compact(question), compact(quote)
    if len(span) < 2 or span not in text or "〔已隐藏〕" in span:
        return False
    from .conversation import _QUOTE, _REPORTED

    text = self_statement(_REPORTED.sub("", _QUOTE.sub("", text)))
    if span not in text:
        return False
    left = text[: text.index(span)]
    # Do not let a provider quote only the object of a negation or a report
    # about someone else. Explicit negatives are handled by the local route.
    clause = re.split(r"[,。!?；;]", left)[-1] + span
    if re.search(
        r"别|不想|不愿|不要|拒绝|不去|不打算|不再|不喜欢|不考虑|不太|不在|不累|没说|并非|不是",
        clause,
    ):
        return False
    if key in ("mood", "feeling") and re.search(
        r"他|她|同学|朋友|室友|昨天|昨晚|如果|假如|要是|会不会|可能会", clause
    ):
        return False
    if key in ("start", "end"):
        clocks = re.findall(r"(?<!\d)(\d{1,2})[:hH](\d{2})(?!\d)", span)
        role = r"下课|出发|开始|能走" if key == "start" else r"前|回来|返回|截止|结束"
        return (
            len(clocks) == 1
            and ("%02d:%s" % (int(clocks[0][0]), clocks[0][1])) == value
            and bool(re.search(role, span))
        )
    if key in MINUTE_ROLES:
        quantities = re.findall(r"(?<![\d.])(\d{1,3})(?:分钟|min)", span)
        return (
            quantities == [str(value)]
            and bool(re.search(MINUTE_ROLES[key], span))
            and not re.search("单程|分别|各", span)
            and not FALLBACK.search(left + span)
        )
    if key == "when":
        return bool(
            re.search("明天|明儿|明日|翌日" if value == "tomorrow" else "今天|今儿|今日", span)
        )
    if key == "city":
        return value.removesuffix("市") in span
    # Opening status and authorizations can only come from the host.
    if key in ("activity", "alternative"):
        tail = text[text.index(span) + len(span) :]
        full = clause + re.split(r"[,。;!?]", tail)[0]
        if re.search(r"别|拒绝|不(?!行就|然)|没|算了|假如|假设|是否|会不会", full):
            return False
        # Do not split an object off a coordinated, trailing refusal.
        if re.match(
            r"(?:[、,和与或及][^。;!?]{1,10}){0,2}(?:都|全部|统统)(?:不要|不选|不去)", tail
        ) and not re.search("想|打算|准备|希望|安排", clause):
            return False
        is_backup = bool(FALLBACK.search(left + span))
        return is_backup == (key == "alternative") and bool(
            re.search(GOALS.get(value, r"(?!)"), span)
        )
    if key in ("place", "company", "preference") and FALLBACK.search(left + span):
        return False
    cue = CUES.get(key, {}).get(value)
    return bool(cue and re.search(cue, span))


def reconcile(question, local, args, meta, *, mentions=(), prior_avoid=()):
    """Local facts and refusals take priority. Log field names, never raw quotes."""
    updates = local.copy()
    protected = (set(prior_avoid) - set(local.get("restore", ()))) | set(local.get("avoid", ()))
    evidence = args.get("evidence", {})
    meta.update(accepted=[], confirmed=[], rejected=[])
    for key, value in args.items():
        if key in ("evidence", "reply", "reason") or value in ("auto", "unknown", "any"):
            continue
        if key == "city":
            value = value.removesuffix("市")
        if key == "avoid":
            if set(value) == set(updates.get(key, ())):
                meta["confirmed"].append(key)
            else:
                meta["rejected"].append(key)
                meta["issues"].append(dict(stage="validation", reason="conflict_avoid"))
            continue
        if key in updates:
            if updates[key] == value:
                meta["confirmed"].append(key)
                continue
            if key == "activity" and value not in protected:
                anchors = [
                    m for m in mentions if m["target"] == updates[key] and m["role"] == "primary"
                ]
                quote = evidence.get(key, "")
                if (
                    anchors
                    and all(m["strength"] == "weak" for m in anchors)
                    and quote
                    and compact(quote) in compact(question)
                    and re.search(
                        "想|打算|准备|改成|希望",
                        re.split(r"[,。;!?]", compact(question).partition(compact(quote))[0])[-1]
                        + quote,
                    )
                    and supported(key, value, quote, question)
                ):
                    updates[key] = value
                    meta["accepted"].append(key)
                    meta.setdefault("corrected", []).append(key)
                    continue
            reason = "conflict_"
        else:
            allowed = supported(key, value, evidence.get(key, ""), question)
            # A venue beside the first choice does not necessarily constrain
            # the backup. Require explicit language for a global constraint.
            if (
                key == "place"
                and value == "inside"
                and (local.get("alternative") or args.get("alternative"))
            ):
                allowed = allowed and bool(
                    re.search(r"只|仅|必须|一律|都要|全程|不出门", evidence.get(key, ""))
                )
            if key in ("activity", "alternative") and value in protected:
                allowed = False
            if allowed:
                updates[key] = value
                meta["accepted"].append(key)
                continue
            reason = "unconfirmed_"
        meta["rejected"].append(key)
        meta["issues"].append(dict(stage="validation", reason=reason + key))
    return updates


# These are ephemeral interpretations, never authorisation to change a plan.
SIGNALS = {
    "unfocused": r"走神|分心|读不进|看不进|没进去|注意力.{0,8}(?:散|断|集中不了)|思绪.{0,6}飞|飘去|集中不了|无法集中|脑子.{0,6}飘",
    "physically_tired": r"腿.{0,6}(?:铅|沉|软|酸)|灌了铅|累|疲惫|没劲|没力气|筋疲力尽|体力不支|没电",
    "upset": r"火|生气|不开心|烦|丧|闷|气死|委屈|焦虑|难过|挫败|失落|伤心|压抑|心情差|崩溃",
    "alone": r"找个角落|谁也别|独处|一个人|自己待|不想见人|独自",
    "company": r"作伴|有人陪|找人陪|结伴|一起|叫上|搭个伴",
}


def verified_cues(question, items):
    """Check quote/label pairs in their full clause, including surrounding negation."""
    if not isinstance(items, list):
        return {}
    found = {}
    for item in items[:5]:
        if not isinstance(item, dict) or set(item) != {"tag", "quote"}:
            continue
        tag, q = item["tag"], item["quote"]
        if not (
            isinstance(tag, str)
            and tag in SIGNALS
            and isinstance(q, str)
            and q.strip()
            and question.count(q) == 1
            and len(q) <= 160
        ):
            continue
        # A new metaphor need not match the local vocabulary. Reject collisions
        # with an explicit, *different* signal and fragments with no predicate.
        known = {key for key, regex in SIGNALS.items() if re.search(regex, q)}
        if (known and tag not in known) or (
            not known
            and (
                len(q.strip()) < 5
                or re.search(r"^(?:我|现在|今天|刚才|此刻|这会儿|其实|真的|自己)+$", q)
            )
        ):
            continue
        prefix, _, suffix = question.partition(q)
        before = re.split("[，,。；;！？!?]", prefix)[-1]
        whole = before + q + re.split("[，,。；;！？!?]", suffix)[0]
        sentence = re.split("[。；;！？!?]", prefix)[-1] + q
        if re.search(
            r"要是|假如|如果|万一|假设|可能会|明天|[“‘「『]|(?:老师|舍友|室友|朋友|同学|他|她)(?:说|提到|表示)[:,]",
            sentence,
        ):
            continue
        if re.search(
            r"室友|同学|队友|同伴|朋友|他|她|老师|别人|曾经|昨[晚天]|以前|之前|原来|过去|没说|并不|不是|不再|不想|没那么|不累|不走神|不觉得|没有|没觉得|不怎么|不太|不需要|难道|吗|[”’」』]",
            whole,
        ):
            continue
        if re.search("现在反而|不对|改口|其实不|已经好|缓过来|好多了|不想了", suffix):
            continue
        if tag in found:
            found[tag] = None
        else:
            found[tag] = q
    if "alone" in found and "company" in found:
        found.pop("alone")
        found.pop("company")
    return {k: v for k, v in found.items() if v}

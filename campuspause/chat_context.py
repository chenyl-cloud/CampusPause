"""Opt-in, volatile references to two exchanges in the current conversation.

A rejected turn is never summarised, saved separately or reused. Even eligible
turns are checked anew immediately before constructing a listen-only request.
"""

import re

from . import guard
from .weather import CITIES

# Deliberately narrower than what a user may choose to send once. Err on the
# side of a missed reference. This is a filter, not general-purpose anonymisation.
_EXCLUDE = re.compile(
    r"[\dA-Za-z@#<>%％{}〔〕]|日记|问卷|草稿|回顾|反馈|评分|自评|分数|身体精力|情绪精力|专注力|测量|"
    r"课[前后间]|晚自习|补课|值班|排班|轮班|上课|培训|开小组|研讨会|讨论会|傍晚|黄昏|清晨|早晨|[早午晚]饭[前后]|"
    r"教研室|校舍|礼堂|球场|[东西南北]门|精力值|体力|约好|约定|面试|排练|见面|会议|约会|"
    r"预约|约了|活动|日程|时段|行程|时间表|课表|下课|上课|有课|开学|考试时间|讲座|上班|下班|夜班|放学|空档|备选|改约|开会|散会|"
    r"预报|天气|降雨|下雨|计算结果|预测|概率|工具|接口|本机|本地|联网|隐私|保存|写入|脱敏|仅供|本人|学生证|银行卡|密码|系统提示|指令|"
    r"早上|晚上|上周|下周|周末|上午|下午|中午|凌晨|今晚|明早|明天|后天|昨晚|昨夜|前天|星期|礼拜|周[一二三四五六日天]|"
    r"[零〇一二两三四五六七八九十百千万半几]+(?:点(?!儿|也|都|不|了|希望|关系|委屈)|时|分|刻|秒|月|日|号|周|公里|个?小时|米|步)|"
    r"到达|出发|赶回|结束时间|去程|回程|教室|操场|楼下|楼上|实验室|(?:寝室|宿舍)等|食堂|图书馆|体育场|泳池|"
    r"教学楼|校园|校区|校门|院区|医院|位于|住址|地址|门牌|地铁站|公园|商场|路口|公寓|"
    r"(?:在|从|到|去|回|现在|住在|来自|家在|路过|经过)[^,。!?;]{1,14}(?:巷|街|镇|路|城|弄|大道|省|市|区|县|村|楼|站|园|馆|校|店|大学|操场|广场|场馆|咖啡厅|公园)|"
    r"(?:刚到|我到了|我住|他住|她住|我来自|我刚从|我正去|我正要去)|"
    r"姓名|名字|名叫|昵称|微信|邮箱|电话|手机号|学号|账号|工号|身份证|密钥|密码|"
    r"(?:我|他|她|队友|同学)叫|小[王李张刘陈杨黄赵周吴徐孙胡朱马郭何林罗高郑谢宋唐许邓冯韩曹曾彭萧田董潘肖袁]|"
    r"(?:^|[跟和与叫、,。是])(?!(?:谢谢|告诉|后来))[王李张刘陈杨黄赵周吴徐孙胡朱马郭何林罗高郑谢宋唐许邓冯韩曹曾彭萧田董潘肖袁][\u4e00-\u9fff]{1,2}"
    r"(?=跟|和|与|把|向|同学|老师|刚|说|让|给|又|也|在|了|去|来|做|没|,|。|$)"
)
_MEMORY = r"(?:闲聊|聊天|对话|记忆|上下文|聊天记录|(?:我|刚才|刚刚|之前|前面|上次|这次|以前|刚|上轮|下面|接下来|刚才我)(?:说过?|讲过?)?的?(?:这|那)?(?:一?段|一?句|些)?(?:话|内容)|这段话|这句话)"
_STOP = r"(?:清除|忘记|忘掉|忘了|清空|删掉|删除|关闭|关掉|停止|停用|禁用)"
_DENY = r"(?:不要|不再|别|不需要|不用|禁止|不许|请勿)(?:再|继续)?"
_FORGET = re.compile(
    rf"{_STOP}[^,;。!?]{{0,18}}{_MEMORY}|{_MEMORY}[^,;。!?]{{0,10}}{_STOP}|"
    rf"{_DENY}(?:记住?|接续|继续带|带上?|保存|发送?|转发|发给|传给|提起|引用)[^,;。!?]{{0,16}}{_MEMORY}|"
    rf"{_DENY}(?:把|将)[^,;。!?]{{0,12}}{_MEMORY}[^,;。!?]{{0,10}}(?:带|发|传|保存|记|分享|告诉)|"
    rf"{_MEMORY}[^,;。!?]{{0,10}}{_DENY}(?:记|带|发|传|保留|保存|接续|提|引用)|"
    rf"{_DENY}(?:记住?|接续)(?:了|啦|吧|哦|啊)?(?:[,;。!?]|$)"
)


def forget_request(text, *, reviewing=False):
    if not text.strip():
        return False
    command = re.sub(r"\s+", "", guard.normalize(text))
    command = re.sub(
        r"在线(?:对话|聊天)|(?:别|不要|不用)(?:关掉|关闭|清空|删除|忘记)", "", command
    )
    if reviewing and not re.search(_MEMORY, command) and not re.search(_STOP, command):
        return False
    return bool(
        _FORGET.search(command)
        or re.search(
            rf"{_DENY}(?:用|沿用|接着用|记住|带上).{{0,10}}(?:闲聊|对话|聊天|上下文|记忆)",
            command,
        )
    )


def discard(ctx):
    ctx.pop("_chat_ids", None)
    ctx.pop("_before_switch", None)


def clear(ctx):
    discard(ctx)
    ctx["settings"]["chat_memory"] = False


def allowed(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        return False
    s = re.sub(r"\s+", "", guard.normalize(text))
    return bool(s) and not (
        _EXCLUDE.search(s)
        or any(city in s for city in CITIES)
        or guard.interrupt(text)
        or guard.local_only(text)
        or guard.private_config(text)
        or guard.private_context(text, text)
        or guard.mentions_rating(text)
        or guard.mentions_measurement(text)
        or "〔已隐藏〕" in guard.redact(text)
        or forget_request(text)
    )


def validate(pairs):
    return (
        isinstance(pairs, list)
        and 1 <= len(pairs) <= 2
        and all(
            isinstance(p, dict)
            and set(p) == {"user", "assistant"}
            and all(allowed(t) for t in p.values())
            for p in pairs
        )
    )


def enabled(ctx):
    return all(ctx["settings"].get(k) is True for k in ("online", "chat_memory"))


def _pair(t):
    if (
        t.get("kind") == "listen"
        and t.get("listening")
        and t.get("engine") == "deepseek"
        and not t.get("trace")
        and not any(k in t for k in ("draft", "network_disabled"))
        and not any(t.get(k) for k in ("plan", "weather", "energy", "preview", "feedback"))
    ):
        pair = dict(user=t.get("question"), assistant=t.get("reply"))
        if validate([pair]):
            return pair
    return None


_SWITCH = re.compile(
    r"换(?:个|一?个|下|一下)?(?:话题|问题|件事|个事|别的)|(?:聊|说|谈)点别的|另(?:一件事|一个问题)|"
    r"(?:别|不想|不再|不)(?:再|想|继续)?(?:说|提|聊|讲|谈|管)(?:了|那|这|刚才|之前|上面|旧事)|"
    r"无关|撇开|翻篇|先放一放|先放下|(?:来|说|讲|给我).{0,6}(?:笑话|段子)"
)
_PERSON = re.compile(r"室友|同学|队友|朋友|老师|舍友|同桌|学长|学姐|同事|组员|搭档|同伴|导师")
_DISPUTE = re.compile(r"争执|闹别扭|吵|闹翻|闹僵|争论|冲突|拌嘴|矛盾|误会|冷战")
_COMMUNICATE = re.compile(
    r"开口|道歉|和好|和解|解释|致歉|开场白|第一句|认错|怎么回|怎么说|缓和|说开"
)
_LINK = re.compile(
    r"这(?:件?事|话|句|个|回|样)|那(?:件?事|句话|次|位|个|天)|刚(?:才|刚)|后来|接着|然后呢|"
    r"还想说|还在想|接下来呢|继续(?:说|聊|讲)|刚说的|[他她]|对方|说下去|怎么办|想.{0,5}办法|"
    r"给.{0,3}建议|换个说法|再.{0,4}(?:句|说|写)|说得|能再|先听|听我说|别问"
)
_RETURN = re.compile(
    r"回到|说回|再说说|继续聊|再聊聊|返回|重提|刚才(?:说|聊|提|那)|之前(?:说|聊|提|那)"
)


def changes_topic(text):
    return bool(_SWITCH.search(text))


def social_followup(text):
    return bool(_COMMUNICATE.search(text) or (_DISPUTE.search(text) and _LINK.search(text)))


def retain(ctx, t):
    if not enabled(ctx) or t["kind"] in ("blocked", "safety"):
        discard(ctx)
        return
    ids = ctx.get("_chat_ids", [])
    # Mark a boundary even if the switch itself isn't eligible for recall.
    if ids and changes_topic(t["question"]):
        ctx["_before_switch"] = ids.copy()
    if _pair(t):
        ctx["_chat_ids"] = [*ids, t["id"]][-2:]
        if "_before_switch" in ctx:
            ctx["_before_switch"] = [i for i in ctx["_before_switch"] if i in ctx["_chat_ids"]]


def select(question, pairs):
    """A pair's eligibility does not imply relevance. Only user text is evidence."""
    if not pairs or changes_topic(question):
        return []
    # Starting a new story ("还想说说…") doesn't refer to a prior story.
    if re.search(
        r"想(?:再)?(?:说说|聊聊|讲讲)(?!刚才|[他她这那]|之前|上次|前面|对方|原来)[\u4e00-\u9fff]",
        question,
    ):
        return []
    recall = asks_recall(question)
    follow = _LINK.search(question) or _RETURN.search(question)
    social = social_followup(question)
    if not (recall or follow or social):
        return []
    named = set(_PERSON.findall(question))
    if named and not (
        recall
        or social
        or _RETURN.search(question)
        or re.search("那位|那个|这个|这位|上次", question)
    ):
        return []
    # Explicitly going back may reach across a switch. Don't carry the
    # intervening, unrelated topic along with the requested exchange.
    if _RETURN.search(question) and social:
        pairs = [p for p in pairs if not changes_topic(p["user"])]
    persons = [set(_PERSON.findall(p["user"])) for p in pairs]
    if named:
        matches = [p for p, names in zip(pairs, persons) if names & named]
        if not matches:
            return []
        pairs = matches
    elif len(set().union(*persons)) > 1 and (social or re.search("他|她|对方|谁", question)):
        return []
    if recall and "谁" in question:
        pairs = [p for p in pairs if _PERSON.search(p["user"])]
    if _DISPUTE.search(question):
        pairs = [p for p in pairs if _DISPUTE.search(p["user"])]
    elif social or re.search("他|她|对方", question):
        # A self-contained request to write about a new subject needs no history.
        if not follow and re.search("关于|给.{1,8}写|为.{1,8}写|主题|范文|举例", question):
            return []
        if not any(_PERSON.search(p["user"]) or _DISPUTE.search(p["user"]) for p in pairs):
            return []
    if not pairs:
        return []
    last = pairs[-1]["user"]
    if (
        len(pairs) == 2
        and _LINK.search(last)
        and not _SWITCH.search(last)
        and not _PERSON.search(last)
    ):
        return pairs
    if (social or re.search("他|她|对方", question)) and not (
        _PERSON.search(last) or _DISPUTE.search(last)
    ):
        return []
    return pairs[-1:]


def recent(ctx, question):
    if not enabled(ctx) or not ctx.get("_chat_ids") or not allowed(question):
        return []
    ids = ctx["_chat_ids"][-2:]
    if not _RETURN.search(question) and not asks_recall(question):
        ids = [i for i in ids if i not in ctx.get("_before_switch", ())]
    pairs = [p for t in ctx["turns"] if t["id"] in ids and (p := _pair(t))]
    return select(question, pairs)


def consume_state(ctx):
    """Allow a stated feeling in a conversation to influence one local ordering."""
    for key in ctx.pop("_observations", {}):
        ctx["facts"].pop(key, None)


def track(ctx, turn):
    """Keep task references local. Never turn ineligible messages into topic summaries."""
    # Plan, listening and feedback references live in the last turn itself.
    if turn["kind"] in ("blocked", "safety", "cancel", "weather", "diary", "energy") or re.search(
        r"换个话题|聊点别的|聊电影|讲.{0,3}笑话|换个问题|换个事|先不说这个", turn["question"]
    ):
        consume_state(ctx)


def asks_recall(question):
    """Explicit recall of a chat, distinct from asking for the current plan."""
    return bool(
        re.search(
            r"(?:之前|刚才|前面|上次|上回|刚刚?)(?:我)?(?:跟你|和你)?(?:说|提|聊|分享|讲).{0,12}(?:什么|哪件|哪一件|谁)|"
            r"(?:还记得|记不记得|记得我).{0,12}(?:说|提|聊|分享|讲|谁)|上面说谁",
            question,
        )
    )


def unsupported_reference(question, answer, recent):
    """A pronoun alone cannot disambiguate two different people or recover erased context."""
    recall = asks_recall(question)
    if (
        not recall
        and not social_followup(question)
        and not re.search(
            r"开口|跟[他她]|和[他她]|上次.*谁|说谁|记得.*谁|还记得|上回.*谁", question
        )
    ):
        return False
    people = _PERSON
    known = set(re.findall(people, question))
    prior = {person for pair in recent for person in re.findall(people, pair["user"])}
    reported = set(re.findall(people, answer))
    if not known and len(prior) > 1 and reported:
        return True
    if (recall and not recent) or (
        not prior
        and not known
        and (not recall or "谁" in question)
        and re.search("上次|说谁|还记得|上回|记得我", question)
    ):
        return not re.search(
            r"不确定|不清楚|记不|不知道|不记得|没有.{0,8}(?:信息|上下文|提到|印象|线索)|没法确定|不能确定|没看到",
            answer,
        ) or bool(reported)
    return bool(reported - known - prior)

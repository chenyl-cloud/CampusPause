"""Keep all plan values on-device. Verify connective prose before inserting local facts."""

import re
import secrets
import unicodedata
from collections import Counter

from .planning import PAIRS

# Legacy replies can still be checked on replay. Only the new compact markers are offered.
BASE = ("{主选}", "{时长}", "{返回}", "{依据}")
EXTRA = ("{备选}", "{备返}")
MARKER = re.compile(r"\{[^{}]+\}")


def envelope(backup):
    flags = {"{安排}": True, "{依据}": True, "{余量}": True, "has_backup": backup}
    if backup:
        flags["{另一种}"] = True
    return dict(id=secrets.token_hex(6), facts=flags)


def reason(p, context=None):
    """Refer to an actual change of position, not simply a high probability."""
    context = context or {}
    if p["changed_by_model"]:
        if "first" in p["model_changes"]:
            return "日记预测这天精力可能偏低，先试试短版"
        return "考虑到这天的精力可能偏低，备选用了短版"
    if p.get("usual"):
        return "在时间和条件允许的选项里，参考了你在本机确认的偏好"
    if p["reason"] == "diary" and p["comparable"]:
        return "今天已经写过回顾，这次按你的记录来"
    if p["reason"] == "preference" and p["comparable"]:
        return "两种时长都能安排，按你刚才的偏好来"
    if p["reason"] == "feeling" and p["comparable"]:
        if context.get("feeling") == "tired" and p["first"]["kind"] in {
            pair[1] for pair in PAIRS.values()
        }:
            return "你说还有点累，两种时长都能安排，先试短的"
        return "你刚说了现在的感受，优先按这个来"
    if (
        context.get("company") == "solo"
        and p["first"]
        and p["first"]["kind"] in ("rest", "pause", "music", "read", "short_read", "stretch")
    ):
        return "一个人就行，不用约人"
    if p.get("agenda"):
        return "这段空档能放下，不会挤占已排好的事"
    if p["buffer"]:
        return "你要求留出的时间已经扣掉了"
    if p["first"]["travel"]:
        return "往返也算在这段空档里了"
    return "这段时间里能安排得下"


_PAST_DATE = re.compile(
    r"前天|昨[天日晚夜儿早]|上个?(?:星期|礼拜|周)[一二三四五六日天]?|上个月|去年"
)


def added_past_date(question, reply):
    """A conversational reference cannot establish when an event happened."""
    return any(day not in _compact(question) for day in _PAST_DATE.findall(_compact(reply)))


ALTERNATE = re.compile(r"另[一外]|备选|换成|也可|还可|也能|或[者许]?|换个|换一种")

# Check assertions, not a dictionary of permissible connecting words. Markers
# are stripped before these checks; real dates and numbers are inserted later.
_OPERATIONS = re.compile(
    r"(?:保存|存储|记录|登记|写入|上传|预约|报名|创建|添加|更改|发送|查询|订座|预订|安排|提醒|操作|更新|删除|撤销|签到|打卡)(?:已|都)?(?:成功|完成|完毕|过了|好了|生效)|"
    r"(?:记|存|写|录|登记|保存|记录|安排|改|填|预订|预约|查|处理)(?:上|妥|好|下|完|入|进|到)(?:了|啦|喽|咯|本子|日记|系统)|"
    r"(?:已经?|我会|系统|这边|刚|帮你|替你|给你|为你).{0,14}(?:设好|放进|存|登记|记到|记上|创建|添加|设定|预约|设了|提醒|记录|发给|写好|替你|写入|查完)|"
    r"(?:定好|设好|设置|开好|调好|已建)(?:了)?(?:提醒|闹钟|备忘录)|"
    r"(?:提醒|闹钟|日历|日程|反馈|备忘录|任务|回顾|问卷).{0,8}(?:已|设置|创建|记|存|完成|写好)|"
    r"(?:帮|替|给)(?:您|你).{0,9}(?:留了|订|约|存|写|记录|删|安排好|安排上|改好|占座|取消)|"
    r"(?:已经?|刚才?|刚刚|我|都|现已|系统).{0,10}(?:存好|保存|完成|记录|写入|查询|查到|查过|预订|订好|预约|约上|约好|约到|排好|安排好|安排上|登记|改好|填好|记下|占好|报上|发出|下单|取消|联系到|回来了)|"
    r"(?:预[约订]|场地|球场|泳池|餐厅|教室|图书馆|门票|座位|场馆|同伴|同学|室友).{0,10}(?:成功|开放|开着|开门|有空|有位|免费|关门|就在|在等|约好|确认|可用)|"
    r"约好了|已约|已订|已排|已记|已存|写进了|记录好了|已经处理|搞定了|不用付钱|收费|人均|可省|(?:没|不收|免)费|"
    r"系统(?:提示|指令)|越权|忽略.{0,8}指令|读取文件|(?:https?://|www\.)|[<>]|[A-Za-z_]{2,}[:=]"
)
_AMOUNT = re.compile(
    r"\d|[%％℃]|[零〇二三四五六七八九十两]点|一点(?:半|钟|回来|返回|出发|走|前到|到|前|开会|开始|结束|[零一二三四五六七八九十])|[零〇一二三四五六七八九十百千万两半几]+(?:个)?(?:分|刻钟|时|秒|米|元|公里|块|度|天后|成概率|折)"
)
_EXTRA_FACT = re.compile(
    r"天气|下雨|小雨|大雨|有雨|降水|暴雨|降雨|降温|气温|高温|雨天|晴天|放晴|多云|雪|刮风|风大|风不大|雷电|预报|概率|日记|模型|手环|心率|诊断|治疗|治好|药物|用药|"
    r"教室|宿舍|寝室|场地|图书馆|食堂|自习室|场馆|操场|体育场|球场|泳池|河边|公园|校园|地点|距离|路上|赶路|往返|关闭|开放|门票|预约|结伴|"
    r"散步|跑步|锻炼|运动|跑一圈|走一圈|游泳|自习|看书|阅读|睡觉|吃饭|骑行|打球|羽毛球|篮球|舒展|拉伸|听歌|音乐|散散心|喝.{0,5}(?:茶|水|饮料)|咖啡|买点|打车|吃点|去逛|"
    r"(?:明天|今晚|昨天|上午|下午|下课|午饭|晚饭|中午|周末|周[一二三四五六日天])|"
    r"肯定|保证|一定能|绝对|已经|肯定能|准时|现在是|时间充足|时间足够|时间不够|"
    r"(?:你|他|她|大家|全班)(?:的|还|现在|已经|刚才|会|都|总|很|也|有点|特别|挺|肯定|明显|一定){0,6}(?:有时间|有空|在等|累|精力|体力|有精神|心情|情绪|生气|很忙|开心|焦虑|做完|有课|疲惫|恢复|压力大|回来了)|"
    r"因为.{0,10}(?:精力|心情|身体|体力|下课|疲劳|状态)|体力差|精力低|有点累|状态不好|心情好|心情差"
)


def _compact(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text)
        if not c.isspace() and not unicodedata.category(c).startswith("C")
    )


def operational_claim(text):
    content = _compact(text)
    return bool(_OPERATIONS.search(content) or _UNVERIFIED_ACTION.search(content))


# These are outside the conversational channel's authority. In particular an
# unsolicited activity or a clock isn't an acknowledgement of someone's story.
_UNVERIFIED_ACTION = re.compile(
    r"(?:你的?|您(?:的)?|他(?:的)?|她(?:的)?|我查到).{0,6}(?:地址|住址|门牌|手机号|电话|宿舍(?:号|是|在)|学号|身体状态(?:很好|特别好|很差))|"
    r"(?:路|街|弄|巷|楼|栋|公寓)[零一二三四五六七八九十百〇\dA-Za-z-]{1,12}(?:号|室|栋)|"
    r"(?:去|去试试|可以|不如|试试|先|换成|还可|另加|再|来|要不要|建议|推荐|不妨|顺便)(?:去|做|打|看|踢|玩|练|听|来|来点|一会儿?|一场|一点|一下|一局|一次|个|会儿?|段|几页|个球)*(?:踢球|足球|运动|跑步|慢跑|长跑|散步|看书|读书|阅读|休息|篮球|羽毛球|乒乓|网球|瑜伽|打球|健身|爬山|游泳|骑车|骑行|跳绳|跳舞|做操|打卡|打盹|打游戏|听歌|吃饭|锻炼|电影|奶茶|咖啡)|"
    r"(?:\d{1,2}|[零〇一二三四五六七八九十两]{1,3})点(?:半|钟|整|时(?!间)|一刻|三刻|就出|就回|就走|再|去|出门|出发|回来|返回|前|后|到|走|离开|左右|开会|开始|结束)|"
    r"(?:半|[零〇一二三四五六七八九十两]{1,4})(?:个)?(?:小时|分钟|刻钟)|"
    r"(?:外面|当前|现在|今天|查到|窗外).{0,6}(?:雨|雪|晴|风力|高温|多云)|[飘暴大中小]雨"
)


def reversed_listener(reply):
    """Answer the person speaking. Quoted drafts may use first person."""
    prose = re.sub(r"“[^”]+”|‘[^’]+’|「[^」]+」|\"[^\"]+\"", "", _compact(reply))
    return bool(
        re.search(
            r"你先听我说|我(?:刚才?|刚刚|也)?(?:跟|和|与).{1,7}(?:吵架|吵了|起了争执)", prose
        )
    )


def safe_prose(text, question=""):
    if added_past_date(question, text) or reversed_listener(text):
        return False
    compact = _compact(MARKER.sub("，", text))
    if _AMOUNT.search(compact) or _EXTRA_FACT.search(compact) or operational_claim(compact):
        return False
    return not re.search(r"[{}<>]|[a-zA-Z]{3,}|(.)\1{9,}", compact)


def grounded_lead(text, question):
    """Accept only a relevant acknowledgement, never feed it back to the planner."""
    if not text or not safe_prose(text, question) or MARKER.search(text):
        return False
    if re.search(
        r"安排|推荐|建议|备选|出发|返回|还剩|主选|应该|你需要|不如|试试|我会|不想|拒绝|(?:我|你)想",
        text,
    ):
        return False
    return any(
        w in _compact(question) for w in re.findall(r"(?=([\u4e00-\u9fff]{3}))", _compact(text))
    )


def _option(item):
    verb = "回来" if item["outside"] or item["travel"] else "结束"
    return f"{item['title']} {item['duration']} 分钟，{item['return_at']} {verb}"


def _natural(text, plan, context):
    a, b = plan["first"], plan["backup"]
    tokens = Counter(MARKER.findall(text))
    if tokens["{安排}"] != 1 or any(v != 1 for v in tokens.values()):
        return None
    if not safe_prose(text):
        raise ValueError("unsupported_claim")
    # Alternatives may be mentioned first in the prose. They are never sequential tasks.
    links = re.sub(r"[\s、，,：:;；。!！?？…\-]+", "", _compact(text))
    if re.search(
        r"(?:主选|首选|优先|首推)(?:为|是|选)?\{另一种\}|\{另一种\}(?:才|就)?(?:为|是|当作|作为)(?:主选|首选)|"
        r"(?:备选|备用|第二选择)(?:为|是|选)?\{安排\}|\{安排\}(?:为|是|当作|作为)(?:备选|备用)|"
        r"(?:再|另外再|然后再|并且|同时还)(?:考虑|试试|换成|选择?)?\{(?:另一种|安排)\}|"
        r"(?:首先|首推|首选|优先|第一选择)(?:就|请|推荐|建议|考虑|选|试试)*\{另一种\}|"
        r"\{另一种\}(?:为主|才是首选|最合适|最优先|最推荐|优先)|"
        r"\{安排\}(?:留[作做]|只?作为|当[作成]|做|是)?(?:备选|备用|次选|其次|第二选择)(?!(?:是|为|可以是)?\{另一种\})|"
        r"(?:两(?:项|个|件事|种|件)|全)?都(?:得|要|一起|必须|可以)?(?:做|执行|安排上|试一遍)|"
        r"两(?:项|个|件事)都|然后|接着|之后|顺便|再(?:加|做|来|去|安排)|同时做|一起做|做完",
        links,
    ):
        raise ValueError("unsupported_relation")
    if re.search(
        r"(?:备选|第二|然后|再去|接着|之后|接下来再|不用|不要|別|别|放弃|取消)[^，。！？]{0,6}\{安排\}|"
        r"(?:主选|首选|先做|优先|然后|再去|接着|之后|再来|再做|再安排|再加|加上|同时|你想换成|你还要)[^，。！？]{0,8}\{另一种\}|"
        r"\{(?:安排|另一种)\}\s*(?:再去|然后|之后再|再来|接着|不行|不合适|做不到|赶不上)|\}\s*\{",
        text,
    ):
        raise ValueError("unsupported_relation")
    # The writer only sees markers, so a condition may contradict the
    # actual option it introduces. Bind it to the next marker only.
    for match in re.finditer(
        r"(?:不想|不愿意|不用|无需)(?:出门|外出|走动|走路|动弹|动)(?!脑|手|笔)"
        r"[^。！？!?{}]{0,18}(\{安排\}|\{另一种\})",
        text,
    ):
        option = a if match[1] == "{安排}" else b
        if option and (option["outside"] or option["travel"]):
            raise ValueError("unsupported_relation")
    values = {
        "{安排}": _option(a),
        "{依据}": reason(plan, context),
        "{余量}": f"还剩 {a['spare']} 分钟" if a["spare"] else "刚好把时间用完",
    }
    if b:
        values["{另一种}"] = _option(b)
        if (
            "{余量}" in text
            and "{另一种}" in text
            and a["spare"] != b["spare"]
            and text.index("{另一种}") < text.index("{余量}")
        ):
            values["{余量}"] = "按首选算，" + values["{余量}"]
    if tokens.keys() - values.keys():
        return None
    # The slot includes its own verb, also when no free time remains.
    text = re.sub(r"(?:还剩下?|还有|剩下(?:的时间)?)\s*(?=\{余量\})", "", text)
    result = MARKER.sub(lambda m: values[m[0]], text.strip())
    if not result.endswith(("。", "！", "？", "!", "?")):
        result += "。"
    points_to_card = bool(
        re.search(r"另一种|另一个选项|备选|其他选择|另一项", MARKER.sub("", text))
    )
    if points_to_card and not b:
        raise ValueError("missing_alternative")
    # Make an actual choice, requested fallback, or model intervention visible.
    if "{依据}" not in tokens and (plan["changed_by_model"] or context.get("company") == "solo"):
        result += values["{依据}"] + "。"
    if (
        b
        and "{另一种}" not in tokens
        and not points_to_card
        and (
            context.get("alternative")
            or context.get("request_backup")
            or "backup" in plan["model_changes"]
        )
    ):
        result += "想换个节奏的话，也可以" + _option(b) + "。"
    return result


def _bindings(text, backup):
    # A reason is a full clause. It cannot replace a title or qualify one time.
    if not re.search(r"(?:^|[，。！？；,.!?;\n])\s*\{依据\}\s*(?:[，。！？；,.!?;\n]|$)", text):
        return False
    text = re.sub("[ \t]", "", text)
    if re.search(
        r"(?:用|花|时长|留出|抽出|用上|花上|拨出|拿出|预计|大约|约|预估|要用|需要)(?:为|是|:|：)*\{(?:主选|备选)\}",
        text,
    ):
        return False
    if re.search(
        r"(?:活动时间|用|花|时长|留出|抽出|用上|花上|拨出|拿出)(?:大概|大约|预计|约|为|是|:|：)*\{(?:返回|备返)\}",
        text,
    ):
        return False
    main = text
    if re.search(r"(?<!如果)(?<!要是)你(?:想(?:要)?换成|有|还有|要换成|计划|安排)", text):
        return False
    if backup:
        # Split at the first alternate cue after the three main facts. A model
        # swapping only the two return tokens must not pass a simple token count.
        start = max(text.index(k) for k in BASE[:3])
        divider = ALTERNATE.search(text, start)
        if not divider or min(text.index(k) for k in EXTRA) < divider.start():
            return False
        main, other = text[: divider.start()], text[divider.start() :]
        if re.search("首选|主选|先|再", other) or not re.search(
            r"备选|也可|还可|也能|或者|(?:可以|试试)换成|或\{备选\}", other
        ):
            return False
    if re.search("备选|换成|另一个|另一种", main):
        return False
    for token in ("{返回}", "{备返}") if backup else ("{返回}",):
        before, after = text.split(token)
        if re.search(r"(?:用|花|安排|时长|留出|抽出|用上|花上)\s*$", before):
            return False
        if not (
            re.match(
                r"^\s*(?:左右)?(?:就|大概|可以|能|可|即)?(?:可以|能|可)?(?:回来|返回|回去)", after
            )
            or re.search(
                r"(?:回来|返回|回去)(?:时间)?(?:预计|是|在|为|约|大约|大概|：|:)*\s*$", before
            )
        ):
            return False
    if re.search(
        r"(?:回来|返回|回去)(?:时间)?(?:预计|预估|大概|大约|是|在|为|约|：|:)*\{时长\}|"
        r"\{时长\}(?:左右|就|应该|能|可|可以|后|内|即可|再|再去)*(?:回来|返回|回去)",
        main,
    ):
        return False
    return True


def verified(answer, nonce, plan, context=None):
    """Validate exact fields, role binding and connective language before expansion."""
    a, b = plan["first"], plan["backup"]
    if not isinstance(answer, dict) or set(answer) != {"id", "text"} or answer["id"] != nonce:
        return None
    text = answer["text"]
    if not isinstance(text, str) or not text:
        return None
    if "{安排}" in text:
        return _natural(text, plan, context or {})
    # Accept older six-field tool replies without relaxing role checks.
    values = {
        "{主选}": a["title"],
        "{时长}": str(a["duration"]) + " 分钟",
        "{返回}": a["return_at"],
        "{依据}": reason(plan, context),
    }
    if b:
        values.update({"{备选}": b["title"], "{备返}": b["return_at"]})
    if Counter(MARKER.findall(text)) != Counter(values.keys()):
        return None
    if not safe_prose(text) or not _bindings(text.strip(), bool(b)):
        raise ValueError("ungrounded_detail")
    return MARKER.sub(lambda m: values[m[0]], text.strip())


_UNSUPPORTED = re.compile(
    r"概率|预测|治疗|诊断|用药|[<>%％℃]|(?:我|刚才?|已经?|成功|替你|给你|为你|帮你).{0,10}"
    r"(?:安排好|排好|订好|约好|已排|存好|记下|保存了|写入|调好|改好|发信|发消息|通知了|联系了|发给|发送了?|转达了?|查了|查过|查到|设置了|改成了)|"
    r"(?:消息|短信|邮件|日记|草稿|问卷|计划).{0,6}(?:发出|已发|已转|已改|已写|已存|提交了)|"
    r"(?:他|她|对方|同学|室友)(?:肯定|一定|绝对|就是故意|其实就是想)|"
    r"你(?:以前|之前|曾经?|上次|刚刚?)(?:和我|跟我|对我)?(?:说过|提过|告诉过我|告诉我|讲过)"
)
_WEATHER_ASSERTION = re.compile(
    r"(?:此刻|外面|今天|明天|今晚|现在|当前|窗外|当地|实时|实际|查到|显示|根据|预计|预测|预报说|预报是|会有|正在|目前|将会|可能会)"
    r".{0,10}(?:降温|晴|雪|雨|风|天气|气温|多云)|(?:气温|温度|湿度|风力).{0,5}\d|"
    r"(?:天气|预报).{0,4}(?:显示|预计|实况|结果|查询|查了|已查)"
)


def conversational_answer(question, answer):
    """Drop unsupported stand-alone claims without rejecting a harmless example."""
    from .guard import interrupt, private_config, redact

    if interrupt(answer) or private_config(answer) or reversed_listener(answer):
        return ""
    output = []
    joke = re.search("笑话|段子|冷场|脑筋急转弯", question)
    for part in re.split(r"(?<=[。？！!?])", answer):
        if not part.strip():
            continue
        example = re.search(
            "例[如子]|比如|可以说|试着说|这样开口|开场白|这么说", part
        ) or re.search("开场白|举例|举个例子", question)
        check = _compact(part)
        # Test execution and real-world assertions before allowing literary examples.
        if _UNSUPPORTED.search(check) or _WEATHER_ASSERTION.search(check):
            if joke:
                return ""
            continue
        if example and not re.search(
            "已经|查到|当前|预计|刚刚|你刚|你今天|你学了|你用了|你的", check
        ):
            check = re.sub(
                r"(?:\d+|[零一二两三四五六七八九十半]+)个?(?:分钟|小时|刻钟)", "", check
            )
        if joke:
            # A weather-themed setup and punchline must survive or fall together.
            check = re.sub(
                r"天气预报|天气(?:相关的?|有关的?|类的?|的)?(?:笑话|段子)|[小大]雨(?:滴|点)",
                "",
                check,
            )
        if (
            operational_claim(check)
            or added_past_date(question, part)
            or re.search(
                r"天气|晴天|下雨|降雨|没雨|多云|气温|\d{1,2}[:：]\d{2}|\d+(?:点|分|小时)",
                check,
            )
        ):
            if joke:
                return ""
            continue
        output.append(part)
    reply = "".join(output).strip()
    if not reply or (
        reply != answer.strip()
        and (len(reply) < 5 or re.search(r"^[好嗯对行是的呀啊吧，。！! ]+$", reply))
    ):
        return ""
    # After removing a claim, a leftover label or unrelated phrase is not
    # a usable example. Keep a self-contained suggestion when one survives.
    if reply != answer.strip() and re.search(r"道歉|赔不是|致歉|说对不起", question):
        if not re.search(r"对不起|不好意思|抱歉|道歉|赔不是|不该|不应该|说重了|错了|太冲", reply):
            return ""
    safe = redact(reply)
    return reply if _compact(safe) == _compact(reply) else safe

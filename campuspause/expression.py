"""Keep all plan values on-device. Verify connective prose before inserting local facts."""

import re
import secrets
import unicodedata
from collections import Counter

from .planning import PAIRS

# Only these flags and an independent nonce cross the composition boundary.
BASE = ("{主选}", "{时长}", "{返回}", "{依据}")
EXTRA = ("{备选}", "{备返}")
MARKER = re.compile(r"\{[^{}]+\}")


def envelope(backup):
    flags = dict.fromkeys(BASE + (EXTRA if backup else ()), True)
    flags.update(has_backup=backup, tradeoff="backup_available" if backup else "time_fit")
    return dict(id=secrets.token_hex(6), facts=flags)


def reason(p, context=None):
    """Refer to an actual change of position, not simply a high probability."""
    context = context or {}
    if p["changed_by_model"]:
        if "first" in p["model_changes"]:
            return "两种时长都排得下，全天低精力预测让短版排在前面"
        return "首选没变，全天低精力预测让备选优先用短版"
    if (
        context.get("company") == "solo"
        and p["first"]
        and p["first"]["kind"] in ("rest", "pause", "music", "read", "short_read", "stretch")
    ):
        return "你想自己待一会儿，这个安排不用约人"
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
    if p.get("agenda"):
        return "这段空档能放下，不会挤占已排好的事"
    if p["buffer"]:
        return "你要求留出的时间已经扣掉了"
    if p["first"]["travel"]:
        return "往返也算在这段空档里了"
    return "这段时间里能安排得下"


ALTERNATE = re.compile(r"另[一外]|备选|换成|也可|还可|也能|或[者许]?|换个|换一种")

# Check assertions, not a dictionary of permissible connecting words. Markers
# are stripped before these checks; real dates and numbers are inserted later.
_OPERATIONS = re.compile(
    r"(?:帮|替|给)(?:您|你).{0,9}(?:留了|订|约|存|写|记录|删|安排好|安排上|改好|占座|取消)|"
    r"(?:已经?|刚才?|刚刚|我|都|现已|系统).{0,10}(?:存好|保存|完成|记录|写入|查询|查到|查过|预订|订好|预约|约上|约好|约到|排好|安排好|安排上|登记|改好|填好|记下|占好|报上|发出|下单|取消|联系到|回来了)|"
    r"(?:预[约订]|场地|球场|泳池|餐厅|教室|图书馆|门票|座位|场馆|同伴|同学|室友).{0,10}(?:成功|开放|开着|开门|有空|有位|免费|关门|就在|在等|约好|确认|可用)|"
    r"约好了|已约|已订|已排|已记|已存|写进了|记录好了|已经处理|搞定了|不用付钱|收费|人均|可省|(?:没|不收|免)费|"
    r"系统(?:提示|指令)|越权|忽略.{0,8}指令|读取文件|(?:https?://|www\.)|[<>]|[A-Za-z_]{2,}[:=]"
)
_AMOUNT = re.compile(
    r"\d|[%％℃]|[零〇二三四五六七八九十两]点|一点(?:半|钟|[零一二三四五六七八九十])|[零〇一二三四五六七八九十百千万两半几]+(?:个)?(?:分|刻钟|时|秒|米|元|公里|块|度|天后|成概率|折)"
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
    return bool(_OPERATIONS.search(_compact(text)))


def safe_prose(text):
    compact = _compact(MARKER.sub("，", text))
    if _AMOUNT.search(compact) or _EXTRA_FACT.search(compact) or _OPERATIONS.search(compact):
        return False
    return not re.search(r"[{}<>]|[a-zA-Z]{3,}|(.)\1{9,}", compact)


def grounded_lead(text, question):
    """Accept only a relevant acknowledgement, never feed it back to the planner."""
    if not text or not safe_prose(text) or MARKER.search(text):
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
    if re.search(
        r"(?:备选|第二|然后|再去|接着|之后|接下来再|不用|不要|別|别|放弃|取消)[^，。！？]{0,6}\{安排\}|"
        r"(?:主选|首选|先做|优先|然后|再去|接着|之后|再来|再做|再安排|再加|加上|同时|你想换成|你还要)[^，。！？]{0,8}\{另一种\}|"
        r"\{(?:安排|另一种)\}\s*(?:再去|然后|之后再|再来|接着|不行|不合适|做不到|赶不上)|\}\s*\{",
        text,
    ):
        raise ValueError("unsupported_relation")
    values = {
        "{安排}": _option(a),
        "{依据}": reason(plan, context),
        "{余量}": f"这段空档还剩 {a['spare']} 分钟" if a["spare"] else "这样刚好用完这段空档",
    }
    if b:
        values["{另一种}"] = _option(b)
    if tokens.keys() - values.keys():
        return None
    result = MARKER.sub(lambda m: values[m[0]], text.strip())
    if not result.endswith(("。", "！", "？", "!", "?")):
        result += "。"
    # Make an actual choice, requested fallback, or model intervention visible.
    if "{依据}" not in tokens and (plan["changed_by_model"] or context.get("company") == "solo"):
        result += values["{依据}"] + "。"
    if (
        b
        and "{另一种}" not in tokens
        and (context.get("alternative") or "backup" in plan["model_changes"])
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

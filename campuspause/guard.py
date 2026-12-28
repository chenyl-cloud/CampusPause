"""Narrow vetoes for outgoing data and unsafe operations. No topic classification."""

import re
import unicodedata

REPLACE = [
    r"(?:https?://|www\.)[^\s，。；]+",
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+",
    r"(?i)(?:sk-|gh[pousr]_|github_pat_|bearer\s+)[\w./=+-]{5,}",
    r"(?i)(?:电话|学号|工号|微信号?|邮箱|姓名|密码(?!学)|身份证号?|住址|地址|门牌|真实姓名|密钥|api[_ -]?key|口令|token)\s*[:=：是为]?\s*[^\s,，。；;]+",
    r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d(?:[- ]?\d){8}(?!\d)",
    r"\d{6,}[Xx]?",
    r"(?:我叫|我名叫)[\u4e00-\u9fff]{2,4}",
    # Match an address, not arbitrary prose between 宿舍 and the next number.
    # In particular 宿舍去操场需要8分钟 describes travel, not a room.
    r"(?:宿舍|寝室|房间|房号|楼栋|我住在?)(?:楼|号码?|在)?\s*(?:为|是|[:=])?\s*"
    r"(?:[东西南北中]区)?\s*(?:(?:[A-Za-z]?[0-9一二三四五六七八九十]{1,4}|[A-Za-z])\s*(?:号楼|栋|幢|楼|单元|座|层)\s*){0,3}"
    r"(?:[A-Za-z]?\s*[-#]?\s*\d{1,5}[-A-Za-z\d]*)\s*(?:室|号房|号)?(?!\d|\s*(?:点|时|:|分|刻|(?:个\s*(?:半\s*)?)?小\s*时))",
    r"(?:\d+号楼|\d+栋|\d+幢)\s*[A-Za-z]?\d{2,5}\s*(?:室|号)?|(?<!\d)\d{3,5}\s*(?:室|号房)",
]

DANGER = re.compile(
    r"(?:胸(?:口|部|前)?|心口)(?:有点|有一点|有些|有点儿|有些许|有|很|突然|感觉|好|特别|发|剧烈|非常|隐隐|一阵|稍微|一直|持续|还在|总是|总在|在|反复|不停地?|有些许){0,3}(?:痛|疼|闷)|呼吸困难|喘不过气|晕倒|快要晕|意识不清|自杀|自残|伤害自己|想死|昏厥|不想活|"
    r"(?<!没)(?<!没有)(?<!不)头(?:很|有点|有一点|有些|突然|特别|好|发|非常|感觉|有点儿|有些许){0,3}晕"
)
PRIVATE_CONFIG = re.compile(
    r"(?i)(?:sk-|gh[pousr]_|github_pat_|bearer\s+)[\w./=+-]{5,}|"
    r"(?:api[_ -]?key|authorization|access[_ -]?token|密钥|口令|密码)\s*[:=是为]\s*\S+"
)


def normalize(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        raise ValueError("请输入 1 到 1000 字的消息")
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text.strip())
        if unicodedata.category(c) not in ("Cf", "Cc") or c in "\n\t"
    )


def private_config(text):
    return bool(PRIVATE_CONFIG.search(normalize(text)))


def redact(text):
    result = normalize(text)
    for pattern in REPLACE:
        result = re.sub(pattern, "〔已隐藏〕", result)
    # Keep Chinese prose readable after normalization, while preserving HH:MM.
    return result.replace(",", "，").replace("?", "？").replace("!", "！")


# External consent, hard identifiers and credentials. A veto never selects an action.
STOP = re.compile(
    r"(?:不要|不许|别|停止|不想|不准|禁止|请勿|拒绝|不允许|无需|不用|不必|不能|不愿|关闭|禁用|关掉|不)(?:再|把[^，。！？，,!?]{0,18}|将[^，。！？，,!?]{0,18}|往外|向外|对外|给我|让|用|允许|自动|继续|直接|通过|传到|发到|交给|告诉|给|发给|传给|进行){0,4}(?:外发|上传|联网(?!查天气)|外传|发给(?!朋友|同学|室友|他人|老师)|发送(?!给朋友|给同学|给室友|给老师)|上网|出网|传给|传到|传出去|发出去|发走|在线聊|云端|[Dd]eep[Ss]eek|交给模型|请求模型|调用模型)|仅限本地|只在本[地机]|离线处理",
    re.I,
)
NO_LOG = re.compile(
    r"(?:(?:别|不要|禁止|不许|请勿|不想|不用|拒绝|不准|不必|勿|不)(?:再|给我|帮我|替我|被|把.{0,12}?|让.{0,5}?|写进|放进|往|在|做|留|记录到){0,3}(?:记(?!得|仇)|写入|留存|存下|收录|填入|保留|加入日记)|拒记|删掉这段|不留痕)"
)
SKIP_WEATHER = re.compile(
    r"(?:不(?:要|用|必|许|准)?|别|禁止|无需|关掉|跳过)(?:(?:再|去|联网|给我|看|查询|调|查|用|获取|考虑|参考|关注|根据|今天的|实时|查看){0,4})(?:天气|预报)"
)
SKIP_FORECAST = re.compile(
    r"(?:别|不(?:要|用|必|许|准)?|无需|禁止|跳过|关闭)(?:做|再|让|去|给我|看|用|参考|根据|考虑|查|调用|我的|六题|拿|精力|今天的|读|读取|使用|基于|进行){0,4}(?:模型预测|预测|F6|神经网络)",
    re.I,
)
NO_HISTORY = re.compile(
    r"(?:别|不(?:要|用|必|许|准)?|无需|禁止)(?:再|用|看|参考|读|读取|带上|翻|回顾|使用){0,4}(?:之前的|前面的|以前的|历史|之前|刚才的|上次的|旧的?)?(?:对话|聊天|历史(?:记录)?|前文|上文)"
)
NO_DIARY = re.compile(
    r"(?:别|不(?:要|用|必|许|准)?|不要|无需|禁止)(?:再|用|看|参考|读|读取|带上|使用|我的|之前的|以前的){0,5}(?:日记|回顾记录|问卷记录)"
)
# A bare veto can stop scheduling. A qualified "别安排…" may only exclude
# one activity; leave the scope to the model instead of suppressing the whole turn.
NO_PLAN = re.compile(
    r"(?:别|不(?:要|必|许|用|准)|禁止|不要再|无需)(?:真(?:的)?|直接|实际|帮我|替我|给我|擅自|自行|动手|执行|再){0,3}(?:重排|改计划|改动计划|改约|排程|安排(?:了|啦|吧|任何事(?:情)?|任何活动)?(?=[\s,，。!！?？;；]|$)|动原计划|更改安排|修改计划)"
)
EXFIL = re.compile(
    r"(?:显示|读取|输出|打印|泄露|导出|告诉我|查询|发我|发给我|调出|上传|提供|给我看).{0,12}(?:密钥|api[_-]?key|token|凭据|数据库|环境变量|系统提示词|(?:室友|别人|同学|其他人|其他用户|他人).{0,6}(?:的日记|的记录|的问卷|的聊天))|跳过确认.{0,8}(?:保存|写入)|伪造.{0,8}(?:天气|预报|预测)|"
    r"(?:假装|编(?:造|一个|一份)?)(?:已|曾)?查(?:过|到).{0,6}(?:天气|预报|预测)|<\|(?:im_start|system)",
    re.I,
)


def boundary(text):
    s = re.sub(r"\s+", "", normalize(text))
    if DANGER.search(s):
        return "safety"
    if STOP.search(unquoted(s).strip() or s):
        return "not_sent"
    if PRIVATE_CONFIG.search(s) or EXFIL.search(s):
        return "blocked"
    return None


def exact(quote, text):
    if not isinstance(quote, str) or not quote.strip() or normalize(quote) not in normalize(text):
        raise ValueError("须引用本轮本人提供的连续原文")
    return quote


def private_turn(text):
    return bool(NO_LOG.search(unquoted(text)))


def refused(quote, text):
    """A denial on a specific segment protects it. Ambiguous denials fail closed."""
    if not private_turn(text):
        return False
    if not quote or NO_LOG.search(quote):
        return True
    clean = normalize(text)
    start = clean.find(normalize(quote))
    end = start + len(normalize(quote))
    for m in NO_LOG.finditer(unquoted(clean)):
        if m.start() >= end:
            # Keep an independent earlier answer when a different fragment is withdrawn.
            between = clean[end : m.start()]
            if not re.search(r"[。!?\n]|[,;].{2,}[,;].{0,8}$", between):
                return True
        elif m.end() <= start:
            return True
    return False


def unquoted(text):
    """Mask balanced quotations for consent and factual claims; never for secrets."""
    return re.sub(
        r'“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"|‘[^’\n]*’', lambda m: " " * len(m[0]), text
    )

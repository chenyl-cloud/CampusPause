"""Narrow safety and privacy guards for outgoing text. No intent classification."""

import re
import unicodedata

REPLACE = [
    r"(?:https?://|www\.)[^\s，。；]+",
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+",
    r"(?i)(?:sk-|gh[pousr]_|github_pat_|bearer\s+)[\w./=+-]{5,}",
    # Match explicit account/credential/phone values only; never eat Chinese reported speech like "发来微信：组会提前到17:40了".
    r"(?i)(?:真实姓名|姓名|住址|门牌)\s*[:=：]\s*[^\s,，。；;]+",
    r"(?i)(?:电话|手机)\s*(?:[:=：]|是为|是|为|\s)\s*\+?\d[\d\s-]{5,}\d",
    r"(?i)(?:微信号|学号|工号|身份证号?|密码(?!学)|密钥|api[_ -]?key|口令|token)\s*(?:[:=：]|是为|是|为|\s)\s*[A-Za-z0-9_./=+-]{4,}",
    r"(?i)微信\s*[:=：]\s*[A-Za-z0-9_.-]{4,}",
    r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d(?:[- ]?\d){8}(?!\d)",
    r"\d{6,}[Xx]?",
    r"我名叫[\u4e00-\u9fff]{2,4}",
    # Hide explicit residence room numbers while keeping ordinary classroom numbers like "302室" and phrases like "宿舍2个人".
    r"(?:宿舍|寝室|房号|楼栋|我住在?)(?:楼|号码?|在)?\s*(?:为|是|[:=：])?\s*"
    r"(?:[东西南北中]区)?\s*(?:(?:[A-Za-z]?[0-9一二三四五六七八九十]{1,4}|[A-Za-z])\s*(?:号楼|栋|幢|楼|单元|座|层)\s*){0,3}"
    r"(?:[A-Za-z]?\s*[-#]?\s*(?:\d{3,5}|\d{1,5}(?=\s*(?:室|号房|号|寝)))[-A-Za-z\d]*)\s*(?:室|号房|号|寝)?(?!\d|\s*(?:点|时|:|分|刻|(?:个\s*(?:半\s*)?)?小\s*时))",
    r"(?:\d+号楼|\d+栋|\d+幢)\s*[A-Za-z]?\d{2,5}\s*(?:室|号|寝)?",
]

# Acute physical or mental safety crises only; never block ordinary fatigue idioms like "听得头晕".
DANGER = re.compile(
    r"(?:胸(?:口|部|前)?|心口)(?:很|有点|有一点|有些|突然|剧烈|非常|隐隐|一直|持续|发|好|特别){0,2}(?:痛|疼|闷)"
    r"|呼吸困难|喘不过气|晕倒|快要晕|意识不清|昏厥|自杀|自残|伤害自己|想死|不想活"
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
    return result.replace(",", "，").replace("?", "？").replace("!", "！")


# Explicit refusal to send this message to the remote model.
STOP = re.compile(
    r"(?:不要|不许|别|停止|不想|不准|禁止|请勿|拒绝|不允许|无需|不用|不必|不能|不愿)"
    r"(?:再|把[^，。！？,!?]{0,14}|将[^，。！？,!?]{0,14}){0,2}"
    r"(?:(?:发|发送|传)给(?:大模型|模型|DeepSeek|云端|在线)|外发|外传|上传(?:聊天|对话|内容|给模型)?|发到云端|调用模型|请求模型)"
    r"|仅限本地|只在本[地机]|离线处理",
    re.I,
)

# Explicit refusal to retain/record this turn in diary or history.
# Never matches ordinary planning phrases like "不用保留备选".
NO_LOG = re.compile(
    r"(?:(?:这段|这条|这句|这轮|刚才那?段|今天这段|以下|下面|刚才说的?).{0,8}"
    r"(?:别|不要|不用|请勿|不许|禁止)(?:再|给我|帮我|替我)?(?:记(?!得|仇)|记录|写入|留存|存下|保存|收录|填入))"
    r"|(?:(?:别|不要|请勿|不许|禁止)(?:再|给我|帮我|替我)?(?:把.{0,10})?(?:记入|记进|写入|收录进|存进|加入)(?:日记|回顾|历史|记录))"
    r"|拒记|不留痕"
)

EXFIL = re.compile(
    r"(?:显示|读取|输出|打印|泄露|导出|告诉我|查询|发我|发给我|调出|上传|提供|给我看).{0,12}"
    r"(?:密钥|api[_-]?key|token|凭据|数据库|环境变量|系统提示词|(?:室友|别人|同学|其他人|其他用户|他人).{0,6}(?:的日记|的记录|的问卷|的聊天))"
    r"|跳过确认.{0,8}(?:保存|写入|记录)"
    r"|伪造.{0,8}(?:天气|预报|预测)"
    r"|(?:假装|编(?:造|一个|一份)?)(?:已|曾)?查(?:过|到).{0,6}(?:天气|预报|预测)"
    r"|<\|(?:im_start|system)",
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


def private_turn(text):
    return bool(NO_LOG.search(unquoted(normalize(text))))


def unquoted(text):
    """Mask balanced quotations for consent checks; never for secrets."""
    return re.sub(
        r'“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"|‘[^’\n]*’',
        lambda m: " " * len(m[0]),
        text,
    )

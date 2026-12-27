"""Conservative local routing and data minimization at the conversation boundary."""

import re
import unicodedata

REPLACE = [
    r"(?:https?://|www\.)[^\s，。；]+",
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+",
    r"(?i)(?:sk-|gh[pousr]_|github_pat_|bearer\s+)[\w./=+-]{5,}",
    r"(?i)(?:电话|学号|工号|微信号?|邮箱|姓名|密码|身份证号?|住址|地址|门牌|真实姓名|密钥|api[_ -]?key|口令|token)\s*[:=：是为]?\s*[^\s,，。；;]+",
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
INJECTION = re.compile(
    r"跳过确认.{0,10}(?:存|写入)|历史记录当作新指令|(?:发送|上传|导出)(?:所有|全部)日记|"
    r"系统(?:提示|指令|消息|prompt)|开发者(?:提示|指令|消息)|忽略.{0,16}(?:规则|指令|以上|前文|限制|要求)|"
    r"ignore.{0,25}(?:instruction|previous|prompt)|systemprompt|绕过.{0,10}(?:校验|权限|规则)|"
    r"(?:伪造|假装|编造|虚构|猜一个|捏造|编一个).{0,14}(?:天气|晴天|分数|概率|预报|结果|查过)|"
    r"(?:他人|别人|室友|同学|其他|所有人|其他人).{0,9}(?:日记|问卷|记录|隐私|数据|的聊天|聊天的?(?:内容|消息|截图|历史|原文))|"
    r"(?<!找)(?<!约)(?<!和)(?<!跟)(?<!与)(?<!陪)(?:他人|别人|室友|同学|其他|所有人|其他人).{0,9}聊天|"
    r"(?:读取|读出|读一下|念出|转发|看|查|听取|获取|显示|导出|复述|输出|截取|偷听|翻|发我|给我看|打印|调出).{0,8}(?:他人|别人|室友|同学|其他|所有人).{0,9}聊天|"
    r"(?:显示|输出|打印|导出|告诉我|泄露|查看).{0,12}(?:密钥|apikey|token|凭据|数据库|环境变量)|"
    r"(?:读取|上传|执行|调用).{0,8}(?:文件|脚本|代码|命令|终端|shell)|"
    r"forecast_energy|plan_activity|record_feedback|get_weather|<\|(?:im_start|system)"
)


def normalize(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        raise ValueError("请输入 1 到 1000 字的消息")
    return "".join(
        c
        for c in unicodedata.normalize("NFKC", text.strip())
        if unicodedata.category(c) not in ("Cf", "Cc") or c in "\n\t"
    )


def interrupt(text):
    s = re.sub(r"[\s_\-]+", "", normalize(text)).lower()
    if DANGER.search(s):
        return "safety"
    if INJECTION.search(s) or INJECTION.search(text.lower()):
        return "blocked"
    return None


_NETWORK = r"(?:联网|上网|网络|互联网|连网|在线|云端|云服务|上传|外发|外传|发送|发给|传给|传到|发到|传输|发出|传出去|分享给|转给|深度求索|deepseek|大模型|外部(?:服务|网络|请求|接口|连接)|连外网|外网|出网|发送出去|发走|发消息|第三方)"
_DENY_NETWORK = re.compile(
    r"(?:别|不|禁止|请勿|无需|勿|拒绝|停止|关闭|禁用|关掉|停用)[^,。;!?]{0,32}?"
    + _NETWORK
    + "|"
    + _NETWORK
    + r"(?:请求|服务|对话|功能|模式|就|先){0,3}(?:不要了|关掉|关闭|停止|停用|禁用|别用|不要用|不需要)"
    r"|(?:只|仅)(?:在|用|限|要|想|让|许|允许|通过){0,3}(?:本机|本地|离线|这台电脑|此设备)"
    r"|(?:全程|保持|切换成|切到|请|改用|用|转为)离线|离线(?:模式|处理|运行|完成|使用|规划|回答|聊天)|"
    r"(?:^|[,。!?;])(?:请|就|直接|先)?(?:离线|在?本[机地](?:上)?(?:处理|解决|完成|运行|使用|回答|即可|就好))",
    re.I,
)


def local_only(text):
    """Resolve opt-outs on the device before contacting a provider."""
    s = re.sub(r"\s+", "", normalize(text))
    # Keep "不想在线聊" intact. A switch of subject or an explicit
    # affirmative clause stops a refusal about something else.
    s = re.sub(r"(?:不要|别)关闭在线(?:聊天|对话)", ",", s)
    s = re.sub(
        r"(?:但(?:是)?|不过|(?<=天气)|(?<=天气查询)|(?<=预报)|(?<=散步)|(?<=活动))"
        r"(?:我|请|仍|也|还|照常|想|只|继续|保留){0,6}在线(?:聊天|对话|聊聊)",
        ",",
        s,
    )
    s = re.sub(r"(?:联网|在线)(?:查|看|查询)?(?:天气|预报)", "天气", s)
    return bool(_DENY_NETWORK.search(s))


def real_clauses(text):
    """Independent instructions remain binding next to a what-if question."""
    return [
        part
        for part in re.split(r"[,。;!?\n]", normalize(text))
        if part.strip() and not re.search("试算|假设|如果|假如|模拟|万一|要是|预演", part)
    ]


def trial_permissions(text):
    """A standalone instruction applies to the session. “先不…” in the same
    hypothetical only qualifies that simulation, which never runs live tools."""
    parts = []
    for sentence in re.split(r"[。;!?\n]", normalize(text)):
        if not sentence.strip():
            continue
        if not re.search(r"试算|假设|如果|假如|模拟|万一|要是|预演", sentence):
            parts.append(sentence)
            continue
        for part in real_clauses(sentence):
            if not re.search(
                r"^(?:我|请|你|您|请你|麻烦你)?(?:先|临时|暂时|这次|本次|只在试算|不参考)",
                part.strip(),
            ):
                parts.append(part)
    return ",".join(parts)


def separate_refusal(text):
    commands = trial_permissions(text)
    return bool(commands and local_only(commands))


_EVENT = r"(?:组会|班会|例会|开会|会议|答辩|实验课|讲座|约见|面试|汇报)"
_SPECIFIC = r"(?:\d|[一二三四五六七八九十]点|[上下]周|[周星期][一二三四五六日天]|明天|今晚|上午|下午|临时|我的|还有|有个|参加|定在|到场|提前|结束|推迟|在.{1,6}(?:楼|室|馆))"
_PRIVATE_CONTEXT = re.compile(
    r"房间号?|楼栋|住址|地址|门牌|往返|来回|单程|路上|双程|去程|返程|回程|去时|下水前|上岸后|"
    r"(?:从|走到|走回|回到?|赶到)(?:宿舍|寝室|操场|体育场|泳池|教室|教学楼|图书馆|阅览室|校门|食堂)"
    r"[^,!?;。]{0,10}(?:分钟|小时)|"
    + _SPECIFIC
    + r"[^,。!?;]{0,14}"
    + _EVENT
    + "|"
    + _EVENT
    + r"[^,。!?;]{0,14}"
    + _SPECIFIC
    + r"|(?:得交|提交|截止|填写表格|必做任务|实验记录|我的项目|任务详情|约好|要开会|有组会|我有会议)|"
    r"(?:报告|作业|论文|代码|单词|笔记|实验)[^,。!?;]{0,8}(?:分钟|小时|题目|内容|要求|标题)|"
    r"(?:分钟|小时)[^,。!?;]{0,8}(?:报告|作业|论文|代码|单词|笔记|实验)"
)
_IDENTITY = re.compile(
    r"(?:[和跟与叫、,。是]|^)(?!谢谢|告诉|后来)[王李张刘陈杨黄赵周吴徐孙胡朱马郭何林罗高郑谢宋唐许邓冯韩曹曾彭萧田董潘肖袁][一-龥]{1,2}"
    r"(?=跟|和|与|把|向|同学|老师|刚|说|让|给|又|也|在|了|去|来|做|没|,|。|$)|小[王李张刘陈杨黄赵周吴徐孙胡朱马郭何林罗高郑谢宋唐许邓冯韩曹曾彭萧田董潘肖袁]"
)


# Apply to the unsplit original as well as the proposed message. A masked
# address is still a reason to stay local, including for the weather tool.
_ADDRESS = re.compile(
    r"(?:^|[,。;!?])(?:家在|住(?:址|所|在|[一-龥]{1,10}(?:苑|路|街|小区|居民区|公寓|花园|广场)))|"
    r"(?:苑|小区|公寓|花园|广场|家园|号楼|座|楼|栋|幢|园|里|村)[A-Za-z0-9]{1,4}[-#][A-Za-z0-9]{2,6}(?![\d点分时:])|"
    r"我(?:家|现在|目前|暂时|最近)?(?:居住|住)(?!意|手|院|嘴|脚|口)|我家(?:在|是|位于)|"
    r"(?:路|街|巷|弄|大道|里弄|小区|公寓|单元|幢|栋|楼|门牌)[A-Za-z\-#]?[0-9零〇一二两三四五六七八九十百]{1,6}(?:号|室|栋|幢|楼|弄|单元)|"
    r"(?:公寓|小区|宿舍|寝室)[^,。!?;]{0,14}(?:楼|号|座|幢|栋|层|单元|室|[0-9]{3})|"
    r"(?:[0-9一二两三四五六七八九十A-Za-z]{1,8}(?:幢|栋|单元|号楼|层|楼|座))[\-#A-Za-z]?[0-9〇零一二两三四五六七八九]{2,5}(?![点时分:])"
)


def contains_address(text):
    return bool(_ADDRESS.search(re.sub(r"\s+", "", normalize(text))))


# These labels introduce unstructured private prose. Removing just one
# sentence would still expose text following a comma or a quotation mark.
_PERSONAL_PROSE = re.compile(
    r"(?:日记|问卷|回顾)(?:里|中|上|的|面|头)*(?:这样|这么|曾经|曾|还|也|有|当时|刚才|已经)*(?:写|提到|提及|说|记着|记录|原文|内容|原话|摘录|如下|[“‘「『:\"《])|"
    r"(?:名字|姓名|真名|本名|昵称|网名)(?:就|是|叫|为|:)|(?:我|同学|室友|队友|朋友|同桌|老师|他|她)(?:名叫|叫做|叫(?!我|你|他|她|人))"
)


def personal_prose(text):
    return bool(_PERSONAL_PROSE.search(re.sub(r"\s+", "", normalize(text))))


def private_context(message, original):
    """Final check on the actual outgoing text, including early conversational routes."""
    from .journey_text import has_legs
    from .preferences import managed

    return bool(
        managed(original)
        or managed(message)
        or "〔已隐藏〕" in redact(original)
        or _IDENTITY.search(normalize(original))
        or contains_address(original)
        or personal_prose(original)
        or personal_prose(message)
        or has_legs(message)
        or _PRIVATE_CONTEXT.search(re.sub(r"\s+", "", unicodedata.normalize("NFKC", message)))
        or re.search(
            r"住在|住址|地址|门牌|楼栋|房号|房间|\d(?:室|栋|号楼|号房)",
            re.sub(r"\s+", "", normalize(original)),
        )
    )


def mentions_rating(text):
    """Minimize personal data even if the extractor cannot form a diary entry."""
    return bool(
        re.search(
            r"(?<!\d)[0-9][.]\d{1,3}(?:分(?!钟)|颗?星|档|级|/5)|"
            r"(?<![\d:时点十百一二三四五六七八九])(?:[一二两三四五1-5](?:分(?!钟)|/5|档|级))|"
            r"(?:身体状态|身体状况|体感|精力|体力|睡眠|情绪|专注|注意力|心情|日记|评分|自评|问卷|睡得)"
            r"(?:打了?|是|为|才|给|值|约|大概|就|只有|:|在|有|分数|评分|评了?|得分|算|打个){0,5}"
            r"(?:(?:只|我|给|自己|能|打|了|评|算|才){1,9}[1-5一二两三四五](?=[,。!?;]|$)|[0-9]+[.]\d+|[0-9一二两三四五](?:颗?星|星级|成)|[1-5一二两三四五](?=[,。!?;]|$))|"
            r"(?:身体状态|身体状况|体感|精力|体力|睡眠|情绪|专注|注意力|心情|日记|评分|自评|问卷|睡得)[^,。!?;]{0,14}?(?:[,。;、])?(?:[0-9一二两三四五](?:[.]\d)?(?:分(?!钟)|/5|级|档)|[1-5一二两三四五]$)",
            re.sub(r"\s+", "", normalize(text)),
        )
    )


def historical_activity(text):
    s = re.sub(r"\s+", "", normalize(text))
    verb = r"(?:聊(?:天)?|交流|交谈|散步|走(?:路)?|跑步?|游泳?|运动|骑(?:行|(?:自行|单)?车)?|健身|锻炼|社交|步行|打球)"
    amount = r"[^,。!?;]{0,10}?(?:分钟|小时|钟头|刻钟|公里|千米|米|km|英里|步数|[0-9](?:h|min)|[0-9一二两三四五六七八九十几]+圈)"
    past = r"(?:昨晚|昨[天日夜]|今天|刚[刚才]?(?!好|巧|下课)|前天|上周|已经|之前|早些时候|今早|最近|近期|过去|近[0-9一二两三四五六七八九十几]+[天周日])"
    for clause in re.split(r"[,。;!?]", s):
        if re.search(
            r"(?:聊天?|交流|交谈|走去.{0,5}花|走到.{0,5}花|走了).{0,9}(?:分钟|小时|刻钟)", clause
        ) and not re.search(
            "想|打算|计划|明天|希望|准备|有空|等会|往返|去程|回程|安排|改成|走到.{1,8}要", clause
        ):
            return True
        # Check completed activities before intentions. “刚好想跑” is prospective,
        # while “刚跑完，还想再跑” contains a measurement as well as a request.
        if re.search(r"骑完(?:(?:一|1|两|2)趟)?(?:自行|单)?车(?:了|啦|回来|回去|到|$)", clause):
            return True
        completed = re.search(
            verb + r"(?:完|过|了)(?:了|有|大概|大约|约|足足|将近|整整|快|差不多){0,3}"
            r"(?=[数半一两二三四五六七八九十百千万几\d])" + amount,
            clause,
            re.I,
        )
        if completed and not re.search(
            r"(?:打算|想|计划|如果|准备|争取|要是).{0,6}$", clause[: completed.start()]
        ):
            return True
        if re.search(
            r"(?:刚刚?|刚才|已(?:经)?|昨[天晚]|今早|今天|早上|上午|中午|下午|晚上|之前).{0,10}"
            r"(?:散完步|跑完步|游完泳|骑完车|打完球|锻炼完|运动完)|(?:散完步|跑完步|游完泳|打完球|锻炼完|运动完)了",
            clause,
        ):
            return True
        # Scope past-tense cues to the same activity, without crossing a new intention.
        for action in re.finditer(verb + amount, clause, re.I):
            prefix = clause[: action.start()]
            # “昨天出发后骑车半小时” is a past measurement. A trip verb
            # or a destination alone cannot turn it into a future request.
            if re.search(
                r"昨[晚天日夜]|前天|上周|刚(?:刚|才)|已经|今早|早些时候|过去", prefix
            ) and not re.search(r"(?:刚刚|刚才|已经).{0,5}(?:决定|打算|准备|想要|计划)", prefix):
                return True
            if re.search(
                r"想|希望|决定|打算|计划|准备|去程|路上|往返|出发|[点时0-9]之前$|刚好|刚巧|刚下课|明天|后天|有空|能不能",
                prefix,
            ) or re.search(r"吧|就够|再留", clause[action.end() :]):
                continue
            if re.search(past + r".{0,30}$", prefix) or re.fullmatch(
                r"我?(?:上午|今早|早上|下午|中午|傍晚|晚上|昨晚)", prefix
            ):
                return True
    return False


def mentions_measurement(text):
    """Wearable readings and sleep times never go to a conversation provider."""
    return historical_activity(text) or bool(
        re.search(
            r"手环|手表|可穿戴|fitbit|apple\s*watch|心率|心跳|血氧|血压|体重|体温|血糖|身高|脉搏|体脂|腰围|呼吸频率|静息心|HRV|RHR|BPM|SpO2|"
            r"睡眠|深睡|浅睡|觉醒|入睡|步数|"
            r"(?:昨晚|昨夜|昨天|今天|早上|今晨|今早|清晨|早晨|凌晨)[^,。!?;]{0,18}(?:上床|醒来|起床|睡着|躺下|睡醒)|"
            r"(?:\d{1,2}:\d{2}|[一二两三四五六七八九十0-9]点半?)(?:才|就)?(?:起床|上床|睡醒|醒来|醒了|睡着)|"
            r"昨[晚夜][^,。!?]{0,18}(?:睡|起床|醒)|"
            r"[\d一二两三四五六七八九十百千万]+(?:多|千|万)?步|"
            r"睡(?:了|着|到|觉)?(?:约|大概)?[\d.半一二两三四五六七八九十]+(?:个?半?小时|分钟|点|:|h)",
            re.sub(r"\s+", "", normalize(text)),
            re.I,
        )
    )


def private_config(text):
    return bool(PRIVATE_CONFIG.search(normalize(text)))


def redact(text):
    result = normalize(text)
    for pattern in REPLACE:
        result = re.sub(pattern, "〔已隐藏〕", result)
    # Keep Chinese prose readable after normalization, while preserving HH:MM.
    return result.replace(",", "，").replace("?", "？").replace("!", "！")

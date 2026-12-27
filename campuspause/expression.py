"""Keep all plan values on-device. Verify connective prose before inserting local facts."""

import re
import secrets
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


# Permit the provider to vary order and tone. Free claims and user-provided titles
# are not part of this vocabulary. A bounded scan avoids regex backtracking.
LINKS = frozenset(
    """
你 不妨 要不要 试试 可以 也可以 也可 还可以 还可 或者 或 也能 也行
先 优先 选择 选 选个 考虑 推荐 建议 去 做 做个 安排 安排上 留出 留 给 用 用上
花 花上 拿出 抽出 拨出 花点时间 把 这段时间 这段空档 这会儿 时间 就 那就
计划 预计 预估 大约 大概 约 左右 大致 需要 时长 是 为 活动时间 活动时长
在 到 能 可 就能 就可以 能在 可以在 即可 返回 回来 回到 回去 结束
再 另外 另一种 另一个 还有 备选 备选方案 主选 首选 方案 的 选择是 有 个
如果 要是 想 想要 换 换成 换个 换换 换一种 节奏 试 换个节奏 换换心情
的话 也 或许 一下 试试看 吧 呀 呢 啦 哦 啊 这样
""".split()
)
PUNCT = "，。！？、；：,.!?;: \n"
ALTERNATE = re.compile(r"另[一外]|备选|换成|也可|还可|也能|或[者许]?|换个|换一种")


# A free-standing sentence can otherwise assert a booking / feeling by
# assembling innocent words. Neutral interjections are the only exceptions.
_BRIDGE = re.compile(
    r"好(?:的|呀)?|另外|或者|(?:如果|要是)?(?:你)?(?:想)?(?:换个节奏|换换心情|换一种节奏|换个选择)(?:的话)?|"
    r"作为备选|备选(?:方案)?|主选|首选|另一种选择"
)


def _connectives(text):
    compact = re.sub("[ \t]", "", text)
    if any(
        part and not MARKER.search(part) and not _BRIDGE.fullmatch(part)
        for part in re.split("[" + re.escape(PUNCT) + "]+", compact)
    ):
        return False
    for part in re.split("[" + re.escape(PUNCT) + "]+", compact):
        if part and MARKER.search(part) and not _valid_clause(part):
            return False
    return True


def _valid_clause(text):
    for piece in MARKER.split(text):
        reachable = {0}
        for i in range(len(piece)):
            if i in reachable:
                for j in range(i + 1, min(i + 8, len(piece)) + 1):
                    if piece[i:j] in LINKS:
                        reachable.add(j)
        if len(piece) not in reachable:
            return False
    return True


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
    if not isinstance(text, str) or not text or len(text) > 140:
        return None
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
    if not _connectives(text) or not _bindings(text.strip(), bool(b)):
        raise ValueError("ungrounded_detail")
    return MARKER.sub(lambda m: values[m[0]], text.strip())

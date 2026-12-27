"""Explicit per-item consent for two finite local ranking preferences."""

from dataclasses import dataclass, asdict
from datetime import timedelta
import re
import secrets

from .guard import normalize

VALUES = {"company": ("solo", "together"), "length": ("short", "long")}
LABELS = {
    "solo": "通常想独处",
    "together": "通常想结伴",
    "short": "通常选短版",
    "long": "通常选常规版",
}
TTL = timedelta(days=30)
_MANAGE = re.compile(
    r"跨天偏好|长期偏好|常用偏好|记住偏好|以后不再这样|忘掉这件事|忘记这件事|确认记住|本轮暂停使用|关闭并删除|"
    r"(?:下次都|下次还按|以后|通常|平时|一直|默认|记住|偏好|忘[记掉]|撤回|删除|不用记|别再记|不再记|别记).{0,24}(?:独处|自己待|一个人|独自|结伴|作伴|找人陪|一起|短[一版点]|常规|长版|时长|长短|同伴|偏好|这一条|习惯|都希望|都想|都选|都用|帮我记)|"
    r"(?:独处|结伴|短版|常规版|偏好).{0,10}(?:删除|不用记|别记|忘[记掉]|不再这样|记住|以后都)"
)
_CANDIDATES = {
    "solo": "独处|一个人|自己待|独自",
    "together": "结伴|作伴|一起|找人陪",
    "short": "短版|短一点|短些",
    "long": "常规|长版",
}


@dataclass(frozen=True)
class UserPreference:
    field: str
    value: str
    source: str
    version: str
    created: int
    expires: int
    space: str = "personal"
    scope: str = "ranking"


def valid(item, now):
    try:
        pref = UserPreference(**item)
        return (
            pref.space == "personal"
            and pref.scope == "ranking"
            and pref.value in VALUES[pref.field]
            and pref.source in ("chat", "choice")
            and re.fullmatch("[0-9a-f]{16}", pref.version)
            and type(pref.created) is type(pref.expires) is int
            and pref.created
            <= int(now.timestamp())
            < pref.expires
            <= pref.created + int(TTL.total_seconds())
        )
    except (KeyError, TypeError, ValueError):
        return False


def managed(text):
    return bool(_MANAGE.search(re.sub(r"\s+", "", normalize(text))))


def remove(ctx, field=None):
    ctx.pop("preference_pending", None)
    ctx.pop("preference_pause", None)
    if field:
        ctx["preferences"].pop(field, None)
    else:
        ctx["preferences"] = {}
    if not ctx["preferences"]:
        ctx["preferences_enabled"] = False


def action(ctx, body, now):
    if ctx["profile"] != "personal":
        raise ValueError("请在我的空间管理偏好。")
    kind = body.get("action")
    entries = ctx.setdefault("preferences", {})
    if kind == "enable":
        ctx["preferences_enabled"] = True
        return "已开启偏好确认。只有逐条确认后才会保存。"
    if kind == "disable":
        remove(ctx)
        return "已关闭并删除这台设备上保存的偏好。"
    if not ctx.get("preferences_enabled"):
        raise ValueError("请先开启跨天偏好。")
    if kind == "pause":
        ctx["preference_pause"] = True
        return "下一次安排先不用长期偏好。"
    if kind == "delete" and body.get("field") in entries:
        remove(ctx, body["field"])
        return "已删除这项偏好。"
    if kind == "dismiss":
        ctx.pop("preference_pending", None)
        return "这项偏好没有保存。"
    if kind == "choose":
        field, value = body.get("field"), body.get("value")
        if field in VALUES and value in VALUES[field]:
            return suggest(ctx, field, value, "choice")
    if kind == "confirm" and body.get("confirmed") is True and ctx.get("preference_pending"):
        candidate = ctx.pop("preference_pending")
        field = candidate["field"]
        item = asdict(
            UserPreference(
                **candidate,
                version=secrets.token_hex(8),
                created=int(now.timestamp()),
                expires=int((now + TTL).timestamp()),
            )
        )
        if valid(item, now):
            entries[field] = item
            return "已经记在这台设备上，30 天内用于安排时的本机排序。随时可以删除。"
    raise ValueError("偏好或确认已经变化，请重新核对。")


def suggest(ctx, field, value, source):
    ctx["preference_pending"] = dict(field=field, value=value, source=source)
    return "要把这个选择留给下次吗？只在这台设备上保留 30 天，随时可删改。"


def handle(ctx, text, now):
    if not managed(text):
        return None
    s = re.sub(r"\s+", "", normalize(text)).strip(",;。!")
    if ctx["profile"] != "personal" or not ctx.get("preferences_enabled"):
        return "没有保存偏好。想以后也用，可以在我的空间打开设置，单独开启跨天偏好。"
    if re.search(r"别人|室友|同学|他说|她说|如果|假如|要是|[“”‘’「」?]|不要删|别删|别忘", s):
        return "我先不动偏好。你可以在设置里逐项核对。"
    if s in ("确认记住", "确认记住这个", "确认记住这项偏好") and ctx.get("preference_pending"):
        return action(ctx, dict(action="confirm", confirmed=True), now)
    if re.fullmatch(r"(?:请)?关闭并删除(?:所有|全部)?(?:跨天|长期)?偏好|关闭并删除", s):
        return action(ctx, dict(action="disable"), now)
    if "本轮暂停使用" in s:
        return action(ctx, dict(action="pause"), now)
    found = [(k, v) for k, values in VALUES.items() for v in values if re.search(_CANDIDATES[v], s)]
    if re.search(r"忘记|忘掉|撤回|删除|不用记|别再记|不要记|别记|不再|取消", s):
        entries = ctx["preferences"]
        keys = {k for k, v in found if entries.get(k, {}).get("value") == v}
        if not found and len(entries) == 1:
            keys = set(entries)
        if len(keys) == 1:
            return action(ctx, dict(action="delete", field=next(iter(keys))), now)
        ctx.pop("preference_pending", None)
        return "请在设置里选出要删除的那一项。" if entries else "没有保存这项偏好。"
    ctx.pop("preference_pending", None)
    if (
        len(found) == 1
        and re.search(r"以后|下次都|记住|默认|长期|常用", s)
        and not re.search(r"不想|未必|不一定|没说|不要|不喜欢|别选", s)
    ):
        return suggest(ctx, *found[0], "chat")
    return "先不保存。可以在设置里分别选结伴方式和活动长短。"


def for_ranking(ctx, facts):
    """Read only after planning permissions, weather and forecast have been decided."""
    if ctx.pop("preference_pause", False) or not ctx.get("preferences_enabled"):
        return {}
    entries = ctx.get("preferences", {})
    chosen = {}
    if (
        "company" in entries
        and facts.get("company", "any") == "any"
        and facts.get("activity", "auto") == "auto"
        and not facts.get("alternative")
        and not facts.get("exclusive")
        and not facts.get("duration")
    ):
        chosen["_usual_company"] = entries["company"]["value"]
    if (
        "length" in entries
        and facts.get("preference", "auto") == "auto"
        and facts.get("feeling", "unknown") == "unknown"
        and not facts.get("duration")
        and not facts.get("walk_choices")
    ):
        chosen["_usual_length"] = entries["length"]["value"]
    return chosen

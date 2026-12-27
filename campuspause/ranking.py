"""Explicit per-item consent for two finite local ranking preferences."""

import re
import secrets
from dataclasses import asdict, dataclass
from datetime import timedelta

VALUES = {"company": ("solo", "together"), "length": ("short", "long")}
LABELS = {
    "solo": "通常想独处",
    "together": "通常想结伴",
    "short": "通常选短版",
    "long": "通常选常规版",
}
TTL = timedelta(days=30)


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
    if kind == "disable":
        remove(ctx)
        return "已关闭并删除这台设备上保存的偏好。"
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
    if (
        kind == "confirm"
        and body.get("confirmed") is True
        and ctx.get("preference_pending")
    ):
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
            ctx["preferences_enabled"] = True
            entries[field] = item
            return "已经记在这台设备上，30 天内用于安排时的本机排序。随时可以删除。"
    raise ValueError("偏好或确认已经变化，请重新核对。")


def suggest(ctx, field, value, source):
    ctx["preference_pending"] = dict(field=field, value=value, source=source)
    return "要把这个选择留给下次吗？只在这台设备上保留 30 天，随时可删改。"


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

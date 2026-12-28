"""Local object versions and time boundaries shared by forms and conversation."""

from datetime import timedelta
from secrets import token_hex

from . import itinerary
from .runtime import day_value


def token(prefix):
    return prefix + token_hex(6)


def resolve_day(ctx, day):
    today = day_value(ctx["day"])
    for offset, label in enumerate(("yesterday", "today", "tomorrow"), -1):
        actual = str(today + timedelta(days=offset))
        if day in (label, actual):
            return actual
    raise ValueError("请核对目标日期")


def invalidate(ctx, changed_day):
    """Clear affected forecast cache on diary changes while preserving active plan and undo."""
    changed = day_value(changed_day)
    forecast = ctx.get("forecast")
    if forecast:
        target = day_value(forecast["day"])
        first = target - timedelta(days=29)
        if first <= changed <= target:
            ctx["forecast"] = None
    current = ctx.get("current")
    if current:
        target = day_value(current["day"])
        first = target - timedelta(days=29 if current.get("energy") else 1)
        if (
            first <= changed <= target
            and current.get("facts", {}).get("forecast_use") != "omit_plan"
        ):
            ctx["plan_forecast_stale"] = True


def remove_constraint(facts, changes, path):
    """Clear only a validated constraint. Totals and dependent costs stay consistent."""
    head, dot, rest = path.partition(".")
    if dot:
        child = facts.get(head)
        # Validate even when the old object does not exist.
        remove_constraint(child if isinstance(child, dict) else {}, changes.get(head, {}), rest)
        if not child:
            facts.pop(head, None)
        return
    if head in changes:
        raise ValueError(f"clear 与赋值冲突，不能同时设置和移除 {head}")
    facts.pop(head, None)
    if head == "alternative":
        facts.pop("alternative_costs", None)
    if head in itinerary.PAIRS:
        for leg in itinerary.PAIRS[head]:
            facts.get("legs", {}).pop(leg, None)


def overlay(old, patch):
    """Partial object edits preserve siblings. A supplied list replaces the list."""
    merged = dict(old or {})
    for key, value in patch.items():
        merged[key] = overlay(merged.get(key), value) if isinstance(value, dict) else value
    return merged


def merge(facts, updates, default_city=None):
    changes = dict(updates)
    merged = facts.copy()
    if merged.get("venue_only") and any(k in changes for k in ("place", "activity", "alternative")):
        merged.pop("venue_only", None)
        merged.pop("place", None)
    if merged.get("place") == "inside" and not merged.get("venue_only"):
        changes.pop("venue_only", None)
    keep_slot = changes.pop("keep_slot", False)
    if changes.get("when") and changes["when"] != facts.get("when", "today"):
        # “明天同一时段” carries the window, not today's meetings or required task.
        merged.pop("agenda", None)
        merged.pop("pending_event", None)
        if not keep_slot:
            for key in ("start", "end", "span"):
                merged.pop(key, None)
    if (changes.get("when") and changes["when"] != facts.get("when", "today")) or (
        changes.get("city") and changes["city"] != facts.get("city", default_city)
    ):
        for key in (
            "wet_now",
            "pool",
            "feeling",
            "pool_hours",
            "track_here",
            "walk_history",
            "latest",
        ):
            merged.pop(key, None)
    if "activity" in changes and changes["activity"] != merged.get("activity"):
        for key in (
            *itinerary.COST_FIELDS,
            "latest",
            "check_visit",
            "preference",
            "custom_title",
            "activity_site",
            "alternative",
        ):
            merged.pop(key, None)
    if "activity" in changes or "exclusive" in changes or "preference" in changes:
        merged.pop("only_walk", None)
    if not merged.get("alternative") or changes.get(
        "alternative", merged.get("alternative")
    ) != merged.get("alternative"):
        merged.pop("alternative_costs", None)
        merged.pop("indoor_backup", None)
    if changes.get("alternative_costs"):
        changes["alternative_costs"] = itinerary.merge_costs(
            merged.get("alternative_costs", {}), changes["alternative_costs"]
        )
    if "start" in changes and "span" not in changes:
        merged.pop("span", None)
    excluded = {k: set(v) for k, v in merged.get("avoid_at", {}).items()}
    for k, places in changes.pop("restore_at", {}).items():
        excluded.setdefault(k, set()).difference_update(places)
    for k, places in changes.pop("avoid_at", {}).items():
        excluded.setdefault(k, set()).update(places)
    merged.pop("avoid_at", None)
    if any(excluded.values()):
        merged["avoid_at"] = {k: sorted(v) for k, v in excluded.items() if v}
    for key in ("agenda", "pool_hours"):
        if key in changes:
            changes[key] = overlay(merged.get(key), changes[key])
    avoid = set(changes.pop("avoid", merged.get("avoid", [])))
    avoid.difference_update(changes.pop("restore", ()))
    if avoid:
        merged["avoid"] = sorted(avoid)
    else:
        merged.pop("avoid", None)
    merged = itinerary.merge_costs(merged, changes)
    if not merged.get("pending_event"):
        merged.pop("pending_event", None)
        merged.pop("pending_position", None)
        merged.pop("pending_begin", None)
    if not merged.get("agenda"):
        merged.pop("agenda", None)
    merged.setdefault("activity", "auto")
    return merged

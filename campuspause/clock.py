"""The planner uses a single local calendar in mainland China (UTC+8)."""

from datetime import datetime, timedelta, timezone
import re

ZONE = timezone(timedelta(hours=8))


def local_now():
    return datetime.now(ZONE)


def stamp():
    return local_now().isoformat(timespec="seconds")


def minutes(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("时间请填写 00:00 至 23:59")
    return 60 * int(value[:2]) + int(value[3:])


def clock(n):
    if type(n) is not int or not 0 <= n < 24 * 60:
        raise ValueError("请在同一天内选择时间")
    return f"{n // 60:02d}:{n % 60:02d}"


def finish_by(plan):
    """Latest end before a final reserve, independent of any fixed blocks."""
    limit = minutes(plan["end"]) - plan["buffer"]
    return clock(limit) if limit >= minutes(plan["start"]) else None

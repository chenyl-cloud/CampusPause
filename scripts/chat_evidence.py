"""Independent checks on displayed times, including a reference across chat turns."""

import re
import unicodedata

from campuspause.clock import minutes


def reference(turn, history):
    """A read-only conversation can intervene between two linked plans."""
    link = (turn.get("plan") or {}).get("replaces") or turn.get("explains")
    if link:
        for old in reversed(history):
            if old["kind"] in ("feedback", "safety", "cancel"):
                break
            if old.get("plan"):
                return old if old["plan"]["id"] == link else None
        return None
    return history[-1] if history else None


def clocks(text):
    s = unicodedata.normalize("NFKC", text)
    values = re.findall(r"(?<!\d)\d{1,2}:\d{2}(?!\d)", s)
    # Neither an unverified Chinese timestamp nor a visually similar colon
    # may introduce an additional departure or return.
    values += re.findall(
        r"(?<!\d)(?:\d{1,2}|[一二三四五六七八九十两]{1,3})(?:点(?!儿|都|也|时间|小|事|空)|时(?!间|段|长|候))(?:(?:\d{1,2}|[一二三四五六七八九十半]{1,3})分?)?",
        s,
    )
    return values


def review_ok(turn, previous):
    if not turn.get("explains"):
        return True
    p = (previous or {}).get("plan") or {}
    if not p or turn["explains"] != p.get("id") or not p.get("first") or turn.get("trace"):
        return False
    shown = clocks(turn["reply"])
    quoted = turn.get("disputed")
    times = [p["start"], p["end"]]
    if quoted:
        # If the user disputes a time span, compare it against the question.
        from campuspause.intent import understand

        raw = understand(turn["question"], {}, "10:00", pending=previous)
        if raw.get("quoted") != quoted:
            return False
        return shown == times + quoted
    first = p["first"]
    return (
        shown == times + [first["return_at"]]
        and first["title"] in turn["reply"]
        and f"{first['duration']} 分钟" in turn["reply"]
    )


def validated_text(turn, previous):
    """Reject a forged change even if both clocks are otherwise legal returns."""
    reply = turn["reply"]
    plan = turn["plan"]
    prior = (previous or {}).get("plan")
    mentions = ("截止时间从", "开始时间从", "可用时间少了", "可用时间多了")
    if not any(k in reply for k in mentions) and not turn.get("kept_activity"):
        return reply
    if (
        not prior
        or not prior.get("id")
        or plan.get("replaces") != prior["id"]
        or plan["day"] != prior["day"]
    ):
        raise ValueError("Unlinked revision")
    messages = []
    for field, name in (("start", "开始时间"), ("end", "截止时间")):
        old, new = prior[field], plan[field]
        if old != new:
            direction = "提前" if minutes(new) < minutes(old) else "推迟"
            messages.append(f"{name}从 {old} {direction}到 {new}")
    delta = plan["available"] - prior["available"]
    suffix = (
        f"，可用时间{'多' if delta > 0 else '少'}了 {abs(delta)} 分钟"
        if delta and min(plan["available"], prior["available"]) >= 0
        else ""
    )
    prefix = "，".join(messages) + suffix + "。"
    body = (
        reply.removeprefix("已恢复上一次的时间条件并重新核对。")
        .removeprefix("未能读取模型，按时间和你的要求安排。")
        .removeprefix("未记录反馈。")
    )
    if not messages or not body.startswith(prefix):
        raise ValueError("Incorrect revision")
    body = body[len(prefix) :]
    if any(k in body for k in mentions):
        raise ValueError("Repeated revision")
    if turn.get("kept_activity"):
        a = plan["first"]
        old = prior.get("first")
        if (
            not old
            or not a
            or any(a[k] != old[k] for k in ("title", "kind", "duration", "timeline", "return_at"))
        ):
            raise ValueError("Changed an allegedly unchanged activity")
        if (
            (prior.get("backup") or {}).get("kind") != (plan.get("backup") or {}).get("kind")
            or a["travel"]
            or a["prep"]
            or a["conditions"]
            or a["outside"]
            or plan.get("agenda")
            or plan["buffer"] != prior["buffer"]
        ):
            raise ValueError("Material change hidden by short form")
        expected = f"{a['timeline'][0]['start']} 开始，{a['title']} {a['duration']} 分钟仍然放得下，{a['return_at']} 结束。"
        if a["spare"]:
            expected += f"还剩 {a['spare']} 分钟可以自由支配。"
        if not body.startswith(expected):
            raise ValueError("Unverified compact plan")
        body = body[len(expected) :]
    return body

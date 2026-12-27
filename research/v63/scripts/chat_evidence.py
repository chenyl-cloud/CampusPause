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
    s = re.sub(r"(?<=\d)\s*[:∶﹕]\s*(?=\d)", ":", s)
    s = re.sub(
        r"一点(?=余地|空间|余量|力气|精神|耐心|心情|勇气|动力|兴趣|时间|都|儿|点)"
        r"|(?<=[松轻闲慢好短静多快少暖留宽])一点(?!半|钟|出|走|到|回|离|去|[0-9一二三四五六七八九十])",
        "些",
        s,
    )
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
        # A stripped reference must not turn a factual explanation into free chat.
        return not (
            turn.get("kind") == "review"
            and (
                turn.get("disputed")
                or "是你能用的整段时间" in turn["reply"]
                or "我按 " in turn["reply"]
                and "要改用" in turn["reply"]
            )
        )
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
        and re.findall(r"共 (\d+) 分钟", turn["reply"])
        == ([str(first["total"])] if first["prep"] or first["travel"] else [])
        and f"{first['title']}本身用 {first['duration']} 分钟" in turn["reply"]
        and re.findall(r"剩下的 (\d+) 分钟", turn["reply"])
        == ([str(first["spare"])] if first["spare"] else [])
        and re.findall(r"另留了 (\d+) 分钟", turn["reply"])
        == ([str(p["buffer"])] if p["buffer"] else [])
    )


def card_only(turn):
    """Only an unchanged short revision or a verified primary-only reply may omit option B."""
    if turn.get("kept_activity"):
        return True
    p = turn["plan"]
    b = p.get("backup")
    params = next((e["params"] for e in turn["trace"] if e["tool"] == "plan_activity"), {})
    if turn.get("simple_edit"):
        a = p["first"]
        return bool(
            b
            and p.get("replaces")
            and not params.get("alternative")
            and not p["model_changes"]
            and not a["travel"]
            and not a["prep"]
            and not a["conditions"]
            and not p.get("agenda")
            and not re.search(r"备选|备用|第二|两种|另一个|替代", turn.get("question", ""))
            and b["title"] not in turn["reply"]
            and clocks(turn["reply"]) == [p["start"], a["return_at"]]
        )
    meta = (turn.get("remote") or {}).get("compose") or {}
    return bool(
        turn.get("spoken_primary_only")
        and b
        and turn["engine"] == "deepseek"
        and meta.get("valid")
        and not meta.get("fallback")
        and b["title"] not in turn["reply"]
        and "backup" not in p["model_changes"]
        and not params.get("alternative")
        and not re.search(r"备选|备用|第二种|另一个方案|替代", turn.get("question", ""))
    )


def narrative_ok(turn):
    """Check the displayed roles and date claims independently of the model's markers."""
    if turn.get("engine") != "deepseek" or turn["kind"] not in ("listen", "plan"):
        return True
    reply = unicodedata.normalize("NFKC", turn["reply"])
    unquoted = re.sub(r'“[^”]+”|‘[^’]+’|「[^」]+」|"[^"]+"', "", re.sub(r"\s+", "", reply))
    if re.search(
        r"你先听我说|我(?:刚才?|刚刚|也)?(?:跟|和|与).{1,7}(?:起了争执|吵了|吵架)", unquoted
    ):
        return False
    days = re.findall(
        r"前天|昨[早晚天日夜儿]|上个?(?:周|星期|礼拜)[一二三四五六日天]?|上个月|去年", reply
    )
    if any(day not in turn.get("question", "") for day in days):
        return False
    p = turn.get("plan") or {}
    a, b = p.get("first"), p.get("backup")
    if not a:
        return True
    if any(int(n) != a["spare"] for n in re.findall(r"(?:还剩|剩下的?)\s*(\d+)\s*分钟", reply)):
        return False
    for opt in (a, b):
        if not opt:
            continue
        shown = re.findall(re.escape(opt["title"]) + r"\s*(\d+)\s*分钟", reply)
        if any(int(n) != opt["duration"] for n in shown):
            return False
    if not b or b["title"] not in reply:
        return True
    # Replace the two *rendered offers*, rather than asking the emitter
    # about its source text. A bad response can still have legal clocks.
    for item, label in ((a, "甲"), (b, "乙")):
        title = re.escape(item["title"])
        reply = re.sub(
            title + r"\s*\d+\s*分钟[,，]\s*\d\d?:\d\d\s*(?:回来|结束|返回)", label, reply
        )
        reply = reply.replace(item["title"], label)
    compact = re.sub(r"[\s、,。!?:;…\-]+", "", reply)
    return not re.search(
        r"再(?:来|去|做|试试|选择?)?[甲乙]|接着|然后|两(?:项|个|件事)都|都(?:要|得|必须|一起)?做|"
        r"(?:首选|主选|首推|先做|首先|优先)(?:是|为|考虑|选|推荐)?乙|乙(?:最合适|是首选|为主|优先)|"
        r"(?:备用|备选|次选)(?:为|是|选)?甲|甲(?:留作|留做|当作|作为|是|为)?(?:备选|备用|其次|第二选择)(?!(?:是|为|可以是)?乙)",
        compact,
    )


def bound_returns(turn, body):
    """Remove exact labelled intervals. Each remaining return must belong to its own offer."""
    p = turn["plan"]
    if not p.get("first") or turn.get("kept_activity"):
        return not clocks(body)
    ordered = []
    for key in ("first", "backup"):
        o = p.get(key)
        if not o or (key == "backup" and card_only(turn)):
            continue
        visit = next(seg for seg in o["timeline"] if seg["label"] == o["title"])
        label = f"{visit['start']}–{visit['end']} {o['title']} {o['duration']} 分钟"
        if label in body:
            body = body.replace(label, o["title"], 1)
            if not o["travel"] and not o["prep"]:
                continue
        at = body.find(o["title"])
        if at < 0:
            return False
        ordered.append((at, o["return_at"]))
    return clocks(body) == [value for _, value in sorted(ordered)]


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
        if clocks(body) or re.search(r"\d+\s*分钟", body):
            raise ValueError("Unexpected details after a compact revision")
    return body

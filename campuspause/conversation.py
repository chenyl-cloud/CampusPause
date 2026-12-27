"""Discourse across turns. Questions about a plan never recreate it."""

import re

from .clock import minutes
from .expression import reason
from .planning import family


def window_choice(last, active_id, text):
    """Resolve a short answer only for the last question about this same plan."""
    if not (active_id and last and last.get("explains") == active_id and last.get("disputed")):
        return None
    s = re.sub(r"[\s，,。！!、]+", "", text)
    if re.fullmatch(
        r"(?:不|不用|不必|先别改|别改|不改了?|不用改了?|不要改了?){0,2}(?:保留|就按|用|还是|维持)?(?:前一?个|前者|原来?的?|之前的?)?(?:安排|时段|时间|计划)?(?:吧|就好)?",
        s,
    ) and re.search(r"不|别改|前一?个|前者|保留|原来|原时段|原安排", s):
        return False
    if re.fullmatch(
        r"(?:是的?|好[的啊]?|没错|对的?|确认|可以|嗯|行)(?:就这样)?|(?:是的?|好[的啊]?|没错|对的?|确认|可以|嗯|行)?(?:那?就)?(?:改用|按|改成|改到|换成|用|选)?(?:后者|后一?个|第二个|新的|我刚才?说的)(?:时段|时间)?(?:吧|来排|安排|重新排)?",
        s,
    ):
        # Reuse normal validation for reversed, expired or conflicting hours.
        return "改到" + "到".join(last["disputed"])
    return None


def carry_listening(last, route, text):
    """Carry the conversational intent, never reuse raw messages as model context."""
    if not last or not last.get("listening") or route.get("decline_only"):
        return route
    # A time inside a story isn't a request to move the current appointment.
    narration = re.search(
        r"刚才|昨[天晚]|当时|那天|上[周次]|之前|原来|说好|本来说|后来|那会|等到|"
        r"(?:他|她|同学|队友|老师|经理|室友).{0,7}(?:叫|让|喊|要|说|怪|骂|催|逼)我",
        text,
    ) and re.search(r"\d{1,2}[:点时]|[一二两三四五六七八九十]点", text)
    resume = re.search(
        r"安排|规划|重排|空档|现在有空|还是|我.{0,6}(?:得走|要走|要回|得回|想去|想要|想自己|想一个人)|帮我排|改到|改成|改为|改用|才对|最迟|截止|最晚|别安排要|就得走",
        text,
    )
    # A completed sentence about the past does not date a fresh request.
    if narration and re.search(
        r"[。！？!?](?:现在|今天|明天)?[^。！？!?]{0,24}(?:想去|想看|想走|帮我|我想|安排|规划|想听)",
        text,
    ):
        resume = True
    if narration and not re.search("昨天|昨晚|上周|那天|当时|他说|她说|说错了?话", text):
        resume = resume or re.search("说错|讲错|时间不?对|时间错|应该是", text)
    if narration and not resume and route["action"] in ("listen", "plan_activity", "clarify"):
        return dict(action="listen", updates={}, listen_only=True, continuing=True, local_only=True)
    if route["action"] == "listen" and route.get("local_only") and not route.get("response"):
        return dict(route, listen_only=True, continuing=True)
    if (
        route.get("local_only")
        or route["action"] not in ("listen", "plan_activity")
        or route.get("period_window")
    ):
        return route
    if (
        not re.search(
            "安排|规划|空档|推荐|出发|重排|帮我排|再排|可以排|有空|想去|想要|还是想", text
        )
        and re.search(
            "做了|做完|说过|她却|他却|发生|委屈|吵|闹|昨天|上周|那时候|结果他|结果她|队友|后来|当时|全算|偷懒|负责",
            text,
        )
        and not set(route["updates"]) & {"start", "end", "skip_weather", "skip_forecast"}
    ):
        return dict(
            action="listen",
            listen_only=True,
            continuing=True,
            updates={k: v for k, v in route["updates"].items() if k in ("mood", "feeling")},
        )
    if (set(route["updates"]) - {"mood", "feeling"}) or re.search(
        "重排|帮我排|安排|规划|计划|改约|推荐|几点|空档|重新来|继续排|回到刚才|出发|天气|预测|反馈|换一个|可以排了",
        text,
    ):
        return route
    return dict(route, action="listen", listen_only=True, continuing=True)


def local_listener(question, updates, continuing=False):
    """Offline acknowledgements only where a topic is clear in the current message."""
    # An explicit invitation to talk takes precedence over advice, even
    # when the person is quoting something they said in an argument.
    just_listen = re.search("先听|听我说|不想听|不用给|别给|别分析|让我说完", question)
    if not just_listen:
        if re.search(r"(?:怎么|怎样|如何).{0,8}道歉", question):
            return "可以先说：“对不起，我想把刚才的事说清楚，也想听听你当时的感受。”接着说你想道歉的具体那件事就好。"
        if re.search(r"(?:怎么|怎样|如何).{0,8}(?:开口|跟[他她]说|和[他她]说|沟通|和解)", question):
            return "不妨先发一句：“我有件事想跟你聊聊，你现在方便吗？”不用在第一条消息里把所有话都说完。"
        if re.search(
            r"(?:帮我|替我).{0,10}(?:改|润色|组织|斟酌).{0,10}(?:话|消息|措辞|语言)", question
        ):
            return "把想说的原话发来吧，哪一句最担心对方听了会误会？"
    if re.search("争执|分歧|争论|吵|闹了?矛盾", question):
        if re.search("作业|分工", question):
            return "还得一起做作业，偏偏这时候又吵了一架。你接着说，我听着。"
        if just_listen:
            return "刚跟人起了争执，心里可能还有不少话。你慢慢说，我听着。"
        return "刚才那场争执里，有哪句话让你特别在意吗？"
    if "委屈" in question:
        return (
            "明明自己也出了力，没被看见确实委屈。"
            if re.search("做的事|出力|功劳|全算", question)
            else "嗯，这份委屈可以慢慢说。"
        )
    if updates.get("mood") == "down" or re.search("难受|伤心|很烦|压力", question):
        return (
            "听起来这件事还压在你心里。我在听。"
            if continuing
            else "听起来这件事让你挺难受的。你想从哪儿说起？"
        )
    if updates.get("mood") == "neutral" or updates.get("feeling") == "unknown":
        return "缓过来一些就好。想继续说的话，我在。"
    if updates.get("feeling") == "tired":
        return "听起来你有点累了。想说说刚才发生了什么吗？"
    if "谢谢" in question or "多谢" in question:
        return "不客气，想接着聊随时都行。"
    if just_listen or re.search("只想|吐槽|让我说|听我|陪我聊|想说说", question):
        return "好，你说。我先听，不急着给建议。"
    if continuing:
        return "嗯，我听着。后来呢？"
    if re.search("你好|嗨|哈喽|在吗", question):
        return "在呀。今天想随便聊聊，还是一起看看课间能做点什么？"
    return "我在听。想从哪儿说起？"


def explain(ctx, route):
    """Use the actual plan and its original inputs, not the latest mood or an expired plan."""
    last = ctx["turns"][-1] if ctx["turns"] else {}
    if last.get("kind") == "clarify" and (route.get("about_question") or not ctx.get("current")):
        if last.get("awaiting") == "end":
            return "我还没弄清最晚几点要回来，怕把后面的事挤掉。只补一个截止时间就行。"
        if last.get("awaiting") == "start":
            return "刚才缺的是开始时间，所以我问了出发时刻。告诉我几点开始就行。"
        if "时段" in last.get("reply", "") or "几点" in last.get("reply", ""):
            return "刚才我没能确认可用时段的起止时间，怕占了你有事的那一段，所以多问了一句。"
        return "上一轮我没能确定你的意思，先停下来核对了。" + last.get("reply", "")
    record = next(
        (
            t
            for t in reversed(ctx["turns"])
            if t.get("plan") and t["plan"]["id"] == ctx.get("current")
        ),
        None,
    )
    if not record:
        return "目前没有生效的安排。你指的是之前哪一次建议？"
    p = record["plan"]
    a = p["first"]
    facts = next(
        (item["params"] for item in record["trace"] if item["tool"] == "plan_activity"), {}
    )
    window = [p["start"], p["end"]]
    quoted = route.get("quoted")
    if quoted and quoted != window:
        return f"我按 {'–'.join(window)} 排的，你这次说的是 {'–'.join(quoted)}。要改用后一个时段吗？我先保留原安排。"
    chosen = f"{a['title']}本身用 {a['duration']} 分钟"
    if a["travel"] or a["prep"]:
        chosen += f"，算上路上或准备的时间，共 {a['total']} 分钟"
    chosen += f"，{a['return_at']}" + (" 回来" if a["travel"] or a["outside"] else " 结束")
    why = reason(p, facts)
    blocked = next((x for x in p["excluded"] if x["kind"] == p["requested"]), None)
    if blocked and family(a["kind"]) != family(blocked["kind"]):
        why = f"{blocked['title']}这次没排上，{blocked['reason']}"
    elif facts.get("company") == "solo" and "不用约" not in why:
        why = "你想一个人待着，我避开了需要约人的活动。" + why
    elif facts.get("company") == "together" and a["kind"] == "chat":
        why = "你想结伴，所以先推荐找朋友聊聊。记得先问问对方有没有空"
    elif why == "这段时间里能安排得下" and family(a["kind"]) == facts.get("activity"):
        why = "你提过想做这件事，时间也够"
    intro = ("对，" if quoted else "") + "–".join(window) + " 是你能用的整段时间。"
    if p.get("agenda"):
        intro += f"把固定事项和预留时间算进去后，这个空档有 {p['available']} 分钟。"
    spare = f"剩下的 {a['spare']} 分钟留给你自己，不必排满。" if a["spare"] else ""
    if p["buffer"]:
        spare = f"另留了 {p['buffer']} 分钟。" + spare
    return f"{intro}{why}。{chosen}。{spare}"


def revision(previous, plan):
    if not previous or previous["day"] != plan["day"]:
        return "", False
    changed = []
    for key, label in (("start", "开始时间"), ("end", "截止时间")):
        old, new = previous[key], plan[key]
        delta = minutes(new) - minutes(old)
        if delta:
            changed.append(f"{label}从 {old} {'提前' if delta < 0 else '推迟'}到 {new}")
    if not changed:
        return "", False
    head = "，".join(changed)
    diff = plan["available"] - previous["available"]
    if diff and min(plan["available"], previous["available"]) >= 0:
        head += f"，可用时间{'多' if diff > 0 else '少'}了 {abs(diff)} 分钟"
    a, b = previous["first"], plan["first"]
    unchanged = bool(
        a
        and b
        and all(a[k] == b[k] for k in ("kind", "title", "duration", "timeline", "return_at"))
    )
    return head + "。", unchanged

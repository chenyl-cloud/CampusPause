"""Discourse across turns. Questions about a plan never recreate it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from .runtime import day_value

from .chat_context import asks_recall, changes_topic, social_followup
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
        return dict(
            action="listen", updates={}, listen_only=True, continuing=True, local_only=True
        )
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


_NO_QUESTIONS = re.compile(
    r"(?:别|不要|不必|不用|不想被|无需|不)(?:再|继续)?(?:追问|问)|不想(?:再)?(?:回答|答题|被问)|先别问"
)


_END_CHAT = re.compile(
    r"(?:^|[，,。！!；;\s])(?:那|好)?(?:我们)?(?:今天|这次)?(?:就)?(?:先)?"
    r"(?:(?:聊|说|谈)到这(?:里|儿)?|不聊了)(?:吧|啦|了|啊)?"
    r"(?:[，,。！!\s]*(?:不用|别|不必|无需)(?:再|继续)?(?:追)?问(?:我)?(?:啦|了|吧)?)?[。！!\s]*$"
)


def local_listener(question, updates, continuing=False):
    """Offline acknowledgements only where a topic is clear in the current message."""
    if _END_CHAT.search(question):
        return "好，先聊到这儿。"
    # An explicit invitation to talk takes precedence over advice, even
    # when the person is quoting something they said in an argument.
    just_listen = re.search("先听|听我说|不想听|不用给|别给|别分析|让我说完", question)
    if _NO_QUESTIONS.search(question):
        if re.search("用心|心血|付出|努力", question) and re.search(
            "没人|没被|没看见|看不到", question
        ):
            return "花了那么多心思，却好像没人看见，确实挺委屈的。我听着。"
        return "好，我先听，你慢慢说。"
    if not just_listen:
        if re.search("分享.{0,3}好消息|告诉你.{0,3}好消息", question) and not re.search(
            "不是|没有|没能|可惜|但是|并不|坏消息", question
        ):
            return "真好！谢谢你来跟我分享，也替你开心。"
        if (
            re.search("笑话|段子|冷场", question)
            and re.search("哈哈|笑死|好笑|笑了|这个梗", question)
            and not re.search("再来|再讲|再说", question)
        ):
            return "哈哈，这个梗够冷的，气氛都跟着降温了。"
        if re.search(
            r"(?:一句|一句话|口语|简短|随便|像平常).{0,8}道歉|道歉.{0,12}(?:一句|口语|简短|平常)",
            question,
        ):
            return "不好意思啊，刚才是我做得不妥，对不起。"
        if re.search("笑话|段子|逗我笑", question):
            return "同学问我，为什么每次去图书馆都带把尺子？我说，想看看自己到底进步了多少。"
        if re.search("婉拒|礼貌.{0,3}拒绝|不想答应", question):
            return "可以说“谢谢你想到我，这次我就不参加了，祝你们玩得开心。”"
        if re.search("道歉|致歉|和好|和解|说对不起", question) and not re.search(
            "不想道歉|不要道歉|不道歉", question
        ):
            return "可以先说“对不起，刚才有些话我没说好。等你方便的时候，我想听听你的想法。”"
        if re.search(r"(?:话|消息|文字).{0,5}改得", question):
            return "把原话贴过来吧，我帮你保留意思，把语气放柔一点。"
        if re.search(r"(?:帮我|给我|替我)想一?句", question) and (
            quote := _QUOTE.search(question)
        ):
            return f"可以这样说“{quote[0][1:-1].rstrip('。')}，谢谢你理解。”"
        if re.search("开场白|写一句|写句|说开", question):
            return "可以这样说：“刚才我有点急，怕没把自己的意思说清楚。咱们找个时间聊聊？”"
        if re.search("两个办法|两个主意|两种办法", question):
            return "一是先发一句“刚才有点急，咱们能再聊聊吗？”二是把最想解决的事写下来，见面时先听听对方怎么想。"
        if asks_recall(question):
            if "谁" in question:
                return "我不确定你指的是谁。能给我一点提示吗？"
            return "我这边没有那段对话的线索。给我个关键词就好。"
        if re.search("上次.*谁|上面说谁|记得我.*谁", question):
            return "我现在没法确定你说的是谁。给我一点提示就好。"
        if re.search(
            r"(?:怎么|怎样|如何).{0,8}(?:开口|跟[他她]说|和[他她]说|沟通|和解)", question
        ):
            return "不妨先发一句：“我有件事想跟你聊聊，你现在方便吗？”不用在第一条消息里把所有话都说完。"
        if re.search(
            r"(?:帮我|替我).{0,10}(?:改|润色|组织|斟酌).{0,10}(?:话|消息|措辞|语言)", question
        ):
            return "把想说的原话发来吧，哪一句最担心对方听了会误会？"
    # Apply the same subject and negation checks as an online listen proposal.
    from .grounding import SIGNALS, verified_cues

    focus = re.search(SIGNALS["unfocused"], question)
    if focus and verified_cues(question, [dict(tag="unfocused", quote=focus[0])]):
        return "想集中注意力却总是分心，确实磨人。你接着说。"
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
    if updates.get("mood") == "up":
        return "听你这么说，我也跟着开心了。" if continuing else "真替你高兴！谢谢你来跟我分享。"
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
    evidence = PlanEvidence.current(ctx)
    if not evidence:
        return "目前没有生效的安排。你指的是之前哪一次建议？"
    p, a, facts = evidence.plan, evidence.plan["first"], evidence.inputs
    if route.get("aspect") == "changes":
        prior = next(
            (
                t["plan"]
                for t in ctx["turns"]
                if t.get("plan") and t["plan"]["id"] == p.get("replaces")
            ),
            None,
        )
        if not prior or not prior["first"]:
            return "没有可对照的上一版安排。"
        return (
            revision(prior, p)[0]
            + f"原来是{prior['first']['title']}，现在是{a['title']}，{a['return_at']} 结束。"
        )
    if route.get("aspect") == "current":
        return f"还在，{p['start']} 到 {p['end']} 这段安排的是{a['title']}，{a['return_at']} {'返回' if a['travel'] else '结束'}。"
    if route.get("aspect") == "finish":
        return f"{a['title']} {a['return_at']} {'返回' if a['travel'] else '结束'}。"
    if route.get("aspect") == "timing":
        return f"{p['start']} 到 {p['end']} 有空，{a['title']} 在 {a['return_at']} 结束。"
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
    aspect = route.get("aspect")
    if aspect == "alternatives" or route.get("compare"):
        b = p.get("backup")
        return (
            f"两种任选一种。{chosen}。另一种是{b['title']}，用 {b['duration']} 分钟，{b['return_at']} 结束。"
            if b
            else f"这次只有一个可行选项。{chosen}。"
        )
    if route.get("version_question") and not quoted:
        return f"{why}。{chosen}。"
    if aspect == "spare":
        return f"按{a['title']}算，还剩 {a['spare']} 分钟。"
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


_EXPLAIN = re.compile(
    r"还剩(?:多长|多少|多久)|剩余时间|还(?:有|留)(?:多少|多久|几分钟).{0,5}(?:空闲|时间|余量|空档)|还有多少余量|"
    r"(?:比较|对比|区别|差别).{0,10}(?:备选|首选|主选)|(?:主选|首选|备选).{0,15}(?:对比|差别|区别)|先说为什么|"
    r"(?:为什么|为啥|凭什么|为何|解释一下|解释下|(?<!想)(?<!找人)说说|怎么(?:会|又|还|这样|这么|给我|没|把|是|只|让我|就|问))[^。!?;]{0,14}"
    r"(?:安排|排|选|推荐|建议|这段|时段|时间|让我|叫我|问我|小时|分钟|用满|留空|余量|问.*几点|看书|散步|独处|备选|主选|休息|常规版|短版|长版|(?:换|改)(?:成|为|到)了)|"
    r"(?:你|刚才|之前)(?:为什么)?(?:会)?(?:排|选|推荐).{1,12}(?:理由|原因|依据)|"
    r"(?:推荐|建议|安排|排这个|这么排|这样排|这次|这个计划|选这个|选它).{0,8}(?:原因|理由|依据|怎么想)|"
    r"怎么又问|怎么没排满|怎么安?排的|怎么选的|为啥是这个|为什么是这个|(?:刚才|之前|上次).{0,5}不是说.+吗"
)


def explanation(s, pending):
    from .intent import _clocks, _TIME

    if re.search(
        r"怎么(?:给我|帮我|来|重新)?(?:安?排|规划)(?:好|才好|比较好|合适|合理|一下)?(?:呢|啊|呀|嘛)?[。?!]*$",
        s,
    ):
        return None
    dispute = bool(
        pending
        and re.search("不是(?:说|要|从)?", s)
        and re.search("吗|[?]", s)
        and len(_TIME.findall(s)) == 2
    )
    if (
        not dispute
        and not _EXPLAIN.search(s)
        and not (
            pending
            and pending.get("kind") in ("plan", "review", "clarify")
            and re.fullmatch(
                r"(?:那|这|这是)?(?:为什么|为啥|怎么回事|怎么想的|说说理由|解释一下)(?:啊|呢|呀)?[。!?]*",
                s,
            )
        )
    ):
        return None
    if re.search(
        r"(?:请|帮我|给我|还是|现在|那就|重新|直接|我要|我想|那|,)(?:改到|改成|改为|换成|重排|重新排|换一个|取消)|(?:^|[,。!?])(?:改成|改到|改为|换成|重排|重新安排|取消安排)",
        s,
    ):
        return None
    try:
        times = [time for time, _ in _clocks(s)]
    except ValueError:
        times = []
    return dict(
        action="review",
        explain=True,
        compare=bool(re.search("比较|对比|区别|差别", s)),
        local_only=True,
        updates={},
        quoted=times if len(times) == 2 else [],
        about_question=bool(re.search("问|追问|多个时段", s)),
        version_question=bool(re.search("常规版|长版|短版", s)),
    )


_EDIT = re.compile(
    r"(?:[帮给]我|请|我也想|我想|还是|再|直接)?(?:调到|改成|换成|改为|改到|调成|改一下|重排|安排一下|重新安排|换一下|帮我排)|(?:我想|我要|我也想|现在想|想去)(?:去|换|听|看|跑|读|练|自己|独处|找|约|一个人)|得走|得回|最晚|截止|到.{0,4}点"
)
_NARRATION = re.compile(
    r"吐槽|想(?:跟你|和你)?分享|想(?:跟你|和你)?说说|跟你分享|提到|笑我|说我|总?让我|没答应|没同意|好委屈|发愁|崩溃|挫败|考砸|看不进去|读不进去|难过|先听|就想有人陪|烦死|我只是说|不是要改|不用改|别改计划|没打算改|讲笑话|举个例子|打个比方|开场白|想聊电影|写代码老出错"
)
_QUOTE = re.compile(r"""[“‘「『"'].*?[”’」』"']""")
_REPORTED = re.compile(
    r"(?:他|她|同学|室友|队友|朋友|老师|别人)(?:们)?(?:总是?|一直|非要|还|又|刚才)?(?:说|想|要求|叫|让|建议|希望|要我|劝|问|推荐)[^,。;!?]*"
)


_PLAN_REFERENCE = re.compile(
    r"(?:安排|计划|空档|(?:上次|刚才|先前|之前|原来).{0,8}排|给我排[了的]|那段|那次|原来那[个条]|首选|主选|备选|备用|第一[个项]|第二[个项])"
)
_RECALL = re.compile(
    r"还在|还有效|还算数|还是原来|还保留|没变吧|有没有变|变了吗|排了什么|排的什么|安排的啥|"
    r"排了啥|有什么安排|安排是(?:什么|啥)|之前.{0,8}排的|原来.{0,8}排的|"
    r"(?:几点|什么时[间候]|何时|多[长久]).{0,5}(?:开始|回|结束|出发|到|完)|"
    r"(?:开始|返回|结束|出发).{0,5}(?:几点|什么时[间候]|何时)|各是几点|分别是几点"
)


_KEEP = re.compile(
    r"(?:先|暂时|现在|还是|就)?(?:别|不要|不用|不必|不想|不|暂缓)(?:给我|再|真的|实际|直接|动手)?(?:改动?|修改|变动|换|调|动|重排)(?!成|为|到|去|一下|个|另一|室内|室外|天)"
    r"(?:了|吧|约|动|变|换|原来?的?|之前的?|这次的?|现有的?|我的|原)?(?:计划|安排|方案|时间|时段|活动)?(?:了|吧|啊)?$|"
    r"(?:照旧|不变|不动|维持原样|原样保留|撤回(?:刚才|这次)?(?:的)?(?:修改|改动|改约|请求)?|"
    r"(?:按|保留|沿用|照|维持|用回|照着)(?:原来?的?|之前的?|先前的?|旧的)(?:计划|安排|那个|方案|来|阅读)?)(?:就行|吧|好了|就好)?$|"
    r"^(?:那|唉|还是|先|又|啊)?算了(?:吧)?$"
)
_WRITE = re.compile(
    r"(?:帮我|给我|替我|能不能|怎么|请).{0,8}(?:写|起草|润色|回一|回复|组织|婉拒|拒绝|措辞|开口|开场白|道歉|说得|说才)|代写|改写|(?:帮我|给我|替我)想(?:个|一?句|一?段)(?:话|说法|[“‘「『]|$)|只是复述|这句话怎么|(?:这|那|一)(?:段|句)(?:话|消息|文字).{0,5}改(?:得|成|为)"
)
_COMMIT = re.compile(
    r"(?:(?:给|帮|替)我|请你?|现在|还是|就|决定|这回)?(?:换成|换为|改成|改为|改到|改听|调到|重新排|取消(?:这次|当前)?(?:计划|安排)|重排|重新安排|帮我排|给我安排)|"
    r"(?:请|帮我|给我|就|直接|现在)?把.{1,14}(?:换|改|留给|用来|拿来|调到)|"
    r"(?:我|现在|还是|我决定)(?:要|想|想去|打算|改去)(?:去|听|看|跑|学|走|游|读|约|自己|独处|换)|"
    r"(?:就)?得走|得回|必须回|必须走|最迟|最晚|截止"
)
_DUBIOUS = re.compile(
    r"本来(?:想|打算)|原本|犹豫|拿不准|没决定|随口|考虑过|纠结要不要|只是问|打个比方|只是举例|只是想想|并没答应|没打算"
)
_TASK = re.compile(
    r"帮我|给我|请|安排|推荐|规划|重排|换成|改成|改到|挑个|腾出|留给|空档|来点|有空|想去|我想|想找|希望|打算|准备"
)


@dataclass(frozen=True)
class Mandate:
    """Evidence about this turn, independent of the tentative local intent."""

    own: str
    explicit: bool
    veto: bool
    writing: bool
    tentative: bool

    def permits_plan(self):
        return not (self.veto or self.writing or self.tentative) and bool(
            self.explicit or _TASK.search(self.own)
        )


def mandate(text):
    from .guard import normalize

    compact = re.sub(r"\s+", "", normalize(text)) if text.strip() else ""
    own = _REPORTED.sub("", _QUOTE.sub("", compact))
    explicit = veto = tentative = writing = False
    since = 0
    for part in re.finditer(r"[^,。;!?]+", own):
        clause = part[0]
        if _KEEP.search(clause) and not re.search(
            r"^(?:开始|结束|截止|出发|返回|.{0,8}(?:时间|时长|时刻|起止|分钟|小时|起点|终点)|地点|时段|备选|主选|路程|日期|其他|其余|别的|活动本身)(?:都|先|还是)?(?:不变|不改|照旧|别动|按原来)",
            clause,
        ):
            # A refusal of one activity is handled by the activity parser.
            veto, explicit, since = True, False, part.end()
        if _WRITE.search(clause):
            writing = True
        if _DUBIOUS.search(clause):
            tentative = True
        op = _COMMIT.search(clause)
        if op and not (
            re.search(
                r"别|不要|不想|没想|并非|不能|不准|不是|不用|没说|如果|假如|要是|假设|本来|原本|之前|打比方|他让我|她让我",
                clause[: op.start()],
            )
            or re.search(r"会怎样|会如何|怎么样[呢吗]?$|只是问问|^能不能不", clause)
            or _WRITE.search(clause)
        ):
            explicit, veto, tentative, writing = True, False, False, False
    return Mandate(own[since:].lstrip(",。;!?"), explicit, veto, writing, tentative)


def proposal_action(question, route, name):
    """Pure authority check. Classification by itself never grants a write."""
    expected = {"feedback": "ask_feedback"}.get(route["action"], route["action"])
    if route.get("listen_only"):
        return name == "listen"
    permitted = route.get("permits_plan")
    if permitted is None:
        permitted = mandate(question).permits_plan()
    uncertain = route.get("weak") or expected == "listen"
    if name == "listen":
        return uncertain
    if name == "explain_plan":
        return uncertain or expected == "review"
    if name == "plan_activity":
        return (expected == name and not uncertain) or (uncertain and permitted)
    return expected == name and not uncertain


def resolve(route, proposed):
    """Only an affirmative decision may project tentative values into facts."""
    if proposed and not (route.get("missing_goal") and proposed["action"] == "listen"):
        return proposed
    if route.get("weak") and route["action"] == "plan_activity":
        return dict(action="listen", updates={}, listen_only=True)
    if route.get("missing_goal"):
        return dict(action="clarify", updates={}, reason="想把这段时间留给什么活动？")
    return route


def decision(text, facts, now, last, active):
    """Keep a read-only question separate from a change to the current plan."""
    from .intent import understand
    from .guard import normalize

    s = re.sub(r"\s+", "", normalize(text)) if text.strip() else ""
    evidence = mandate(s)
    own, explicit = evidence.own, evidence.explicit
    if evidence.writing:
        return dict(action="listen", updates={}, listen_only=True)
    if evidence.veto:
        if active and re.search("为什么|多久|几点|还剩|还在吗|还有效", s):
            return dict(
                action="review",
                updates={},
                explain=True,
                local_only=True,
                aspect="current" if "还在" in s else "timing" if "几点" in s else "reason",
            )
        return dict(
            action="listen",
            updates={},
            local_only=True,
            response="好，原来的安排留着。" if active else "好，先不安排。",
        )
    if evidence.tentative and not re.search("反馈|打卡|完成了|为什么|几点", s):
        return dict(action="listen", updates={}, listen_only=True)
    if explicit and own and s.endswith(own) and _KEEP.search(s[: -len(own)].strip(",。;!?")):
        text = own
    explicit = explicit or bool(
        _EDIT.search(re.sub("帮我排(?=了|的)", "", own))
        and not re.search("不想改|别改|不要改|不用改|没打算改|只是问问|并没答应", own)
    )
    if (
        not explicit
        and (social_followup(s) or changes_topic(s))
        and not _NARRATION.search(s)
        and not re.search(
            r"计划|安排|推荐|天气|为什么这样|预测|打卡|反馈|[0-9][:点时]|空档|分钟|小时|时段",
            s,
        )
    ):
        return dict(action="listen", updates={}, listen_only=True)
    if (
        not (
            social_followup(s)
            and _NARRATION.search(s)
            and not re.search("计划|安排|主选|备选", s)
        )
        and _PLAN_REFERENCE.search(own)
        and _RECALL.search(own)
        and not explicit
        and not re.search(
            "如果|假如|为什么|为啥|试算|我想改|取消安排|改成|改到|重排|换成|重新排|帮我安排(?!了|的)|选择备选|就选",
            own,
        )
    ):
        aspect = "alternatives" if re.search("备选|备用|第二|各是|分别", own) else "current"
        return dict(action="review", updates={}, explain=True, local_only=True, aspect=aspect)
    if not explicit and re.fullmatch(
        r"(?:我(?:的)?)?(?:室友|舍友|队友|朋友|老师|同学|他|她)(?:们)?(?:今天|现在|最近|说|觉得|好|太|很|有点|挺|真|非常)*(?:累|困|烦|难过|生气|没劲|疲惫|焦虑|走神|没精神|读不进|看不进)[^,。!?;]*[。!?]?",
        s,
    ):
        return dict(action="listen", updates={}, listen_only=True)
    story = _NARRATION.search(s) or (
        s != own and re.search("没答应|没同意|先听|只是|并不|没说|可没", s)
    )
    if (
        story
        and not explicit
        and not re.search(r"反馈|打卡|完成了|走完|[0-9][:点时]|为什么|为啥|别安排", s)
    ):
        observed = understand(own or "听我说", facts, now, pending=last)
        return dict(
            action="listen",
            updates={k: v for k, v in observed["updates"].items() if k in ("feeling", "mood")},
            listen_only=True,
        )
    if re.search("上次.*谁|上面说谁|你记得|问你个事|有没有印象|记得我.*谁", s) or (
        asks_recall(s) and not explicit and not _PLAN_REFERENCE.search(s)
    ):
        return dict(action="listen", updates={}, listen_only=True)
    if (
        active
        and not explicit
        and re.fullmatch(
            r"(?:那|按|照|照着|照原来|照现在|当前|现在|主选|首选|这样|这次|我|总共|还能|大概)*(?:还剩|剩下|还有)(?:多少时间|多少分钟|多久|几分钟|多长时间|多少空闲|多少余量)(?:啊|呢|呀)?[!?。]*",
            s,
        )
    ):
        return dict(action="review", updates={}, explain=True, local_only=True, aspect="spare")
    if (
        active
        and not explicit
        and re.fullmatch(
            r"(?:那|我|大概|预计|这样|主选|首选|刚才那个|活动)*(?:(?:几点|什么时候)(?:能|可以|会)?(?:结束|回来|返回|回去)|(?:结束|回来|返回)(?:是)?几点)(?:啊|呢|呀)?[!?。]*",
            s,
        )
    ):
        return dict(action="review", updates={}, explain=True, local_only=True, aspect="finish")
    if active and re.search("宽裕|有富余|挤得下|松快|空出来|来得及吗", s) and not explicit:
        return dict(action="review", explain=True, updates={}, weak=True)
    route = understand(text, facts, now, pending=last)
    route["permits_plan"] = evidence.permits_plan()
    if route["action"] == "listen" and evidence.explicit and not route.get("local_only"):
        route.pop("listen_only", None)
        route["missing_goal"] = True
    if route["action"] == "plan_activity":
        choices = [
            m
            for m in route.get("mentions", ())
            if m["polarity"] == "want"
            and m["strength"] == "explicit"
            and not m["conditional"]
            and m["actor"] == "self"
        ]
        if (
            any(
                a["target"] != b["target"]
                and re.search("或|还是|又想|也想|要么", s[a["span"][1] : b["span"][0]])
                for a, b in zip(choices, choices[1:])
            )
            and re.search("换成|改成|究竟|到底|要么|又想", own)
            and not re.search(
                "备选|不行|不成|不然|都可以|都行|帮我选|还是(?:请|[帮给替]我)?(?:改|换|想改|想换)|改主意|算了",
                own,
            )
        ):
            return dict(
                action="clarify",
                updates={},
                local_only=True,
                reason="这两个你更想选哪个？我先不改。",
            )
        if (
            re.search("怎么|为什么|为啥|理由|原因", s)
            and explicit
            and re.search("改为|改成|换成|改到|重排", own)
        ):
            route["explain_first"] = True
        if (
            not explicit
            and not route.get("local_only")
            and not (set(route["updates"]) - {"activity", "mood", "feeling", "when"})
        ):
            mentions = route.get("mentions", ())
            if (
                mentions
                and all(m.get("strength") == "weak" for m in mentions)
                or re.search(
                    r"是否|要不要|适不适合|有帮助吗|怎么评价|觉得|哪个更|你认为|(?:他|她|旁人|别人|同学|同事|舍友|室友|老师|朋友)们?(?:在|正|刚|打算)|我会.{0,9}吗|看到有人|听说|据说|考虑一下",
                    s,
                )
                or (len(mentions) > 1 and "还是" in s and not re.search("我还是|还是想|改成", s))
                or (mentions and not own.strip(",。;!?"))
            ):
                route["weak"] = True
                if not evidence.permits_plan():
                    route["listen_only"] = True
    return route


@dataclass(frozen=True)
class PlanEvidence:
    """Read-only reference into a completed local turn; no second copy of the plan."""

    source: str
    plan: dict
    inputs: dict
    first_day: str | None

    @classmethod
    def current(cls, ctx):
        for turn in reversed(ctx["turns"]):
            p = turn.get("plan")
            if (
                p
                and p.get("id") == ctx.get("current")
                and p.get("first")
                and not turn.get("outdated")
            ):
                params = next(
                    (x["params"] for x in turn["trace"] if x["tool"] == "plan_activity"), {}
                )
                return cls(turn["id"], p, params, ctx.get("_depends_from"))
        return None

    @staticmethod
    def dependency(ctx, day, facts, energy):
        if ctx["settings"]["mode"] == "off" or facts.get("skip_forecast"):
            return None
        if "day_review" in facts:
            return day
        return str(day_value(day) - timedelta(days=29 if energy else 1))

    @classmethod
    def expire(cls, ctx, day):
        current = cls.current(ctx)
        if current and (
            not current.first_day or not current.first_day <= day <= current.plan["day"]
        ):
            return
        if ctx.get("current"):
            for turn in ctx["turns"]:
                if (turn.get("plan") or {}).get("id") == ctx["current"]:
                    turn["outdated"] = True
            ctx["needs_review"] = ctx["current"]
            ctx["current"] = None

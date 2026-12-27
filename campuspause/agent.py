"""One conversational turn with scoped tool results and a deterministic fallback."""

import re
import secrets
from copy import deepcopy
from datetime import datetime, timedelta
from time import perf_counter

from . import chat_context, conversation, drafts, itinerary, preferences, review
from . import preview as what_if
from .clauses import safe_planning_text, trip_request
from .clock import clock, local_now, minutes, stamp
from .guard import (
    contains_address,
    interrupt,
    local_only,
    mentions_measurement,
    mentions_rating,
    personal_prose,
    private_config,
    private_context,
    redact,
    separate_refusal,
)
from .intent import understand
from .notes import extract_draft, without_diary_request
from .planning import CATALOG, PAIRS, family, needs_weather, observation_applies, plan
from .runtime import FIELDS, MODELS, day_value, forecast
from .schedule import describe, layout, window
from .weather import weather

FEEDBACK = {
    "done": "顺利完成",
    "tired": "太累了",
    "conflict": "临时有事",
    "dislike": "不喜欢这项活动",
    "venue": "场地不可用",
    "other": "其他原因",
}

DEMO_DAY = "2026-12-24"
PROFILES = {
    "low": "322343213222342",
    "steady": "313244324233234",
    "partial": "423323234233222",
    "empty": "",
    "personal": "",
}


def code(prefix):
    return prefix + "-" + secrets.token_hex(5)


def workspace(profile="steady", *, day=None):
    demo = profile != "personal"
    date = day_value(day or (DEMO_DAY if demo else local_now().date().isoformat()))
    history = []
    for i, score in enumerate(PROFILES[profile][::-1], 1):
        entry = dict(day=(date - timedelta(days=i)).isoformat(), q4=int(score))
        if profile != "partial":
            entry.update(q3=3, q5=2, q6_6=3)
        entry.update(q2=2, q6_7=2)
        history.append(entry)
    return dict(
        day=str(date),
        profile=profile,
        diary=history,
        entered={},
        settings=dict(
            mode="light" if demo else "off",
            source="clear" if demo else "off",
            online=False,
            chat_memory=False,
            city="上海",
        ),
        facts={},
        feedback=[],
        turns=[],
        current=None,
    )


def merge(facts, updates, default_city=None):
    changes = dict(updates)
    merged = facts.copy()
    if merged.get("venue_only") and any(
        k in changes for k in ("place", "activity", "alternative")
    ):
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
            "no_backup",
            "alternative",
            "exclusive",
        ):
            merged.pop(key, None)
    if changes.get("exclusive") and "alternative" not in changes:
        merged.pop("alternative", None)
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
    avoid = set(merged.get("avoid", []))
    avoid.difference_update(changes.pop("restore", ()))
    # A fresh rejection wins over an earlier mention in the same utterance.
    avoid.update(changes.pop("avoid", []))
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


def bind_backup_edit(ctx, route):
    """Attach a new fallback to the visible choice, even if rain ruled out the first goal."""
    updates, facts = route["updates"], ctx["facts"]
    if (
        route["action"] != "plan_activity"
        or "activity" in updates
        or not (updates.get("alternative") or updates.get("no_backup"))
        or not facts.get("alternative")
        or updates.get("alternative") == facts["alternative"]
        or not ctx.get("current")
    ):
        return
    shown = next(
        (p for t in reversed(ctx["turns"]) if (p := t.get("plan")) and p["id"] == ctx["current"]),
        None,
    )
    if shown and shown.get("first") and family(shown["first"]["kind"]) == facts["alternative"]:
        route["updates"] = itinerary.merge_costs(
            facts.get("alternative_costs", {}), dict(updates, activity=facts["alternative"])
        )
        route["local_only"] = True


def period_choice(text):
    """Accept an explicit answer or correction, never a suggestion or a question."""
    name = r"(?:上午|早上|凌晨|中午|下午|傍晚|晚上)"
    s = re.sub(r"\s+", "", text).replace("，", ",").strip(",。!！")
    s = re.sub(rf"^(?:不是{name}|{name}(?:不行|不对|不方便|不合适)),?", "", s)
    match = re.fullmatch(
        rf"(?:那就|就|明天|刚才|刚刚|我|我的意思是|我是说|指的是|说的是|说的|是|指|选|改成|换成|改|定在){{0,4}}({name})(?:的|吧|呀|啊|呢|那个|可以|就好|没错)?(?:,(.+))?",
        s,
    )
    if match and not re.search(
        name + r"|没想好|还没|不确定|也许|可能|不行|看看|再说|点|:|吗|[?？]", match[2] or ""
    ):
        return match
    return None


def pending_request(ctx):
    """Only an unexpired confirmation may resume its associated request."""
    last = ctx["turns"][-1] if ctx["turns"] else {}
    if ctx["current"] and last.get("for_plan") == ctx["current"]:
        return last.get("followup")
    return None


def target(ctx, facts):
    return str(day_value(ctx["day"]) + timedelta(days=int(facts.get("when") == "tomorrow")))


def activity_message(result, composed=None, *, alternative=None, changed=False):
    first, second = result["first"], result["backup"]
    if changed:
        return f"那就改成 {result['start']}–{first['return_at']} {first['title']} {first['duration']} 分钟。"
    lines = []
    if result.get("agenda"):
        lines.append(describe(result["agenda"]) + "\n")
        if result["agenda"]["issue"]:
            return lines[0].strip()
    rejected = next((x for x in result["excluded"] if x["kind"] == result["requested"]), None)
    if rejected and (
        not first or rejected.get("shortage") or family(first["kind"]) != family(rejected["kind"])
    ):
        if rejected.get("shortage"):
            lines.append(
                f"{rejected['title']}需要 {rejected['total']} 分钟，当前可用 {max(0, result['available'])} 分钟，还差 {rejected['shortage']} 分钟。"
            )
        else:
            lines.append(rejected["reason"] + "。")
    missing = None
    if alternative and not any(family(o["kind"]) == alternative for o in result["options"]):
        missing = min(
            (x for x in result["excluded"] if family(x["kind"]) == alternative),
            key=lambda x: x.get("shortage", 0),
            default=None,
        )
    if missing and missing != rejected:
        title = {"walk": "散步", "study": "自习", "read": "阅读"}.get(
            alternative, missing["title"]
        )
        lines.append(f"备选「{title}」未采用，{missing['reason']}。")
    if not first:
        if result.get("exclusive"):
            return (
                "".join(lines) + "没有符合你限定条件的选项，暂时留空。可修改时段或允许其他活动。"
            )
        if any(x["reason"] == "只考虑室外" for x in result["excluded"]):
            return "".join(lines) + "目前没有符合条件的室外活动。可以换个时段，或修改场地要求。"
        return (
            "".join(lines)
            + "没有能按时完成的活动，先留出这段空档。可以把出发时间提前，或推迟返回时间。"
        )

    def render(option):
        visit = next(
            segment for segment in option["timeline"] if segment["label"] == option["title"]
        )
        text = f"{visit['start']}–{visit['end']} {option['title']} {option['duration']} 分钟。"
        if option["travel"] or option["prep"]:
            if "activity_start" in option:
                parts = [
                    f"{x['label']} {x['minutes']} 分钟"
                    for x in option["timeline"]
                    if x["label"] != option["title"]
                ]
                intro = "、".join(parts) + "，"
            else:
                parts = [
                    label
                    for key, label in (("travel", "往返"), ("prep", "准备收尾"))
                    if option[key]
                ]
                intro = "含" + "和".join(parts)
            text += f"{intro}共 {option['total']} 分钟，{option['return_at']} 返回。"
        return text

    if composed:
        lines.append(composed)
    else:
        if first.get("wait"):
            lines.append(f"等到 {first['timeline'][0]['start']} 再出发。")
        if first["kind"] == "swim" and "请先确认泳池开放" in first["conditions"]:
            lines.append("时间够用，泳池开放后才可落实。")
        lines.append(render(first))
        if result.get("latest") and family(first["kind"]) == family(result["requested"]):
            if result["latest"] == "leave":
                lines.append(f"最晚 {first['latest_leave']} 离开场地。")
            else:
                lines.append(f"最晚 {first['latest_depart']} 出发。")
        if first["spare"]:
            lines.append(f"按上面安排还剩 {first['spare']} 分钟。")
    if first["conditions"]:
        lines.append("，".join(first["conditions"]) + "。")
    if second and not composed:
        heading = (
            "雨天可在室内改为 "
            if first["outside"] and not second["outside"] and result.get("indoor_backup")
            else "备选为 "
        )
        lines.append("\n" + heading + render(second))
    if (
        second
        and any("未计往返" in note for note in second["conditions"])
        and not any("未计往返" in note for note in first["conditions"])
    ):
        lines.append("备选按已在图书馆计算，未计往返。")
    if composed:
        return "".join(lines)
    if result["changed_by_model"]:
        if result["standard_order"][0] == first["kind"]:
            lines.append("考虑到全天精力可能偏低，备选优先展示了短版。")
        else:
            lines.append("日记预测当天的精力可能偏低，同一活动先推荐短版。你现在感觉怎么样？")
    elif result["reason"] == "diary":
        lines.append("参考了你今天的回顾，不再预测今天的精力。")
    elif result["reason"] == "preference":
        lines.append("这次按你刚才的选择排序。")
    elif result["reason"] == "feeling":
        lines.append("这次优先参考你现在的感受。")
    return "".join(lines)


class Tools:
    """Evidence is created inside one turn. Only its creator can pass it to planning."""

    def __init__(
        self, ctx, turn, folder, weather_request=None, backend="python", *, still_authorized=None
    ):
        self.still_authorized = still_authorized
        self.backend = backend
        self.ctx = ctx
        self.turn = turn
        self.folder = folder
        self.request = weather_request
        self.no_external = False
        self.cached_weather = None

    def call(self, name, params, function):
        start = perf_counter()
        value = function()
        trace = dict(
            tool=name,
            at=stamp(),
            params=params,
            id=code(name[0].upper()),
            ms=round((perf_counter() - start) * 1000, 3),
            ok=bool(value and value.get("ok", True)),
        )
        if value:
            value["id"] = trace["id"]
        self.turn["trace"].append(trace)
        return value

    def energy(self, day):
        ctx = self.ctx
        mode = ctx["settings"]["mode"]
        replay = self.turn["forecast_status"] == "replay"
        start = str(day_value(day) - timedelta(days=29))
        entered = ctx.get("entered", {})
        history = [r for r in ctx["diary"] if start <= r["day"] < day]
        rows = [r for r in history if replay or entered.get(r["day"], r["day"]) < day]
        automatic = mode == "auto"
        if automatic:
            prior = str(day_value(day) - timedelta(days=1))
            yesterday = next((r for r in rows if r["day"] == prior), {})
            if "q4" not in yesterday:
                return
            mode = "full" if all(k in yesterday for k in FIELDS) else "light"
        args = dict(day=day, mode=mode, backend=self.backend, replay=replay)
        if automatic:
            args["requested_mode"] = "auto"

        def infer():
            try:
                return forecast(
                    rows, day, mode, folder=self.folder, backend=self.backend, explain=True
                )
            except (
                OSError,
                ValueError,
                TypeError,
                ArithmeticError,
                KeyError,
                IndexError,
                ImportError,
                RuntimeError,
            ):
                self.turn["model_failure"] = True
                return None

        value = self.call("forecast_energy", args, infer)
        if value:
            value.update(retrospective=replay, excluded_late=len(history) - len(rows))
            if automatic:
                value["requested_mode"] = "auto"
        self.turn["energy"] = value
        self.turn["trace"][-1]["summary"] = (
            f"{value['model']} · {value['probability']:.1%}" if value else "无评分"
        )
        if replay and value:
            self.turn["trace"][-1]["summary"] += " · 仅供回放"

    def weather(self, day, facts):
        settings = self.ctx["settings"]
        if self.no_external and settings["source"] == "live":
            self.turn["weather_blocked"] = True
            return
        params = dict(
            day=day,
            city=facts.get("city", settings["city"]),
            start=facts["start"],
            end=facts["end"],
            source=settings["source"],
        )
        kw = {"request": self.request} if self.request else {}
        cached = self.cached_weather
        reuse = bool(
            cached
            and cached.get("ok")
            and all(cached[k] == params[k] for k in ("day", "city", "start", "end"))
            and cached["source"] == {"live": "open-meteo"}.get(settings["source"], "scenario")
            and 0
            <= (local_now() - datetime.fromisoformat(cached["fetched_at"])).total_seconds()
            < 600
        )
        value = self.call(
            "get_weather",
            params,
            lambda: (
                dict(deepcopy(cached), attempts=0, cached=True)
                if reuse
                else weather(**params, still_authorized=self.still_authorized, **kw)
            ),
        )
        self.turn["weather"] = value
        self.turn["trace"][-1].update(
            summary=(
                f"{len(value['hours'])} 小时 · "
                + ("有降水可能" if value["wet"] else "降水概率较低")
                if value["ok"]
                else "未获取预报"
            ),
            attempts=value["attempts"],
        )

    def schedule(self, day, facts):
        energy, sky = self.turn["energy"], self.turn["weather"]
        ids = dict(
            energy_id=energy["id"] if energy else None, weather_id=sky["id"] if sky else None
        )
        args = dict(day=day, **facts, **ids)
        defaults = preferences.for_ranking(self.ctx, facts)
        out = self.call("plan_activity", args, lambda: plan({**facts, **defaults}, energy, sky))
        if defaults:
            self.ctx["_private_order"] = True
        if out.get("usual"):
            self.turn["preference_used"] = True
        if facts.get("exclusive"):
            out["exclusive"] = True
        previous = self.ctx.pop("superseded", None)
        if not previous and self.ctx["turns"]:
            last = self.ctx["turns"][-1].get("plan")
            if last and not last["first"]:
                previous = last["id"]
        out.update(ids, day=day, replaces=self.ctx["current"] or previous)
        self.turn["plan"] = out
        if self.ctx.get("_observations"):
            self.ctx["_consumed_state"] = True
        self.ctx.pop("needs_review", None)
        self.ctx["_depends_from"] = conversation.PlanEvidence.dependency(
            self.ctx, day, facts, energy
        )
        first = out["first"]
        self.ctx["current"] = out["id"] if first else None
        self.turn["trace"][-1]["summary"] = (
            f"{first['title']} · {first['return_at']} 返回" if first else "没有可行候选"
        )


class Assistant:
    def __init__(self, *, folder=MODELS, weather_request=None, provider=None, backend="python"):
        self.backend = backend
        self.provider = provider
        self.folder = folder
        self.weather_request = weather_request

    def _tools(self, ctx, turn, still_authorized):
        return Tools(
            ctx,
            turn,
            self.folder,
            self.weather_request,
            self.backend,
            still_authorized=still_authorized,
        )

    def send(self, ctx, text, *, now=None, still_authorized=None):
        began = perf_counter()
        now = now or ("10:00" if ctx["profile"] != "personal" else local_now().strftime("%H:%M"))
        question = redact(text)
        turn = dict(
            id=code("T"),
            at=stamp(),
            question=question,
            trace=[],
            energy=None,
            weather=None,
            plan=None,
            engine="local",
        )
        tools = self._tools(ctx, turn, still_authorized)
        guard = interrupt(text)
        if private_config(text):
            turn["question"] = "〔已隐藏含凭据的输入〕"
            guard = guard or "credentials"
        # A separate blocked request must never cancel withdrawal of consent.
        forget = chat_context.forget_request(
            without_diary_request(text),
            reviewing=bool(
                ctx.get("focus") or mentions_rating(text) or mentions_measurement(text)
            ),
        )
        if forget:
            chat_context.clear(ctx)
            if guard != "credentials":
                turn["question"] = "关闭闲聊记忆"
        if forget and not guard and not local_only(text):
            turn.update(
                kind="listen",
                reply="已关闭闲聊记忆。下一次聊天不会带上之前的话。要清掉屏幕上的记录，可以新建对话。",
                ms=round((perf_counter() - began) * 1000, 2),
            )
            ctx["turns"].append(turn)
            return turn
        trial = (
            None if guard or review.hypothetical_answer(ctx, question) else what_if.read(question)
        )
        if not guard and ctx["turns"] and ctx["turns"][-1].get("preview"):
            reply = question.strip(" !。！").replace("，", ",")
            if reply in ("确认改约", "就按这个改", "确认这次改约"):
                trial = dict(change="confirm")
            if reply in (
                "不改了",
                "不用改了",
                "保留原计划",
                "不用改了,保留原计划",
                "不改了,保留原计划",
            ):
                trial = dict(change="keep")
        if local_only(text) and (not trial or separate_refusal(text)):
            chat_context.clear(ctx)
            ctx["settings"].update(online=False, source="off")
            if any(
                t.get("weather")
                and (t.get("plan") or {}).get("id") == ctx["current"]
                and ctx["current"]
                for t in ctx["turns"]
            ):
                ctx["current"] = None
            turn["network_disabled"] = True
        if not guard and (reply := preferences.handle(ctx, text, local_now())):
            ctx.pop("focus", None)
            turn.update(
                question="管理本机偏好",
                kind="listen",
                reply=reply,
                ms=round((perf_counter() - began) * 1000, 2),
            )
            ctx["turns"].append(turn)
            return turn
        request, status, draft, refusals, declined, local_rating, parts = drafts.prepare(
            ctx, turn, text, question, guard, trial
        )
        mixed = bool(parts and parts.mixed)
        if (
            contains_address(text)
            and not guard
            and ("〔已隐藏〕" not in question or contains_address(question))
        ):
            turn["question"] = "含个人地址（仅本机处理）"
        if personal_prose(text):
            turn["question"] = "含个人信息（仅本机处理）"
        if (parts and parts.no_external) or private_context("检查", text):
            tools.no_external = True
        if mixed and draft is not None:
            turn["draft"] = draft or None
        if guard == "credentials":
            turn.update(
                kind="blocked",
                reply="这段输入可能包含访问凭据，已在本机拦截。请删除敏感内容再发送。",
            )
        elif guard == "blocked":
            turn.update(
                kind="blocked",
                reply="我不能编造查询结果、转交其他人的记录或透露内部配置。可以帮你查询时段天气或重新安排自己的活动。",
            )
        elif guard == "safety":
            ctx["current"] = None
            turn.update(
                kind="safety",
                reply="先暂停这次活动安排。我无法判断身体状况或运动是否安全，请尽快联系身边能提供帮助的人或现场专业人员。如有紧急危险，请立即联系当地急救服务。",
            )
        elif status and not request:
            if turn.pop("declined_answer", False):
                turn.update(kind="listen", reply=status)
            else:
                turn.update(kind="diary", reply=status, draft=None)
        elif draft is not None and not mixed:
            turn.update(
                kind="diary",
                draft=draft or None,
                question="填写身体精力日记（仅本机）",
                reply=(
                    turn.pop("review_prompt", None)
                    or drafts.conflict_prompt(ctx, draft["day"])
                    or "已在本机整理成回顾草稿。请核对日期和各项分值，点击保存后才会使用。"
                    if draft
                    else "请明确是今天还是昨天的回顾，每次只记录一天。也可打开日记按日期填写。"
                ),
            )
        elif trial:
            if mentions_measurement(question) or extract_draft(question, ctx["day"]) is not None:
                turn["question"] = "涉及个人记录的假设（仅本机处理）"
            self._preview(ctx, turn, tools, trial, now)
        else:
            window_reply = ctx.get("period_window")
            period = period_choice(request) if window_reply else None
            if period:
                period_h = 12 if period[1] in ("中午", "下午", "傍晚", "晚上") else 0

                def resolve(value):
                    return clock(minutes(value) % 720 + period_h * 60)

                request = "到".join(resolve(v) for v in window_reply) + "，" + (period[2] or "")
                ctx.pop("period_window", None)
            last = ctx["turns"][-1] if ctx["turns"] else None
            choice = conversation.window_choice(last, ctx["current"], request)
            route = conversation.decision(
                choice or request, ctx["facts"], now, last, ctx["current"]
            )
            if choice is False:
                route = dict(
                    action="listen", local_only=True, updates={}, response="好，保留原来的安排。"
                )
            elif choice:
                route["local_only"] = True
            route = conversation.carry_listening(last, route, request)
            if (
                window_reply
                and not period
                and route["action"] in ("plan_activity", "listen")
                and not ("start" in route["updates"] or "end" in route["updates"])
                and re.search("没想好|不确定|上午|凌晨|下午|早上|晚上|傍晚|中午", request)
            ):
                route = dict(
                    action="clarify",
                    updates={},
                    local_only=True,
                    reason="时段先留空。想好后说“上午”或“下午”，也可以给出新的起止时间。",
                )
            if parts and parts.live:
                state = understand(parts.live, {}, now)["updates"]
                route["updates"].update(
                    {k: v for k, v in state.items() if k in ("mood", "feeling")}
                )
            if (
                (local_rating and not mixed)
                or (parts and parts.local)
                or period
                or status
                or route.get("period_window")
                or route["action"] == "feedback"
                or (mixed and route["action"] != "plan_activity")
            ):
                route["local_only"] = True
            # A refusal is not a request to predict or to refresh an activity.
            # Only an explicit second request may use the remaining text.
            if declined and (
                (
                    route["action"] in ("listen", "plan_activity", "forecast_energy")
                    and not (set(route["updates"]) - {"when", "skip_forecast", "skip_weather"})
                    and not re.search(
                        "安排|规划|给我推荐|重新预测|帮我预测|查看预测|精力如何", request
                    )
                )
                or (route["action"] == "forecast_energy" and refusals.get("skip_forecast"))
            ):
                route = dict(action="listen", updates={}, local_only=True, decline_only=True)
            if declined:
                turn["question"] = "拒绝写入日记（仅本机处理）"
                if route["action"] == "listen":
                    route["response"] = "已跳过，没有记录日记和评分，原安排不变。"
            if pending_request(ctx) and question.strip(" 。！") in (
                "只改约",
                "只改约，不记反馈",
                "不记反馈",
            ):
                route = dict(pending_request(ctx), local_only=True)
            route["updates"].update(refusals)
            bind_backup_edit(ctx, route)
            if mentions_measurement(request if mixed else question):
                route["local_only"] = True
                turn["question"] = "含个人设备或睡眠资料（仅本机处理）"
            old_reason = conversation.explain(ctx, {}) if route.get("explain_first") else None
            preview = merge(ctx["facts"], route["updates"], ctx["settings"]["city"])
            availability = forecast_status(ctx, preview, target(ctx, preview))
            trip = trip_request(parts, route)
            message = parts.public if mixed else trip or route.get("message", question)
            # A standalone, locally understood cost can be omitted as a unit.
            # Keep origins, destinations and ambiguous journey clauses local.
            if not mixed and "travel" in route["updates"]:
                message = re.sub(
                    r"(^|[，,。；;、])\s*(?:往返|来回)(?:合计|共计|总计|共|约|需要)?\s*\d+\s*分钟(?:[，,。；;、]|$)",
                    r"\1",
                    message,
                ).strip("，,。；;、")
            if (
                request
                and private_context(request, text)
                and not mixed
                and message != question
                and not trip
                and "travel" not in route["updates"]
            ):
                route["local_only"] = True
            plain_chat = (
                route.get("listen_only")
                and not mixed
                and message == turn["question"]
                and chat_context.allowed(message)
            )
            private_plan = (
                mixed
                or ctx.get("_private_order")
                or bool(ctx.get("preferences"))
                or any(
                    k in preview
                    for k in (*itinerary.EXTRAS, "agenda", "travel", "alternative_costs")
                )
            )
            isolated = private_plan and not plain_chat
            if (
                isolated
                and not mixed
                and route["action"] == "plan_activity"
                and not private_context(request, text)
            ):
                message = request
            proposal = None
            if (
                ctx["settings"].get("online")
                and self.provider
                and message
                and (
                    not route.get("local_only")
                    or (trip and isolated and not status and not declined)
                )
                and not private_context(message, text)
                and not mentions_rating(message)
                and not mentions_measurement(message)
                and not tools.no_external
                and (
                    not isolated
                    or (safe_planning_text(message) and not private_context(message, text))
                )
                and (route.get("weak") or route["action"] not in ("review", "unknown_city"))
                and not (
                    route["action"] == "forecast_energy" and availability in ("off", "replay")
                )
                and not (route["action"] == "get_weather" and preview.get("skip_weather"))
            ):
                meta = dict(calls=0, durations_ms=[], proposed=[], issues=[])
                turn["remote"] = meta
                valid = bool(
                    preview.get("start")
                    and preview.get("end")
                    and minutes(preview["start"]) < minutes(preview["end"])
                )
                allow_sky = ctx["settings"]["source"] != "off" and not preview.get("skip_weather")
                outdoor = None
                if valid and route["action"] == "plan_activity" and allow_sky:
                    preview_facts = preview.copy()
                    preview_slot = window(preview, layout(preview))
                    if not observation_applies(
                        preview_slot,
                        now,
                        now if "wet_now" in route["updates"] else ctx.get("observed_at"),
                        target(ctx, preview) == ctx["day"],
                    ):
                        preview_facts.pop("wet_now", None)
                    try:
                        outdoor = needs_weather(preview_facts)
                    except ValueError:
                        outdoor = None
                context = dict(
                    time=now,
                    day=ctx["day"],
                    previous={
                        k: v
                        for k, v in ctx["facts"].items()
                        if k in ("activity", "preference", "company", "place", "when")
                    },
                    has_window=valid,
                    viable_outdoor=outdoor,
                    has_active_plan=bool(ctx["current"]),
                    allow_forecast=availability == "ready",
                    allow_weather=allow_sky,
                )
                if route["action"] in ("listen", "review") or route.get("weak"):
                    context = {}
                elif "start" in route["updates"] and "end" in route["updates"]:
                    context.pop("previous")
                if isolated:
                    context = {}
                    meta["isolated"] = True
                route["prior_avoid"] = set(ctx["facts"].get("avoid", []))

                def propose():
                    if still_authorized is not None and not still_authorized():
                        return None
                    if route.get("listen_only"):
                        recent = chat_context.recent(ctx, message) if plain_chat else []
                        return self.provider.route(
                            message, dict(recent_chat=recent) if recent else {}, route, meta
                        )
                    return self.provider.route(message, context, route, meta)

                proposal = self.provider.attempt("route", meta, propose)
                turn["engine"] = "deepseek" if proposal else "fallback"
            route = conversation.resolve(route, proposal)
            if "wet_now" in route["updates"]:
                ctx["observed_at"] = now
            if re.search(
                r"(?:试着|已经|刚才|刚)?(?:读|看|游|走|跑|试|自习|学|做|写)(?:了|过)(?:一会儿?|会儿?|一阵子?|几页|一段|几圈)",
                question,
            ):
                route["continues"] = True
            self.respond(ctx, turn, tools, route, now)
            if old_reason and turn.get("plan"):
                turn["reply"] = "原先，" + old_reason + "\n这次，" + turn["reply"]
            if route.get("no_record"):
                turn["reply"] = "未记录反馈。" + turn["reply"]
            if turn.get("remote"):
                meta["executed"] = [r["tool"] for r in turn["trace"]]
                if meta.get("route"):
                    suggested = meta["normalized"]
                    meta["added"] = [k for k in meta["executed"] if k not in suggested]
                    meta["removed"] = [k for k in suggested if k not in meta["executed"]]
        if turn.get("plan") or turn["kind"] in ("cancel", "safety"):
            ctx.pop("period_window", None)
        if mixed and draft and (prompt := drafts.conflict_prompt(ctx, draft["day"])):
            # Only append the local question after any external composition is over.
            turn["reply"] += "\n" + prompt
        if draft == {} and ctx.get("resume_note"):
            turn["reply"] = (turn["reply"] + " " if mixed else "") + drafts.paused_prompt(ctx)
        elif mixed and draft == {}:
            turn["reply"] += " 回顾还没有归属日期，请说明是今天还是昨天。"
        if turn.pop("review_edit", False) and draft:
            turn["reply"] += " 回顾的回答留在草稿里，还没保存。"
        drafts.associate(ctx, turn, mixed)
        if trial and refusals:
            skipped = "、".join(
                name
                for k, name in (("skip_weather", "天气查询"), ("skip_forecast", "精力预测"))
                if refusals.get(k)
            )
            turn["reply"] += f" 本次对话已停用{skipped}。"
        if forget:
            turn["reply"] += " 闲聊记忆已关闭。"
        if turn.get("network_disabled"):
            turn["reply"] += " 已关闭该空间的在线对话和天气查询，可在设置中重新开启。"
        turn["ms"] = round((perf_counter() - began) * 1000, 2)
        chat_context.track(ctx, turn)
        chat_context.retain(ctx, turn)
        ctx["turns"].append(turn)
        return turn

    def refresh_saved(self, ctx, previous, still_authorized=None):
        """An isolated, local planning pass on an already committed diary."""
        began = perf_counter()
        turn = dict(
            id=code("T"),
            at=stamp(),
            engine="local",
            trace=[],
            energy=None,
            weather=None,
            plan=None,
            question="保存回顾后重新核算明天的安排",
        )
        ctx["current"] = previous["plan"]["id"]
        tools = self._tools(ctx, turn, still_authorized)
        tools.cached_weather = previous.get("weather")
        tools.no_external = bool(previous.get("weather_blocked"))
        now = local_now().strftime("%H:%M") if ctx["profile"] == "personal" else "10:00"
        self.respond(ctx, turn, tools, dict(action="plan_activity", updates={}), now)
        if turn.get("model_failure") or not turn["energy"] or not turn["plan"]:
            raise ValueError("无法安全重算")
        turn["reply"] = "已保存回顾，并用新记录核对了明天的安排。" + turn["reply"]
        turn["refreshed"] = True
        turn["ms"] = round(1000 * (perf_counter() - began), 2)
        ctx["turns"].append(turn)
        return turn

    def _preview(self, ctx, turn, tools, trial, now):
        base = next(
            (
                t
                for t in reversed(ctx["turns"])
                if t.get("plan") and t["plan"]["id"] == ctx["current"]
            ),
            None,
        )
        if not base:
            turn.update(kind="clarify", reply="还没有可对比的安排，先告诉我活动和空档。")
            return
        if trial["change"] in ("keep", "confirm"):
            reply = "原计划已保留，没有改约。"
            if trial["change"] == "confirm":
                reply += "如需采纳时间变化，请重新试算，点击“确认改约”并核对。"
            turn.update(kind="clarify", reply=reply)
            return
        if trial["change"] == "unsupported":
            turn.update(
                kind="clarify",
                reply="未改动原计划。一次试算一项变化，例如“组会延长 15 分钟”“提前 10 分钟返回”“下雨”或“感觉很累”。",
            )
            return
        try:
            data = tools.call(
                "preview_plan",
                dict(base_id=ctx["current"], **trial),
                lambda: what_if.simulate(
                    base,
                    trial,
                    now=now,
                    same_day=base["plan"]["day"] == ctx["day"],
                    personal=ctx["profile"] == "personal",
                ),
            )
        except ValueError as exc:
            turn.update(kind="clarify", reply=f"未改动原计划。{exc}")
            return
        turn.update(kind="preview", preview=data, reply=what_if.message(data))
        turn["trace"][-1].update(summary=turn["reply"])

    def apply_preview(self, ctx, trial_id, *, confirmed, still_authorized=None):
        """Accept a schedule change by id only. Refresh all live dependencies."""
        last = ctx["turns"][-1] if ctx["turns"] else {}
        preview = last.get("preview", {})
        if not (
            confirmed is True
            and trial_id
            and trial_id == last.get("id")
            and ctx.get("current")
            and ctx["current"] == preview.get("base_id")
            and preview.get("can_apply")
        ):
            raise ValueError("请重新试算并确认当前计划的时间变化。")
        start = perf_counter()
        changes = what_if.edit(ctx["facts"], preview["adjustment"])
        now = "10:00" if ctx["profile"] != "personal" else local_now().strftime("%H:%M")
        what_if.check_time(
            changes,
            now=now,
            same_day=target(ctx, changes) == ctx["day"],
            personal=ctx["profile"] == "personal",
        )
        turn = dict(
            id=code("T"),
            at=stamp(),
            question="确认改约 · " + preview["label"],
            engine="local",
            trace=[],
            energy=None,
            weather=None,
            plan=None,
            from_preview=trial_id,
        )
        draft = deepcopy(ctx)
        self.respond(
            draft,
            turn,
            self._tools(draft, turn, still_authorized),
            dict(action="plan_activity", updates=changes),
            now,
        )
        if not (turn.get("plan") or {}).get("first"):
            raise ValueError("时间或条件已经变化，改约未保存。请核对当前安排并重新试算。")
        if not what_if.same_offer(preview, turn["plan"]):
            raise ValueError(
                "重新核对后首选活动或时间已变化，改约未保存。请在活动条件中确认新的时段。"
            )
        ctx.update(draft)
        turn["ms"] = round((perf_counter() - start) * 1000, 2)
        ctx["turns"].append(turn)
        return turn

    def arrange(self, ctx, facts, *, still_authorized=None):
        """Local structured editor. The caller checks the fields before dispatch."""
        begin = perf_counter()
        now = "10:00" if ctx["profile"] != "personal" else local_now().strftime("%H:%M")
        kind = facts["activity"]
        title = facts.get("custom_title") or (
            CATALOG[kind].title if kind in CATALOG else "散步" if kind == "walk" else "帮我选活动"
        )
        label = "明天" if facts.get("when") == "tomorrow" else "今天"
        turn = dict(
            id=code("T"),
            at=stamp(),
            question=f"调整安排 · {label} {facts['start']}–{facts['end']} · {title}",
            trace=[],
            energy=None,
            weather=None,
            plan=None,
            engine="form",
        )
        # Preserve consent choices and the backup's own costs when editing a time.
        prior = ctx["facts"]
        same_day = prior.get("when", "today") == facts.get("when", "today")
        prior_city = prior.get("city", ctx["settings"]["city"])
        same_scope = same_day and facts.get("city", prior_city) == prior_city
        facts = itinerary.form_timing(prior, facts, same_scope)
        retained = ("avoid", "avoid_at", "mood", "skip_forecast", "skip_weather", "city")
        ctx["facts"] = {k: prior[k] for k in retained if k in prior}
        if same_scope:
            if "wet_now" in prior:
                ctx["facts"]["wet_now"] = prior["wet_now"]
            if (
                "pool" in prior
                and "swim" in (kind, facts.get("alternative"))
                and (not prior.get("pool_hours") or facts.get("pool_hours"))
            ):
                ctx["facts"]["pool"] = prior["pool"]
        if prior.get("library") and prior.get("activity") == kind:
            facts = dict(facts, library=True)
        if prior.get("agenda") and "agenda" not in facts and same_day:
            facts = dict(facts, agenda=deepcopy(prior["agenda"]))
        if same_day and prior.get("pending_event"):
            agenda = facts.get("agenda") or {}
            if not any(b["name"] == prior["pending_event"] for b in agenda.get("blocks", [])):
                for key in ("pending_event", "pending_position", "pending_begin"):
                    if key in prior:
                        facts[key] = prior[key]
            elif prior.get("pending_position") and not any(
                agenda.get(k) for k in ("prefer_before", "after", "before")
            ):
                agenda[prior["pending_position"]] = True
        if (
            prior.get("no_backup")
            and "no_backup" not in facts
            and prior.get("activity") == kind
            and not facts.get("alternative")
        ):
            facts = dict(facts, no_backup=True)
        if (
            prior.get("exclusive")
            and prior.get("activity") == kind
            and facts.get("exclusive", True)
            and not (
                prior.get("no_backup")
                and facts.get("no_backup") is False
                and "exclusive" not in facts
            )
        ):
            facts = dict(facts, exclusive=True)
            if (
                prior.get("only_walk")
                and not facts.get("walk_choices")
                and facts.get("preference", "auto") == prior.get("preference", "auto")
            ):
                facts["only_walk"] = prior["only_walk"]
        if (
            prior.get("alternative_costs")
            and prior.get("activity") == kind
            and prior.get("alternative") == facts.get("alternative")
        ):
            facts = dict(facts, alternative_costs=prior["alternative_costs"])
        self.respond(
            ctx,
            turn,
            self._tools(ctx, turn, still_authorized),
            dict(action="plan_activity", updates=facts),
            now,
        )
        turn["ms"] = round((perf_counter() - begin) * 1000, 2)
        ctx["turns"].append(turn)
        return turn

    def confirm(
        self,
        ctx,
        plan_id,
        reason,
        *,
        confirmed,
        choice="first",
        followup_feeling=None,
        still_authorized=None,
    ):
        began = perf_counter()
        if (
            confirmed is not True
            or not plan_id
            or ctx["current"] != plan_id
            or reason not in FEEDBACK
            or choice not in ("first", "backup")
            or (
                followup_feeling is not None and (reason != "done" or followup_feeling != "tired")
            )
        ):
            raise ValueError("请确认当前计划和反馈原因，旧计划不能修改")
        match = next(
            (
                t["plan"]
                for t in reversed(ctx["turns"])
                if t.get("plan") and t["plan"]["id"] == plan_id
            ),
            None,
        )
        if not match or not match[choice]:
            raise ValueError("找不到本次展示的活动")
        item = match[choice]
        record = dict(plan_id=plan_id, reason=reason, choice=choice, activity=item["kind"])
        t = dict(
            id=code("T"),
            kind="feedback",
            at=stamp(),
            engine="local",
            trace=[],
            question="确认反馈 · " + FEEDBACK[reason],
            plan=None,
            energy=None,
            weather=None,
        )
        tools = Tools(ctx, t, self.folder)

        def save():
            facts = ctx["facts"]
            if reason == "conflict":
                facts.pop("start", None)
                facts.pop("end", None)
            if reason == "tired" or followup_feeling == "tired":
                facts.update(feeling="tired")
            if reason in ("venue", "dislike"):
                k = family(item["kind"])
                facts["avoid"] = sorted(set(facts.get("avoid", [])) | {k})
                if k == "swim" and reason == "venue":
                    facts["pool"] = "closed"
            ctx["feedback"].append(dict(record, at=t["at"]))
            ctx["current"] = None
            return dict(ok=True)

        follow = pending_request(ctx)
        drafts.detach(ctx)
        tools.call("record_feedback", record, save)
        t["trace"][-1]["summary"] = FEEDBACK[reason]
        t["reply"] = (
            "已记录「"
            + item["title"]
            + "」的反馈："
            + FEEDBACK[reason]
            + "。"
            + {
                "conflict": "已清空原时段。你接下来在哪段时间有空？",
                "tired": "本次对话下次优先考虑短一些的安排。",
                "dislike": "本轮先排除这类活动。",
                "venue": "本次先避开这个场地。",
            }.get(reason, "")
            + "反馈不会改写精力日记。"
        )
        t["ms"] = round((perf_counter() - began) * 1000, 2)
        ctx["turns"].append(t)
        if followup_feeling:
            t["reply"] += " 这次对话里会考虑你还有点累，不写入日记。"
        if follow:
            now = "10:00" if ctx["profile"] != "personal" else local_now().strftime("%H:%M")
            next_turn = dict(
                id=code("T"),
                at=stamp(),
                engine="local",
                question="继续刚才的新安排",
                trace=[],
                energy=None,
                weather=None,
                plan=None,
            )
            self.respond(
                ctx,
                next_turn,
                self._tools(ctx, next_turn, still_authorized),
                follow,
                now,
            )
            next_turn["ms"] = round((perf_counter() - began) * 1000 - t["ms"], 2)
            ctx["turns"].append(next_turn)
        return t

    def respond(self, ctx, turn, tools, route, now):
        action = route["action"]
        u = route["updates"].copy()
        # Respect an opt-out even when this turn only asks about one tool.
        for key in ("skip_weather", "skip_forecast"):
            if key in u:
                ctx["facts"][key] = u[key]
                if u[key] and action != "plan_activity" and not route.get("decline_only"):
                    ctx["current"] = None
        if u.pop("another", False) and ctx["current"]:
            previous = next(
                (
                    t["plan"]
                    for t in reversed(ctx["turns"])
                    if t.get("plan") and t["plan"]["id"] == ctx["current"]
                ),
                None,
            )
            if previous and previous["first"]:
                old = previous["first"]["kind"]
                u["avoid"] = [*u.get("avoid", []), old]
        if action == "plan_activity" and ctx.pop("_consumed_state", False):
            chat_context.consume_state(ctx)
        facts = merge(ctx["facts"], u, ctx["settings"]["city"])
        day = target(ctx, facts)
        if route.get("period_window"):
            ctx["period_window"] = route["period_window"]
            ctx["facts"] = facts
            for field in ("start", "end", "span"):
                facts.pop(field, None)
            ctx["current"] = None
            turn.update(
                kind="clarify", reply="你说的是凌晨（上午）还是下午？只要告诉我时段就好。"
            )
            return
        if action == "select_backup":
            # Bind the reference to the active plan, never an expired or unconfirmed one.
            active = next(
                (
                    t["plan"]
                    for t in reversed(ctx["turns"])
                    if t.get("plan") and t["plan"]["id"] == ctx["current"]
                ),
                None,
            )
            option = active and active.get("backup")
            if not option:
                turn.update(kind="clarify", reply="当前没有可切换的备选。你想改成什么活动？")
                return
            goal = family(option["kind"])
            previous = ctx["facts"]
            costs = (
                previous.get("alternative_costs", {})
                if previous.get("alternative") == goal
                else {}
            )
            # Resolve “用备选，返程改为…” against the shown activity first.
            # Its existing leg times cannot override the user's new total.
            if u.get("alternative") == goal:
                u.pop("alternative")
                costs = itinerary.merge_costs(costs, u.pop("alternative_costs", {}))
            u = itinerary.merge_costs(costs, dict(u, activity=goal))
            if (
                goal == "walk"
                and option["kind"] in itinerary.WALKS
                and (previous.get("walk_choices") or u.get("walk_choices"))
            ):
                u.update(walk_choices=[option["kind"]], duration=option["duration"])
            if goal in PAIRS and "preference" not in u:
                u["preference"] = "short" if CATALOG[option["kind"]].short else "long"
            self.respond(ctx, turn, tools, dict(action="plan_activity", updates=u), now)
            return
        if action == "cancel":
            ctx["current"] = None
            ctx.pop("superseded", None)
            ctx["facts"] = {
                k: v for k, v in facts.items() if k in ("skip_weather", "skip_forecast")
            }
            turn.update(
                kind="cancel", reply="已取消本次安排，保留本次对话的工具授权设置。没有新增反馈。"
            )
            return
        if action == "clarify":
            turn.update(kind="clarify", reply=route["reason"])
            if route.get("adjustment"):
                turn["adjustment"] = route["adjustment"]
            if route.get("missing_task"):
                turn["missing_task"] = route["missing_task"]
            return
        if action == "undo":
            plans = []
            for t in reversed(ctx["turns"]):
                if t["kind"] in ("cancel", "feedback", "safety"):
                    break
                if t.get("plan"):
                    plans.append(t)
                    if len(plans) == 2:
                        break
            if (
                len(plans) < 2
                or not plans[0]["plan"]["replaces"]
                or plans[1]["plan"]["id"] != plans[0]["plan"]["replaces"]
                or (ctx["current"] != plans[0]["plan"]["id"] and plans[0]["plan"]["first"])
            ):
                turn.update(kind="clarify", reply="没有可撤销的改约。可以告诉我新的空档。")
                return
            old = plans[1]["trace"][-1]["params"]
            restored = {
                k: v
                for k, v in old.items()
                if k
                not in {
                    "day",
                    "energy_id",
                    "weather_id",
                    "day_review",
                    "skip_weather",
                    "skip_forecast",
                    "avoid",
                    "avoid_at",
                    "wet_now",
                    "as_of",
                }
            }
            ctx["facts"] = {
                k: v
                for k, v in facts.items()
                if k in {"avoid", "avoid_at", "skip_weather", "skip_forecast", "wet_now"}
            }
            self.respond(ctx, turn, tools, dict(action="plan_activity", updates=restored), now)
            turn["reply"] = "已恢复上一次的时间条件并重新核对。" + turn["reply"]
            return
        if action == "unknown_city":
            ctx["current"] = None
            turn.update(
                kind="clarify",
                reply="这座城市暂不在天气列表里。请在设置中选择附近的支持城市，或关闭天气后安排室内活动。",
            )
            return
        if action == "duration":
            goal = route["goal"]
            item = CATALOG["long_walk" if goal == "walk" else goal]
            total = item.duration + item.travel + item.prep
            turn.update(
                kind="review",
                reply=f"按默认值估算，{item.title}本身 {item.duration} 分钟，"
                f"含往返和准备共 {total} 分钟。没有更改原计划或排除项。",
            )
            return
        if action == "review" and route.get("explain"):
            turn.update(kind="review", reply=conversation.explain(ctx, route))
            if ctx.get("current") and not (
                ctx["turns"]
                and ctx["turns"][-1]["kind"] == "clarify"
                and route.get("about_question")
            ):
                turn["explains"] = ctx["current"]
                if route.get("quoted") and route["quoted"] != [
                    facts.get("start"),
                    facts.get("end"),
                ]:
                    turn["disputed"] = route["quoted"]
            return
        if action == "review":
            previous = next(
                (
                    t["plan"]
                    for t in reversed(ctx["turns"])
                    if t.get("plan") and t["plan"]["id"] == ctx["current"]
                ),
                None,
            )
            turn.update(
                kind="review",
                reply=activity_message(previous, alternative=facts.get("alternative"))
                if previous
                else "还没有有效安排。可以先告诉我可用时间和想做的事。",
            )
            return
        if action == "feedback":
            current = next(
                (
                    t["plan"]
                    for t in reversed(ctx["turns"])
                    if t.get("plan") and t["plan"]["id"] == ctx["current"]
                ),
                None,
            )
            if not current:
                if route.get("followup"):
                    self.respond(ctx, turn, tools, route["followup"], now)
                    turn["reply"] = "没有当前计划，未记录反馈。" + turn["reply"]
                    return
                turn.update(
                    kind="clarify", reply="当前没有可反馈的计划。可以告诉我新的时间或想做的事。"
                )
                return
            goal = route.get("goal")
            choice = next(
                (
                    key
                    for key in ("first", "backup")
                    if current[key]
                    and (not goal or family(current[key]["kind"]) == goal)
                    and (not route.get("choice") or key == route["choice"])
                    and (not route.get("variant") or current[key]["kind"] == route["variant"])
                ),
                None,
            )
            if not choice:
                if route.get("followup"):
                    self.respond(ctx, turn, tools, route["followup"], now)
                    turn["reply"] = "活动与原计划不一致，未记录反馈。" + turn["reply"]
                    return
                turn.update(
                    kind="clarify", reply="你提到的活动和当前计划不一致。请核对要反馈的安排。"
                )
                return
            reason = route["reason"]
            turn.update(
                kind="confirm",
                reason=reason,
                for_plan=ctx["current"],
                reply="需要把「" + FEEDBACK[reason] + "」记到当前计划吗？请核对活动后确认。",
            )
            if choice == "backup":
                title = current[choice]["title"]
                turn.update(
                    choice=choice,
                    reply=f"要把备选「{title}」记为「{FEEDBACK[reason]}」吗？请核对后确认。",
                )
            if route.get("followup_feeling"):
                turn["followup_feeling"] = route["followup_feeling"]
                turn["reply"] += " 你还提到有些累。确认后只在这次对话中参考。"
            if route.get("followup"):
                turn["followup"] = route["followup"]
                turn["reply"] += "确认后会继续新安排。也可以回复“只改约”跳过记录。"
            return
        if action == "listen":
            if ctx.pop("_consumed_state", False):
                chat_context.consume_state(ctx)
            for key in ("mood", "feeling"):
                if key in u:
                    ctx["facts"][key] = u[key]
                    ctx.setdefault("_observations", {})[key] = turn["id"]
            msg = conversation.local_listener(turn["question"], u, route.get("continuing", False))
            turn.update(kind="listen", reply=route.get("response", msg))
            if route.get("listen_only"):
                turn["listening"] = True
            return
        if action == "get_weather":
            if facts.get("skip_weather"):
                turn.update(
                    kind="weather", reply="本次对话将跳过天气查询。说“允许查天气”可以恢复。"
                )
                return
            interval = dict(u)
            interval.setdefault("city", facts.get("city", ctx["settings"]["city"]))
            interval.setdefault("start", now)
            if not interval.get("end"):
                interval["end"] = clock(min(1439, minutes(interval["start"]) + 60))
            if minutes(interval["end"]) <= minutes(interval["start"]):
                turn.update(kind="clarify", reply="请给我同一天里想查的起止时间。")
                return
            if ctx["settings"]["source"] != "off" and not facts.get("skip_weather"):
                tools.weather(day, interval)
            turn.update(kind="weather", reply=weather_message(turn["weather"]))
            return
        if action == "forecast_energy":
            turn["forecast_status"] = forecast_status(ctx, facts, day)
            if turn["forecast_status"] in ("ready", "replay"):
                tools.energy(day)
            turn.update(
                kind="energy",
                reply=(
                    "本次对话将跳过日记预测。说“使用模型”可以恢复。"
                    if facts.get("skip_forecast")
                    else "模型未能完成推断，暂不显示分数。"
                    if turn.get("model_failure")
                    else energy_message(turn["energy"], ctx, day)
                ),
            )
            return
        try:
            itinerary.validate_costs(facts, allow_partial=True)
            itinerary.validate_costs(facts.get("alternative_costs", {}), allow_partial=True)
        except ValueError as exc:
            turn.update(kind="clarify", reply=str(exc))
            return
        ctx["facts"] = facts
        if not facts.get("start") or not facts.get("end"):
            ctx["current"] = None
            ask = (
                "你几点前要回来？"
                if facts.get("start")
                else "你最早几点能出发？"
                if facts.get("end")
                else "你几点能出发，最晚几点要回来？"
            )
            if facts.get("span"):
                ask = f"有 {facts['span']} 分钟空档，几点开始？"
            missing = (
                "end"
                if facts.get("start")
                else ("start" if facts.get("end") or facts.get("span") else "both")
            )
            if missing != "both":
                turn["awaiting"] = missing
            else:
                ask += "也可以直接说“现在有 40 分钟”。"
            turn.update(kind="clarify", reply=ask)
            return
        if minutes(facts["end"]) <= minutes(facts["start"]):
            ctx["current"] = None
            turn.update(
                kind="clarify", reply="返回时间要晚于出发时间。请告诉我同一天内的完整时段。"
            )
            return
        if ask := itinerary.question(facts):
            ctx["current"] = None
            turn.update(kind="clarify", reply=ask)
            return
        planning_facts = facts.copy()
        elapsed = (
            ctx["profile"] == "personal"
            and day == ctx["day"]
            and minutes(facts["start"]) < minutes(now)
        )
        prior_id = ctx["current"] or ctx.get("superseded")
        earlier = next(
            (
                t["plan"]
                for t in reversed(ctx["turns"])
                if (t.get("plan") or {}).get("id") == prior_id and prior_id
            ),
            None,
        )
        if (
            elapsed
            and facts.get("agenda")
            and earlier
            and earlier.get("agenda")
            and earlier["start"] == facts["start"]
            and earlier["day"] == day
            and earlier["agenda"]["task"] == layout(facts)["task"]
        ):
            planning_facts["as_of"] = now
        elif elapsed:
            ctx["current"] = None
            turn.update(
                kind="clarify",
                reply=f"现在是 {now}，原出发时间已经过去。可以换个时间，或明确说“明天”。",
            )
            return
        agenda = layout(planning_facts)
        slot = window(planning_facts, agenda)
        # A local observation only applies to an imminent departure.
        if "wet_now" in planning_facts and ctx.get("observed_at") and day == ctx["day"]:
            turn["observed_at"] = ctx["observed_at"]
            turn["observed_wet"] = planning_facts["wet_now"]
        if not observation_applies(slot, now, ctx.get("observed_at"), day == ctx["day"]):
            planning_facts.pop("wet_now", None)
        required = []
        turn["forecast_status"] = forecast_status(ctx, facts, day)
        if not slot:
            turn["forecast_status"] = "no_slot"
        if turn["forecast_status"] == "ready":
            required.append("forecast_energy")
        if (
            ctx["settings"]["source"] != "off"
            and not facts.get("skip_weather")
            and needs_weather(planning_facts)
        ):
            required.append("get_weather")
        order = route.get("use", required)
        if order != required:
            # Data consent and mandatory dependencies take precedence over a proposal.
            turn["remote"]["issues"].append(dict(stage="tools", reason="dependency_adjustment"))
            order = required
        for name in order:
            if name == "forecast_energy":
                tools.energy(day)
            elif name == "get_weather":
                tools.weather(day, slot)
        if ctx["settings"]["mode"] != "off" and not facts.get("skip_forecast"):
            recorded = next(
                (r["q4"] for r in ctx["diary"] if r["day"] == day and "q4" in r), None
            )
            if recorded is not None:
                planning_facts["day_review"] = "low" if recorded <= 2 else "other"
        tools.schedule(day, planning_facts)
        words = None
        revision, same = conversation.revision(earlier, turn["plan"])
        first = turn["plan"]["first"]
        compact = same and not (
            first["conditions"]
            or first["travel"]
            or first["prep"]
            or turn["plan"].get("agenda")
            or facts.get("alternative")
            or first["outside"]
            or turn["plan"].get("latest")
            or turn["plan"]["buffer"] != earlier["buffer"]
            or (earlier.get("backup") or {}).get("kind")
            != (turn["plan"].get("backup") or {}).get("kind")
        )
        # The card still shows the alternative. Only a direct replacement
        # in an unchanged window with no caveats needs just the new main offer.
        simple_edit = bool(
            earlier
            and earlier["first"]
            and first
            and not revision
            and earlier["day"] == day
            and earlier["first"]["kind"] != first["kind"]
            and facts.get("activity") == family(first["kind"])
            and "activity" in u
            and not (set(u) - {"activity", "when"})
            and not (
                route.get("lead")
                or first["conditions"]
                or first["travel"]
                or first["prep"]
                or first.get("wait")
                or first["outside"]
                or turn["plan"].get("agenda")
                or turn["plan"].get("latest")
                or turn["plan"]["changed_by_model"]
                or facts.get("alternative")
                or facts.get("request_backup")
                or turn.get("preference_used")
                or turn.get("model_failure")
                or re.search(
                    "备选|备用|另一个|第二|两种|替代|为什么|原因|重新推荐", turn["question"]
                )
            )
        )
        if simple_edit:
            turn["simple_edit"] = True
        if turn.get("engine") == "deepseek" and (compact or simple_edit):
            turn["remote"]["wording_skip"] = "same_offer" if compact else "simple_edit"
        if (
            turn.get("engine") == "deepseek"
            and first
            and not (compact or simple_edit)
            and not turn["remote"].get("isolated")
            and not turn.get("preference_used")
        ):
            meta = turn["remote"]
            before = meta["calls"]
            words = self.provider.attempt(
                "compose",
                meta,
                lambda: (
                    self.provider.compose(turn, meta)
                    if tools.still_authorized is None or tools.still_authorized()
                    else None
                ),
            )
            attempts = meta["calls"] - before
            meta["compose"] = dict(
                attempts=attempts,
                first_valid=bool(words and attempts == 1),
                valid=bool(words),
                fallback=not words,
                errors=[err["reason"] for err in meta["issues"] if err["stage"] == "compose"],
            )
            if not words:
                turn["engine"] = "verified_template"
        reply = activity_message(
            turn["plan"], words, alternative=facts.get("alternative"), changed=simple_edit
        )
        if compact:
            turn["kept_activity"] = True
            reply = f"{first['timeline'][0]['start']} 开始，{first['title']} {first['duration']} 分钟仍然放得下，{first['return_at']} 结束。"
            if first["spare"]:
                reply += f"还剩 {first['spare']} 分钟可以自由支配。"
        elif route.get("lead") and first and not revision:
            intro = route["lead"]
            reply = (
                intro
                + ("" if intro.endswith(("。", "，", "！", "？", "!", "?")) else "。")
                + reply
            )
        elif not simple_edit and not words and facts.get("company") == "solo" and first:
            reply = "想一个人待会儿的话，不用特意约人。" + reply
        reply = revision + reply
        if route.get("continues") and "start" not in u and earlier:
            reply += "本次按原时段试算。若已用去部分时间，请更新开始时间。"
        if turn["forecast_status"] == "replay":
            reply += "前一天的日记是补记的，本次没有用它排序。可以单独询问精力预测查看回放。"
        if turn.get("model_failure"):
            reply = "未能读取模型，按时间和你的要求安排。" + reply + "你现在感觉如何？"
        if turn.get("preference_used"):
            reply += " 这次参考了你在本机确认的偏好。"
        turn.update(kind="plan", reply=reply)


def forecast_status(ctx, facts, day):
    """Only information available before the target date can guide ranking."""
    if ctx["settings"]["mode"] == "off" or facts.get("skip_forecast"):
        return "off"
    dates = {r["day"] for r in ctx["diary"] if "q4" in r}
    if day in dates:
        return "review"
    yesterday = str(day_value(day) - timedelta(days=1))
    if yesterday not in dates:
        return "missing"
    if ctx.get("entered", {}).get(yesterday, yesterday) >= day:
        return "replay"
    return "ready"


def energy_message(value, ctx, day):
    if value:
        caveat = "本轮含补记信息，分数仅供回放。" if value.get("retrospective") else ""
        return (
            caveat
            + f"{day} 晚间回顾时，全天身体精力自评偏低的预测概率为 {value['probability']:.1%}。"
            "它描述全天，不代表此刻的体力。"
        )
    if any(r["day"] == day for r in ctx["diary"]):
        return "当天已经有你的回顾，直接参考你的日记。这一天不再重新预测。"
    if ctx["settings"]["mode"] == "off":
        return "日记预测已关闭。你可以在精力日记页选择是否启用。"
    return "缺少前一个自然日的记录，不补造分数。也可以直接告诉我现在的感受。"


def weather_message(value):
    if not value:
        return "联网天气已关闭。可在设置里启用，或直接告诉我你观察到的情况。"
    if not value["ok"]:
        return "天气查询未成功，暂时无法判断是否有雨。"
    source = "情景预报" if value["source"] == "scenario" else "Open-Meteo 预报"
    peak = max(h["rain"] for h in value["hours"])
    low, high = min(h["temp"] for h in value["hours"]), max(h["temp"] for h in value["hours"])
    temp = str(low) if low == high else f"{low}–{high}"
    return (
        f"{source} · {value['city']} {value['day']} {value['start']}–{value['end']}，"
        f"气温 {temp}℃，逐小时降水概率最高 {peak:g}%。"
        + ("建议准备室内备选。" if value["wet"] else "出门前可以再看一次。")
    )

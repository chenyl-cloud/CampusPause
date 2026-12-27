"""Session isolation and application commands for the local browser interface."""

from copy import deepcopy
from datetime import timedelta
from threading import RLock
from time import monotonic
import re

from . import chat_context, drafts, itinerary, preferences
from .conversation import PlanEvidence
from .agent import FEEDBACK, Assistant, code, workspace
from .clock import clock, local_now, minutes
from .guard import interrupt, redact
from .planning import ACTIVITIES, family
from .runtime import day_value, validate_diary
from .schedule import validate as validate_agenda
from .storage import Records
from .weather import CITIES

EXAMPLES = {
    "agenda": (
        "low",
        "off",
        "clear",
        "17 点下课，先写 30 分钟报告。17:40 到 18:00 组会，散会后想走走，下雨就看书。18:40 前回来，留 10 分钟。",
    ),
    "pool": (
        "low",
        "light",
        "clear",
        "17:00 下课，18:40 前要回来。想去游泳，泳池确认开放，往返 20 分钟，换洗 30 分钟，至少游 40 分钟。来不及就散步。",
    ),
    "walk": ("low", "full", "clear", "下午五点到六点有空，想去校园走一圈，帮我选条路线。"),
    "reading": ("low", "full", "clear", "17:00 到 18:00 想在图书馆阅读，预留 10 分钟。"),
    "rain": ("steady", "light", "rain", "16:00 到 17:00，想去操场走走，不想淋雨。"),
    "study": (
        "steady",
        "light",
        "clear",
        "15:10 到 16:00，有点心烦，想一个人在图书馆自习，预留十分钟。",
    ),
    "empty": ("empty", "light", "clear", "17:00 到 18:00，没有历史日记，想和朋友出去走走。"),
    "partial": ("partial", "full", "clear", "下午四点到五点，想去校园散步。"),
}
OPTIONS = {
    "mode": ("off", "auto", "light", "full"),
    "source": ("clear", "rain", "live", "off"),
    "city": tuple(CITIES),
}
CHOICES = {
    "activity": ACTIVITIES,
    "company": ("any", "solo", "together"),
    "place": ("any", "inside", "outside", "outside_only"),
    "preference": ("auto", "short", "long"),
    "pool": ("unknown", "open", "closed"),
    "feeling": ("unknown", "good", "tired"),
    "when": ("today", "tomorrow"),
    "city": tuple(CITIES),
    "alternative": tuple(k for k in ACTIVITIES if k not in ("auto", "custom")),
}
NUMERIC = ("travel", "duration", "prep", "buffer")


class Conflict(ValueError):
    """Another tab has already committed the previous revision."""


def read_form(args):
    if (
        not isinstance(args, dict)
        or set(args)
        - {*CHOICES, *NUMERIC, *itinerary.FORM_TIMING, "start", "end", "custom_title", "agenda"}
        or not {"start", "end", "activity"} <= set(args)
    ):
        raise ValueError("请核对活动和起止时间")
    if minutes(args["start"]) >= minutes(args["end"]):
        raise ValueError("返回时间要晚于出发时间")
    for key, allowed in CHOICES.items():
        if key in args and args[key] not in allowed:
            raise ValueError("请选择有效选项")
    for k in NUMERIC:
        if k in args and (type(args[k]) is not int or not int(k == "duration") <= args[k] <= 720):
            raise ValueError("请检查活动和往返的分钟数")
    u = deepcopy(args)
    itinerary.check_form(u)
    if "agenda" in u:
        u["agenda"] = validate_agenda(u["agenda"])
    if args["activity"] == "custom":
        title = redact(u.get("custom_title"))
        if not title or len(title) > 24 or interrupt(title) or any(t in title for t in "{}<>"):
            raise ValueError("请用 1 到 24 个字填写活动名")
        u["custom_title"] = title
    else:
        u.pop("custom_title", None)
    return u


def _expire_queries(ctx, *kinds):
    """Keep a read-only trace, but never present stale values as live evidence."""
    for turn in ctx["turns"]:
        if turn["kind"] in kinds:
            turn["outdated"] = True


def change_settings(ctx, values, available):
    if (
        not isinstance(values, dict)
        or not values
        or set(values) - {*OPTIONS, "online", "chat_memory"}
    ):
        raise ValueError("无法识别的设置")
    for key, choices in OPTIONS.items():
        if key in values and values[key] not in choices:
            raise ValueError("请核对设置选项")
    if "online" in values:
        if type(values["online"]) is not bool or (values["online"] and not available):
            raise ValueError("本机还没有配置对话服务")
    if "chat_memory" in values and (
        type(values["chat_memory"]) is not bool
        or (
            values["chat_memory"]
            and (not available or not values.get("online", ctx["settings"]["online"]))
        )
    ):
        raise ValueError("请先开启 DeepSeek 对话，再选择是否接续闲聊")
    if ctx["profile"] == "personal" and values.get("source") in ("clear", "rain"):
        raise ValueError("情景天气仅供示例使用")
    if ctx["profile"] != "personal" and values.get("source") == "live":
        raise ValueError("请在个人空间用实际日期查询预报")
    changed = {k for k, v in values.items() if ctx["settings"][k] != v}
    if "city" in values and values["city"] != ctx["facts"].get("city", ctx["settings"]["city"]):
        changed.add("city")
    if "mode" in changed:
        _expire_queries(ctx, "energy")
    if changed & {"source", "city"}:
        _expire_queries(ctx, "weather")
    if changed - {"online", "chat_memory"}:
        if ctx["current"] and ctx["facts"].get("agenda"):
            ctx["superseded"] = ctx["current"]
        ctx["current"] = None
    if "city" in values:
        if values["city"] != ctx["facts"].get("city", ctx["settings"]["city"]):
            for key in ("wet_now", "pool", "pool_hours", "track_here"):
                ctx["facts"].pop(key, None)
            ctx.pop("observed_at", None)
        ctx["facts"].pop("city", None)
    if changed & {"online", "chat_memory"}:
        chat_context.clear(ctx)
    ctx["settings"].update(values)


class Service:
    def __init__(self, root, *, assistant=None, offline=False):
        self.offline = offline
        self.bot = assistant or Assistant()
        self.records = Records(root)
        self.cache = {}
        self.lock = RLock()
        # Empty after a restart, as are the random session revisions. No messages here.
        self.requests = {}

    def _request(self, owner, space, body):
        """Bind retries and cancellations to one browser page and one exact operation."""
        page = body.get("page_id", "")
        nonce = body.get("request_id")
        cancel = body["op"] == "cancel_request"
        if nonce is None and not page and not cancel:
            return None
        if (
            not isinstance(page, str)
            or not re.fullmatch(r"[\w-]{0,80}", page)
            or not isinstance(nonce, str)
            or not re.fullmatch(r"[\w-]{1,80}", nonce)
            or cancel
            and not page
        ):
            raise ValueError("请重新打开页面后操作。")
        now = monotonic()
        self.requests = {k: v for k, v in self.requests.items() if v[0] > now}
        key = owner, space, page, nonce
        known = self.requests.get(key)
        if known and (not cancel or known[1] != body["revision"]):
            raise Conflict("这条操作已经提交，请核对最新记录。")
        if len(self.requests) >= 4096 and not known:
            raise Conflict("本机请求较多，请稍后再试。")
        self.requests[key] = (now + 120, body["revision"], cancel)
        return key

    def _cancelled(self, key):
        return key is not None and (key not in self.requests or self.requests[key][2])

    def example(self, name):
        if not isinstance(name, str) or name not in EXAMPLES:
            raise ValueError("找不到这个示例")
        profile, mode, source, question = EXAMPLES[name]
        ctx = workspace(profile)
        if name == "reading":
            # Deliberately near the display threshold so both outcomes can be inspected.
            ctx["diary"][0].update(q4=3, q5=3)
        ctx.update(example=name, remember=False)
        ctx["settings"].update(mode=mode, source=source)
        self.bot.send(ctx, question)
        return ctx

    def _load(self, owner, space):
        if space not in ("demo", "personal"):
            raise ValueError("请选择有效空间")
        ident = (owner, space)
        t = monotonic()
        for k in [k for k, (at, _) in self.cache.items() if t - at > 8 * 3600]:
            del self.cache[k]
        if ident not in self.cache:
            if len(self.cache) >= 64:
                del self.cache[min(self.cache, key=lambda k: self.cache[k][0])]
            if space == "demo":
                ctx = self.example("pool")
            else:
                ctx = workspace("personal")
                items = self.records.preferences(owner, local_now())
                ctx.update(preferences=items, preferences_enabled=bool(items))
                saved = self.records.read(owner)
                ctx["remember"] = bool(saved)
                if saved:
                    ctx.update(
                        diary=saved["diary"],
                        feedback=saved["feedback"],
                        entered=saved.get("entered", {}),
                    )
            ctx["revision"] = code("R")
        else:
            ctx = self.cache[ident][1]
        now = local_now() if space == "personal" else None
        if now and any(
            not preferences.valid(item, now) for item in ctx.get("preferences", {}).values()
        ):
            items = self.records.preferences(owner, now)
            preferences.remove(ctx)
            ctx.update(preferences=items, preferences_enabled=bool(items), revision=code("R"))
        if now and ctx["day"] != str(now.date()):
            today = str(now.date())
            previous = next(
                (
                    t["plan"]
                    for t in ctx["turns"]
                    if t.get("plan") and t["plan"]["id"] == ctx["current"]
                ),
                None,
            )
            for key in (
                "superseded",
                "observed_at",
                "period_window",
                "resume",
                "resume_expired",
                "refreshing",
                "_observations",
                "_consumed_state",
                "_private_order",
                "preference_pause",
                "preference_pending",
                "_depends_from",
                "needs_review",
            ):
                ctx.pop(key, None)
            if previous and previous.get("first") and previous["day"] == today:
                # Carry the feasible gap, never the whole day containing fixed obligations.
                agenda = previous.get("agenda") or {}
                start = agenda.get("slot_start") or previous["start"]
                end = agenda.get("slot_end") or clock(
                    minutes(previous["end"]) - previous["buffer"]
                )
                kind = family(previous["first"]["kind"])
                if end > now.strftime("%H:%M") and kind != "custom":
                    ctx["resume"] = dict(day=today, start=start, end=end, activity=kind)
                elif end <= now.strftime("%H:%M"):
                    ctx["resume_expired"] = True
            limits = {k: True for k in ("skip_forecast", "skip_weather") if ctx["facts"].get(k)}
            drafts.reset(ctx)
            chat_context.clear(ctx)
            ctx.update(current=None, day=today, facts=limits, turns=[], revision=code("R"))
        if now and ctx.get("resume") and ctx["resume"]["end"] <= now.strftime("%H:%M"):
            ctx.pop("resume")
            ctx.update(resume_expired=True, revision=code("R"))
        self.cache[ident] = (t, ctx)
        return ctx

    def _view(self, ctx, space):
        day = day_value(ctx["day"])
        out = deepcopy(ctx)
        out.pop("_before_switch", None)
        out.pop("_total_minutes", None)
        out.pop("_reference_issue", None)
        if not out.get("focus") and out["turns"]:
            last = out["turns"][-1]
            task = {
                "listen": "listen",
                "confirm": "feedback",
                "plan": "plan",
                "review": "plan",
            }.get(last["kind"])
            if task:
                out["focus"] = dict(task=task, question=last["id"], plan=out["current"])
        out["recent_count"] = len(set(out.pop("_chat_ids", ())) & {t["id"] for t in out["turns"]})
        if space == "personal":
            out["preference_max_age"] = max(
                (
                    max(0, item["expires"] - int(local_now().timestamp()))
                    for item in ctx.get("preferences", {}).values()
                ),
                default=0,
            )
        out.update(
            space=space,
            yesterday=str(day - timedelta(days=1)),
            tomorrow=str(day + timedelta(days=1)),
            now="10:00" if space == "demo" else local_now().strftime("%H:%M"),
            offline=self.offline,
            remote_available=bool(self.bot.provider) and not self.offline,
            cities=list(CITIES),
        )
        return out

    def read(self, owner, space):
        with self.lock:
            return self._view(self._load(owner, space), space)

    def change(self, owner, body):
        if not isinstance(body, dict) or not isinstance(body.get("op"), str):
            raise ValueError("请求格式不完整")
        space = body.get("space")
        with self.lock:
            old = self._load(owner, space)
            if not isinstance(body.get("revision"), str):
                raise Conflict("请刷新后重新操作。")
            if body["op"] == "cancel_request":
                key = self._request(owner, space, body)
                return dict(cancelled=True)
            if body["revision"] != old["revision"]:
                raise Conflict("另一窗口已更改记录，已为你刷新。请核对后再试。")
            request_key = self._request(owner, space, body)
            ctx = deepcopy(old)
        op = body["op"]
        refresh = None
        ctx.pop("refreshing", None)

        # Each write (including either consent switch, a reset or a rollover)
        # changes the revision. Stop stale calls before *each* outbound attempt.
        def still_authorized():
            with self.lock:
                return (
                    not self._cancelled(request_key)
                    and self._load(owner, space)["revision"] == authorized_revision
                )

        authorized_revision = body["revision"]
        if op == "preference" and space == "personal":
            preferences.action(ctx, body, local_now())
            ctx.pop("focus", None)
        elif op == "chat":
            self.bot.send(ctx, body.get("text"), still_authorized=still_authorized)
        elif op == "resume" and body.get("confirmed") is True and ctx.get("resume"):
            old_slot = ctx.pop("resume")
            start = max(old_slot["start"], local_now().strftime("%H:%M"))
            if start >= old_slot["end"] or ctx["day"] != old_slot["day"]:
                raise ValueError("这个时段已经结束，请给一个新的时间。")
            self.bot.arrange(
                ctx,
                dict(
                    activity=old_slot["activity"], start=start, end=old_slot["end"], when="today"
                ),
                still_authorized=still_authorized,
            )
        elif op == "draft" and body.get("day") in ctx.get("drafts", {}):
            day = body["day"]
            if body.get("action") in ("discard", "pause"):
                drafts.close(ctx, day, discard=body["action"] == "discard")
            elif body.get("action") == "resume":
                drafts.resume(ctx, day)
            else:
                raise ValueError("请检查草稿操作")
        elif op == "apply_preview":
            drafts.detach(ctx)
            self.bot.apply_preview(
                ctx,
                body.get("trial_id"),
                confirmed=body.get("confirmed"),
                still_authorized=still_authorized,
            )
        elif op == "arrange":
            drafts.detach(ctx)
            ctx.pop("period_window", None)
            self.bot.arrange(ctx, read_form(body.get("facts")), still_authorized=still_authorized)
        elif op == "feedback":
            reason = body.get("reason")
            if not isinstance(reason, str) or reason not in FEEDBACK:
                raise ValueError("请核对反馈原因")
            self.bot.confirm(
                ctx,
                body.get("plan_id"),
                reason,
                confirmed=body.get("confirmed"),
                choice=body.get("choice", "first"),
                followup_feeling=body.get("followup_feeling"),
                still_authorized=still_authorized,
            )
        elif op == "clear_chat_memory":
            chat_context.discard(ctx)
        elif op == "new":
            drafts.reset(ctx)
            chat_context.clear(ctx)
            ctx.pop("needs_review", None)
            ctx.update(facts={}, turns=[], current=None)
            for key in ("superseded", "period_window", "resume", "resume_expired", "observed_at"):
                ctx.pop(key, None)
        elif op == "settings":
            if (
                self.offline
                and isinstance(body.get("values"), dict)
                and body["values"].get("source") == "live"
            ):
                raise ValueError("当前以离线模式运行，无法请求天气")
            change_settings(ctx, body.get("values"), bool(self.bot.provider) and not self.offline)
        elif op in ("entry", "delete_entry"):
            row = body.get("row")
            if op == "entry":
                validate_diary([row])
                d = row["day"]
            else:
                d = str(day_value(body.get("day")))
            if d > ctx["day"] or d < "1900-01-01":
                raise ValueError("只能填写今天或更早的日记")
            if op == "entry" and d in ctx.get("paused", {}):
                raise ValueError("这一天的对话草稿已暂停，请先继续核对或放弃草稿")
            dates = {r["day"]: r for r in ctx["diary"]}
            if op == "entry":
                version = ctx.get("draft_versions", {}).get(d)
                if body.get("draft_version") != version:
                    raise Conflict("草稿已更新，请核对后再保存。")
                merged = {**dates.get(d, {}), **row}
                clear = body.get("clear", [])
                if not isinstance(clear, list) or any(
                    k not in ("q2", "q3", "q5", "q6_6", "q6_7") or k in row for k in clear
                ):
                    raise ValueError("只能明确清除未重新填写的选填项")
                for k in clear:
                    merged.pop(k, None)
                changed = merged != dates.get(d)
                dates[d] = merged
                if changed:
                    ctx["entered"][d] = ctx["day"]
            elif d in dates:
                del dates[d]
                ctx["entered"].pop(d, None)
            else:
                raise ValueError("没有这一天的记录")
            rows = [dates[k] for k in sorted(dates, reverse=True)]
            validate_diary(rows)
            refresh = drafts.eligible(ctx, d) if op == "entry" else None
            if refresh:
                ctx["refreshing"] = dict(ctx["tentative"])
            for past in ctx["turns"]:
                if (past.get("draft") or {}).get("day") == d and past["kind"] == "diary":
                    past.pop("draft", None)
                    past["reply"] = "草稿已关闭。可在日记页核对当前记录。"
            drafts.close(ctx, d, discard=True)
            if op == "delete_entry" or changed or refresh:
                _expire_queries(ctx, "energy")
                PlanEvidence.expire(ctx, d)
            ctx.update(diary=rows)
        elif op == "example" and space == "demo":
            ctx = self.example(body.get("name"))
        elif op == "remember" and space == "personal" and type(body.get("enabled")) is bool:
            ctx["remember"] = body["enabled"]
        elif op == "erase" and space == "personal" and body.get("confirmed") is True:
            ctx = workspace("personal")
            ctx.update(remember=False, preferences={}, preferences_enabled=False)
        else:
            raise ValueError("操作无效或尚未确认")
        if ctx["current"]:
            ctx.pop("resume", None)
            ctx.pop("resume_expired", None)
        if op in (
            "arrange",
            "apply_preview",
            "feedback",
            "resume",
            "example",
            "entry",
            "delete_entry",
        ):
            ctx.pop("focus", None)
        if op in ("new", "erase", "example"):
            for transient in (
                "_observations",
                "_consumed_state",
                "_private_order",
                "preference_pause",
                "preference_pending",
            ):
                ctx.pop(transient, None)
        history = ctx["turns"]
        ctx["turns"] = history[-60:]
        # Pin the active plan until it is replaced, even in a long thread of
        # read-only questions. The total memory budget remains 60 turns.
        if ctx["current"] and len(history) > 60:
            anchor = next(
                (t for t in history[:-60] if (t.get("plan") or {}).get("id") == ctx["current"]),
                None,
            )
            if anchor:
                ctx["turns"][0] = anchor
        ctx["feedback"] = ctx["feedback"][-100:]
        if ctx["current"] and not any(
            (t["plan"] or {}).get("id") == ctx["current"] for t in ctx["turns"]
        ):
            ctx["current"] = None
        ctx["revision"] = code("R")
        with self.lock:
            if not still_authorized():
                raise Conflict("处理期间记录已更新。请核对后再试。")
            if space == "personal":
                if op == "erase" or ctx.get("preferences", {}) != old.get("preferences", {}):
                    self.records.save_preferences(
                        owner, ctx["preferences"], local_now(), erase=op == "erase"
                    )
                if ctx["remember"] and op in ("entry", "delete_entry", "remember", "feedback"):
                    self.records.save(owner, ctx)
                elif not ctx["remember"] and old["remember"] and op != "erase":
                    self.records.remove(owner)
            # Publish the diary and consume its version before calling any tool.
            self.cache[(owner, space)] = (monotonic(), ctx)
            if not refresh:
                return self._view(ctx, space)
            snapshot = deepcopy(ctx)
            saved_revision = ctx["revision"]
        try:
            authorized_revision = saved_revision
            self.bot.refresh_saved(snapshot, refresh, still_authorized)
        except (
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OSError,
            ArithmeticError,
            ImportError,
        ):
            snapshot = deepcopy(ctx)
            from .clock import stamp

            snapshot["turns"].append(
                dict(
                    id=code("T"),
                    at=stamp(),
                    engine="local",
                    trace=[],
                    ms=0,
                    kind="clarify",
                    question="保存回顾后核算",
                    reply="日记已保存，安排未更新。可以重新告诉我活动时间。",
                    energy=None,
                    weather=None,
                    plan=None,
                )
            )
        with self.lock:
            current = self._load(owner, space)
            if current["revision"] != saved_revision or current.get("refreshing") != snapshot.get(
                "refreshing"
            ):
                return self._view(current, space)
            if self._cancelled(request_key):
                current.pop("refreshing", None)
                current["needs_review"] = True
                return self._view(current, space)
            snapshot.pop("refreshing", None)
            snapshot.update(revision=code("R"), turns=snapshot["turns"][-60:])
            self.cache[(owner, space)] = (monotonic(), snapshot)
            return self._view(snapshot, space)

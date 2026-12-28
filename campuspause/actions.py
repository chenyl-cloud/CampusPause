"""Deterministic tool execution shared by DeepSeek tool calls and structured forms."""

from copy import deepcopy
from datetime import timedelta

from . import context, drafts, guard, itinerary, planning, preview, ranking, runtime, schedule
from .clock import local_now, minutes, stamp
from .state import merge, remove_constraint, resolve_day, token
from .weather import weather


def target(ctx, day):
    d = resolve_day(ctx, day)
    if d < ctx["day"]:
        raise ValueError("只能安排今天或明天")
    return d


def crop_weather(cached, city, day, start, end):
    if (
        not cached
        or not context.valid_sky(cached)
        or cached["city"] != city
        or cached["day"] != day
    ):
        return None
    if not cached["ok"]:
        return cached if cached["start"] == start and cached["end"] == end else None
    a, b = minutes(start) // 60, (minutes(end) + 59) // 60
    hours = [h for h in cached["hours"] if a <= int(h["time"][:2]) < b]
    if len(hours) != b - a:
        return None
    wet = any(h["rain"] >= 50 or h["code"] >= 51 for h in hours)
    return dict(cached, start=start, end=end, hours=hours, wet=wet)


def exact_plan(ctx, ident=None, *, feedback_only=False):
    current = ctx.get("current")
    if not current:
        raise ValueError("当前没有生效计划")
    if ident and current["id"] != ident:
        raise ValueError("计划版本已更新，请基于当前计划操作")
    if not feedback_only:
        if not context.valid_sky(current.get("weather")):
            raise ValueError("天气预报已过期，请重新安排")
        if current["day"] < ctx["day"] or (
            current["day"] == ctx["day"]
            and ctx["profile"] == "personal"
            and minutes(current["plan"]["end"]) <= minutes(ctx["now"])
        ):
            raise ValueError("原计划时段已过，请重新安排")
    return current


def change_summary(old, now):
    if not old or not now:
        return None

    def selected(entry):
        p = entry["plan"]
        o = p.get("first") or {}
        return dict(
            window=[p["start"], p["end"]],
            activity=o.get("kind"),
            duration=o.get("duration"),
            return_at=o.get("return_at"),
            buffer=p["buffer"],
        )

    return dict(
        before=selected(old),
        after=selected(now),
        cause=now["cause"],
        previous_order_cause=old["cause"],
    )


def promote(ctx, record):
    ctx["previous"] = ctx.get("current")
    ctx["undo_empty"] = not ctx["previous"] and record is not None
    ctx.update(
        current=record,
        preview=None,
        feedback_card=None,
        outdated=None,
        pending=None,
        plan_forecast_stale=False,
        feedback_facts={},
    )


def restored(ctx, ident=None):
    before = exact_plan(ctx, ident)
    previous = deepcopy(ctx["previous"])
    if not previous:
        if ctx.get("undo_empty"):
            return None
        raise ValueError("没有可恢复的上一版")
    exact_plan(dict(ctx, current=previous), previous["id"])
    previous["restored_from"] = previous["id"]
    previous["id"] = previous["plan"]["id"] = token("p")
    previous["cause"] = "undo"
    previous["last_change"] = change_summary(before, previous)
    return previous


def undo(ctx, ident=None):
    previous = restored(ctx, ident)
    promote(ctx, previous)
    ctx["previous"] = None
    return dict(context.plan_view(previous, details=True) or {"state": "removed"}, status="ok")


def equivalent(before, candidate):
    if not before or not candidate:
        return before is candidate

    def business(entry):
        view = context.plan_view(entry, details=True)
        for obj in (view, view.get("forecast"), view.get("weather")):
            if obj:
                for key in ("id", "last_change", "expires", "fetched_at", "summary_for_reply"):
                    obj.pop(key, None)
        return view

    return business(before) == business(candidate)


class PlanTurn:
    """Provisional plan staged within one turn so multi-step edits produce one clean undo step."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.candidate = None
        self.ready = False
        self.is_undo = False
        self.cards = {}
        self.failed = None

    def active_id(self, ident=None):
        if ident:
            return ident
        if self.ready and self.candidate:
            return self.candidate["id"]
        return (self.ctx.get("current") or {}).get("id")

    def working(self, ident=None):
        target_id = self.active_id(ident)
        if self.candidate and target_id and self.candidate["id"] == target_id:
            return dict(self.ctx, current=self.candidate)
        return self.ctx

    def invalidate(self):
        self.ready = False
        self.failed = None
        self.cards.clear()

    def stage(self, entry, undoing=False):
        self.invalidate()
        self.is_undo = undoing
        self.candidate = entry
        original = self.ctx["current"]
        if entry:
            entry["last_change"] = change_summary(original, entry)
        self.ready = not equivalent(original, entry)
        if not self.ready:
            self.candidate = None
            return dict(
                context.plan_view(original, details=True),
                status="ok",
                changed=False,
                will_publish=False,
            )
        if entry:
            entry["id"] = entry["plan"]["id"] = token("tmp")
        return dict(
            context.plan_view(entry, details=True) or {"state": "removed"},
            status="ok",
            will_publish=True,
            requires_confirmation=False,
            changed=True,
        )

    def withdraw(self, ident=None):
        target_id = self.active_id(ident)
        if self.candidate and target_id == self.candidate["id"]:
            self.invalidate()
            self.candidate = None
            return dict(
                status="ok",
                changed=False,
                discarded=True,
                active=context.plan_view(self.ctx["current"]),
            )
        previous = restored(self.ctx, target_id)
        if previous and any(
            self.ctx["limits"].get(flag) and previous.get(key)
            for key, flag in (("energy", "skip_forecast"), ("weather", "skip_weather"))
        ):
            raise ValueError("上一版引用了本轮不用的依据，可以按当前条件重算")
        return self.stage(previous, undoing=True)

    def publish(self, turn):
        ctx = self.ctx
        if self.failed:
            ctx["pending"] = self.failed
        if not self.ready:
            return
        entry = self.candidate
        old_id = (ctx["current"] or {}).get("id")
        temporary = (entry or {}).get("id")
        if entry:
            exact_plan(dict(ctx, current=entry), temporary)
            entry["id"] = entry["plan"]["id"] = token("p")
        promote(ctx, entry)
        ctx.pop("preference_pause", None)
        if self.is_undo:
            ctx["previous"] = None
        actual = (entry or {}).get("id")
        for key, card in self.cards.items():
            ctx[key] = dict(card, base_id=actual)
        turn["publication"] = dict(
            id=actual,
            previous_id=old_id,
            proposed_id=temporary,
            action="undo" if self.is_undo else ("edit" if old_id else "create"),
        )
        for row in reversed(turn["trace"]):
            if row["tool"] == "plan_activity" and row["ok"] and not row.get("cached"):
                row.update(committed=True, committed_id=actual)
                break
        self.ready = False


def check_costs(changes, original):
    for total, pair in itinerary.PAIRS.items():
        legs = changes.get("legs", {})
        if total in changes and any(k in legs for k in pair):
            combined = {**original.get("legs", {}), **legs}
            if (
                not all(k in combined for k in pair)
                or sum(combined[k] for k in pair) != changes[total]
            ):
                raise ValueError("分段耗时和合计冲突，请核对")
    if "alternative_costs" in changes:
        check_costs(changes["alternative_costs"], original.get("alternative_costs", {}))


def prepare(ctx, args):
    action = args["action"]
    original = {}
    if action == "edit":
        prior = exact_plan(ctx, args.get("base_id"))
        original = deepcopy(prior["facts"])
        day = prior["day"]
        if "day" in args and day != target(ctx, args["day"]):
            raise ValueError("跨日期请用 create 并重新给出时段")
    else:
        if not all(k in args for k in ("day", "start", "end")):
            raise ValueError("新排程需要日期和完整起止时段")
        day = target(ctx, args["day"])
    for tool in ("forecast", "weather"):
        original.pop("skip_" + tool, None)
        if args.get(tool + "_use") == "restore":
            original.pop(tool + "_use", None)
    changes = {
        k: v
        for k, v in args.items()
        if k not in ("action", "base_id", "day", "clear")
        and (not k.endswith("_use") or v == "omit_plan")
    }
    if args.get("clear") and action != "edit":
        raise ValueError("clear 仅适用于 edit")
    for path in args.get("clear", []):
        remove_constraint(original, changes, path)
    if changes.get("no_backup") is True and "alternative" not in changes:
        original.pop("alternative", None)
        original.pop("alternative_costs", None)
    if set(changes.get("avoid", ())) & set(changes.get("restore", ())):
        raise ValueError("avoid 和 restore 不能同时包含同一项")
    check_costs(changes, original)
    facts = merge(original, changes, ctx["settings"]["city"])
    facts.update(when="today" if day == ctx["day"] else "tomorrow", city=ctx["settings"]["city"])
    facts.pop("day_review", None)
    facts.pop("as_of", None)
    if (
        not facts.get("end")
        or not facts.get("start")
        or minutes(facts["start"]) >= minutes(facts["end"])
    ):
        raise ValueError("需要同日且有先后的完整起止时间")
    if facts.get("activity") == "custom":
        title = facts.get("custom_title", "")
        if (
            not title
            or guard.boundary(title)
            or guard.redact(title) != title
            or any(t in title for t in "{}<>")
        ):
            raise ValueError("请提供不含隐私的活动名称")
    else:
        facts.pop("custom_title", None)
    if facts.get("agenda"):
        facts["agenda"] = schedule.validate(facts["agenda"])
        if facts["agenda"] is None:
            facts.pop("agenda")
    if (
        facts.get("alternative") == facts["activity"]
        or facts.get("no_backup")
        and facts.get("alternative")
    ):
        raise ValueError("请核对主备活动与备选限制")
    if facts.get("alternative_costs") and not facts.get("alternative"):
        raise ValueError("请先指定备选活动")
    if facts.get("pool_hours") and "swim" not in (
        facts["activity"],
        facts.get("alternative"),
    ):
        raise ValueError("开放时间仅适用于泳池")
    for item in (facts, facts.get("alternative_costs", {})):
        itinerary.validate_costs(item, allow_partial=True)
    question = itinerary.question(facts)
    if question:
        raise ValueError(question)
    for item in (facts, facts.get("alternative_costs", {})):
        itinerary.validate_costs(item)
    elapsed = preview.check_time(
        facts,
        now=ctx["now"],
        same_day=day == ctx["day"],
        personal=ctx["profile"] == "personal",
    )
    if elapsed:
        facts["as_of"] = elapsed
    if "wet_now" in changes:
        facts["_observed_at"] = ctx["now"]
    slot = schedule.window(facts, schedule.layout(facts))
    if "wet_now" in facts and not planning.observation_applies(
        slot, ctx["now"], facts.get("_observed_at"), day == ctx["day"]
    ):
        facts.pop("wet_now")
    return day, facts, slot


def refresh_forecast(bot, ctx, *, target_day=None, trigger="auto"):
    """Compute or clear ctx['forecast'] immediately using the shared F6 path."""
    day = target(ctx, target_day or ctx["day"])
    if ctx.get("limits", {}).get("skip_forecast"):
        return None
    status = runtime.eligibility(
        ctx["diary"], day, entered=ctx["entered"], enabled=True, allow_retrospective=True
    )
    if status != "ok":
        if (ctx.get("forecast") or {}).get("day") == day:
            ctx["forecast"] = None
        return dict(id=token("f"), day=day, status=status, trigger=trigger)
    result = dict(id=token("f"), day=day, status="ok", trigger=trigger)
    try:
        result.update(
            runtime.forecast(
                ctx["diary"],
                day,
                entered=ctx["entered"],
                origins=ctx["origins"],
                folder=bot.folder,
                backend=bot.backend,
                explain=True,
                allow_retrospective=True,
            )
        )
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        ImportError,
        ArithmeticError,
        RuntimeError,
    ):
        result["status"] = "unavailable"
    ctx["forecast"] = result
    return result


class Actions:
    def __init__(self, bot, ctx, turn, authorized, *, staged=False):
        self.bot, self.ctx, self.turn, self.authorized = bot, ctx, turn, authorized
        self.plan_turn = PlanTurn(ctx) if staged else None

    def preflight(self, calls):
        """Apply explicit turn-level tool opt-outs before executing the batch."""
        from . import protocol

        for call in calls:
            fn = call["function"]
            if fn["name"] != "plan_activity":
                continue
            try:
                args = protocol.decode(fn["arguments"])
            except (ValueError, RecursionError):
                continue
            if not isinstance(args, dict):
                continue
            scope = self.plan_turn.working(args.get("base_id")) if self.plan_turn else self.ctx
            current = scope.get("current") or {}
            prior = current.get("facts", {}) if args.get("action") == "edit" else {}
            for tool in ("forecast", "weather"):
                key = tool + "_use"
                if args.get(key, prior.get(key)) in ("omit_turn", "omit_plan"):
                    self.ctx["limits"]["skip_" + tool] = True

    def forecast_energy(self, target_day, *, trigger="model", force=False):
        ctx = self.ctx
        day = target(ctx, target_day)
        enabled = not ctx["limits"].get("skip_forecast")
        status = runtime.eligibility(
            ctx["diary"], day, entered=ctx["entered"], enabled=enabled, allow_retrospective=True
        )
        previous = ctx.get("forecast")
        if (
            not force
            and enabled
            and previous
            and previous["day"] == day
            and previous["status"] == status
        ):
            out = dict(context.energy_view(previous), cached=True, trigger="cached")
            return out
        result = dict(id=token("f"), day=day, status=status, trigger=trigger)
        if status == "ok":
            try:
                result.update(
                    runtime.forecast(
                        ctx["diary"],
                        day,
                        entered=ctx["entered"],
                        origins=ctx["origins"],
                        folder=self.bot.folder,
                        backend=self.bot.backend,
                        explain=True,
                        allow_retrospective=True,
                    )
                )
            except (
                ValueError,
                OSError,
                KeyError,
                TypeError,
                ImportError,
                ArithmeticError,
                RuntimeError,
            ):
                result["status"] = "unavailable"
        if enabled:
            ctx["forecast"] = result
        return context.energy_view(result)

    def get_weather(self, city, day, start, end):
        ctx = self.ctx
        day = target(ctx, day)
        source = ctx["settings"]["source"]
        if source == "off" or ctx["limits"].get("skip_weather"):
            return dict(status="off", ok=False)
        if city != ctx["settings"]["city"] or minutes(start) >= minutes(end):
            raise ValueError("城市必须和已选城市一致，起止需有先后")
        cached = crop_weather(ctx.get("weather"), city, day, start, end)
        if cached and cached["ok"]:
            return dict(context.weather_view(cached), cached=True)
        kwargs = dict(request=self.bot.weather_request) if self.bot.weather_request else {}
        value = weather(city, day, start, end, source, still_authorized=self.authorized, **kwargs)
        value.update(
            id=token("w"),
            status="ok" if value["ok"] else "unavailable",
            expires=(local_now() + timedelta(minutes=30 if value["ok"] else 1)).isoformat(),
        )
        ctx["weather"] = value
        return context.weather_view(value)

    def update_diary(self, **args):
        ctx = self.ctx
        if ctx["limits"].get("no_diary_write"):
            return dict(status="off", changed=False, reason="本轮按你的要求不记录回顾")
        day = args["day"]
        inferred = args.get("inferred_fields") or []
        clear_fields = args.get("clear_fields") or []
        adjust = args.get("adjust") or {}
        values = {
            k: v
            for k, v in args.items()
            if k not in ("day", "inferred_fields", "clear_fields", "adjust")
        }
        result = drafts.apply_update(
            ctx,
            day,
            values=values,
            adjust=adjust,
            inferred_fields=inferred,
            clear_fields=clear_fields,
            source="explicit",
            record_undo=True,
        )
        if result["changed"] and self.turn is not None:
            self.turn["diary_change"] = ctx.get("last_diary_change")
        # Whenever yesterday is complete (or today was completed for tomorrow), refresh F6 immediately.
        elig = None
        if not ctx["limits"].get("skip_forecast"):
            check_day = ctx["day"]
            elig = runtime.eligibility(
                ctx["diary"],
                check_day,
                entered=ctx["entered"],
                enabled=True,
                allow_retrospective=True,
            )
            if elig == "ok":
                result["forecast"] = self.forecast_energy(check_day, trigger="auto", force=True)
        if ctx.get("current"):
            if (result.get("forecast") or {}).get("status") == "ok":
                result["plan_unchanged_note"] = (
                    "回顾与精力估计已更新，当前生效计划暂未改动；仅当用户要求重排时再调用 plan_activity(action='edit')。"
                )
            elif elig == "already_reviewed":
                result["plan_unchanged_note"] = (
                    "回顾已更新；今天已有本人体力自评，无需重复预测，当前生效计划暂未改动。"
                )
            elif elig == "incomplete":
                result["plan_unchanged_note"] = (
                    "回顾已更新，因前一日六项尚未齐备当前暂无新预测；原有生效计划暂未改动。"
                )
            else:
                result["plan_unchanged_note"] = (
                    "回顾已更新，本次未生成新预测；原有生效计划暂未改动。"
                )
        return result

    def plan_activity(self, **args):
        transaction = self.plan_turn
        if args["action"] in ("edit", "undo") and not args.get("base_id"):
            args = dict(args)
            resolved = transaction.active_id() if transaction else (self.ctx.get("current") or {}).get("id")
            if resolved:
                args["base_id"] = resolved
        ctx = transaction.working(args.get("base_id")) if transaction else self.ctx
        if transaction:
            transaction.invalidate()
        if args["action"] == "undo":
            if set(args) - {"action", "base_id"}:
                raise ValueError("撤销不接受额外变更")
            if transaction:
                return transaction.withdraw(args.get("base_id"))
            return undo(ctx, args.get("base_id"))
        day, facts, slot = prepare(ctx, args)

        def permitted(tool):
            key = tool + "_use"
            return not (
                ctx["limits"].get("skip_" + tool)
                or args.get(key) == "omit_turn"
                or facts.get(key) == "omit_plan"
            )

        status = runtime.eligibility(
            ctx["diary"],
            day,
            entered=ctx["entered"],
            enabled=permitted("forecast"),
            allow_retrospective=True,
        )
        required = []
        f = w = None
        old = ctx.get("current") if args["action"] == "edit" else None
        if status == "ok" and slot:
            # Always use fresh ctx["forecast"]; never fall back to stale old["energy"] on edits.
            f = ctx.get("forecast")
            if not f or f["day"] != day or f["status"] not in ("ok", "unavailable"):
                required.append(dict(tool="forecast_energy", target_day=day))
                f = None
        elif status == "already_reviewed":
            row = next((r for r in ctx["diary"] if r["day"] == day and "q4" in r), None)
            if row:
                facts["day_review"] = "low" if row["q4"] <= 2 else "other"
        if (
            slot
            and planning.needs_weather(facts)
            and "wet_now" not in facts
            and permitted("weather")
            and ctx["settings"]["source"] != "off"
        ):
            params = dict(city=facts["city"], day=day, start=slot["start"], end=slot["end"])
            w = crop_weather(ctx.get("weather"), **params)
            if not w and old:
                w = crop_weather(old.get("weather"), **params)
            if not w:
                required.append(dict(tool="get_weather", **params))
        if required:
            return dict(status="needs_tool", required=required, changed=False)
        defaults = ranking.for_ranking(dict(self.ctx) if transaction else self.ctx, facts)
        facts = {k: v for k, v in facts.items() if not k.startswith("_usual_")}
        facts.update(defaults)
        solver_weather = w
        if solver_weather is None and (
            ctx["settings"]["source"] == "off" or not permitted("weather")
        ):
            solver_weather = dict(wet=False, source="off")
        result = planning.plan(facts, f if f and f["status"] == "ok" else None, solver_weather)
        ident = token("p")
        result.update(
            day=day,
            id=ident,
            energy_id=(f or {}).get("id"),
            weather_id=(w or {}).get("id"),
        )
        changed = result["changed_by_model"]
        cause = {
            "preference": "user_preference",
            "forecast": "f6_forecast" if changed else "standard",
            "feeling": "current_feeling",
            "diary": "saved_review",
        }.get(result["reason"], result["reason"])
        entry = dict(
            id=ident,
            day=day,
            state="active" if result["first"] else "infeasible",
            plan=result,
            facts=facts,
            energy=f,
            weather=w,
            forecast_status=(f or {}).get("status", status),
            cause=cause,
            forecast_used=bool(f and f["status"] == "ok"),
            changed_by_forecast=changed,
        )
        entry["last_change"] = change_summary(ctx.get("current"), entry)
        if transaction:
            if result["first"]:
                return transaction.stage(entry)
            if not transaction.candidate:
                transaction.failed = entry
            return dict(context.plan_view(entry, details=True), status="infeasible", changed=False)
        if result["first"]:
            promote(ctx, entry)
        else:
            ctx["pending"] = entry
        return dict(
            context.plan_view(entry, details=True),
            status="ok" if result["first"] else "infeasible",
        )

    def card_scope(self, base_id=None):
        if self.plan_turn and self.plan_turn.ready:
            target_id = self.plan_turn.active_id(base_id)
            if not self.plan_turn.candidate or target_id != self.plan_turn.candidate["id"]:
                raise ValueError("请核对本轮最新版本")
            return self.plan_turn.working(target_id), self.plan_turn.cards, target_id
        target_id = base_id or (self.ctx.get("current") or {}).get("id")
        return self.ctx, self.ctx, target_id

    def preview_change(self, change, base_id=None, **params):
        ctx, cards, resolved = self.card_scope(base_id)
        entry = exact_plan(ctx, resolved)
        if (change in ("meeting", "deadline")) != ("minutes" in params) or (
            change == "meeting"
        ) != ("name" in params):
            raise ValueError("延长会议需指定会议与分钟，提前返回需指定分钟，其他试算无需附加条件")
        if (
            ctx["limits"].get("skip_weather")
            and entry["weather"]
            or ctx["limits"].get("skip_forecast")
            and entry["energy"]
            and change != "baseline"
        ):
            raise ValueError("当前许可不允许引用原计划依据")
        turn = dict(
            plan=entry["plan"],
            energy=entry["energy"] if entry["forecast_used"] else None,
            weather=entry["weather"],
            trace=[dict(id=entry["id"], params=entry["facts"])],
            observed_at=entry["facts"].get("_observed_at"),
        )
        trial = preview.simulate(
            turn,
            dict(change=change, **params),
            now=ctx["now"],
            same_day=entry["day"] == ctx["day"],
            personal=ctx["profile"] == "personal",
        )
        trial.update(id=token("v"), status="ok")
        cards["preview"] = trial
        return context.preview_view(
            trial, entry, omit_forecast=ctx["limits"].get("skip_forecast", False)
        )

    def propose_feedback(self, choice, reason, base_id=None, feeling=None):
        ctx, cards, resolved = self.card_scope(base_id)
        entry = exact_plan(ctx, resolved, feedback_only=True)
        item = entry["plan"][choice]
        if not item:
            raise ValueError("当前没有这项活动")
        card = dict(
            id=token("a"),
            base_id=entry["id"],
            choice=choice,
            reason=reason,
            activity=item["kind"],
            title=item["title"],
            feeling=feeling,
            confirmed=False,
            status="ok",
        )
        cards["feedback_card"] = card
        return card


def feedback(ctx, ident):
    f = ctx["feedback_card"]
    if not f or f["id"] != ident:
        raise ValueError("请核对当前反馈卡")
    current = exact_plan(ctx, f["base_id"], feedback_only=True)
    reason = f["reason"]
    record = dict(
        plan_id=current["id"],
        reason=reason,
        choice=f["choice"],
        activity=f["activity"],
        at=stamp(),
    )
    ctx["feedback"].append(record)
    carry = dict(
        confirmed=True,
        plan_id=record["plan_id"],
        choice=record["choice"],
        activity=planning.family(f["activity"]),
        reason=reason,
    )
    if reason in ("venue", "dislike"):
        carry["avoid"] = [carry["activity"]]
    if f["feeling"] or reason == "tired":
        carry["feeling"] = f["feeling"] or "tired"
    if reason != "conflict":
        carry.update(context.subset(current["facts"], "start", "end", "when"))
    if f["choice"] == "backup":
        ctx.update(feedback_facts=carry, feedback_card=None)
        return
    ctx.update(
        feedback_facts=carry,
        current=None,
        previous=None,
        feedback_card=None,
        preview=None,
        pending=None,
        plan_forecast_stale=False,
    )


def apply_trial(bot, ctx, ident, authorized):
    saved = ctx.get("preview")
    if not saved or saved["id"] != ident or not saved["can_apply"]:
        raise ValueError("没有可以采用的时间试算")
    base = exact_plan(ctx, saved["base_id"])
    patch = preview.edit(base["facts"], saved["adjustment"])
    args = context.subset(patch, "end" if saved["change"] == "deadline" else "agenda")
    result = Actions(bot, ctx, None, authorized).plan_activity(
        action="edit", base_id=base["id"], **args
    )
    if result["status"] != "ok" or not preview.same_offer(saved, ctx["current"]["plan"]):
        raise ValueError("可用条件已有变化，请重新试算")

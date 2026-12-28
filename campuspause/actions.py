"""Verified facts and reversible scheduling, shared by structured input and tool dispatch."""

from copy import deepcopy
from datetime import timedelta

from . import context, guard, itinerary, planning, preview, ranking, runtime, schedule
from .clock import local_now, minutes, stamp
from .state import merge, remove_constraint, resolve_day, token
from .weather import weather


def target(ctx, ref):
    day = resolve_day(ctx, ref)
    if day < ctx["day"]:
        raise ValueError("请使用今天或明天的时段")
    return day


def exact_plan(ctx, ident, *, feedback_only=False):
    old = ctx.get("current")
    if not old or old["id"] != ident:
        raise ValueError("计划已变化，请使用当前版本")
    if feedback_only:
        return old
    preview.check_time(
        old["facts"],
        now=ctx["now"],
        same_day=old["day"] == ctx["day"],
        personal=ctx["profile"] == "personal",
    )
    if not context.valid_sky(old.get("weather")):
        raise ValueError("原天气预报已过期，请更新")
    return old


def crop_weather(sky, city, day, start, end):
    if (
        not sky
        or not context.valid_sky(sky)
        or sky["city"] != city
        or sky["day"] != day
        or sky["start"] > start
        or sky["end"] < end
    ):
        return None
    subset = [
        h
        for h in sky.get("hours", [])
        if minutes(h["time"]) < minutes(end) and minutes(h["time"]) + 60 > minutes(start)
    ]
    wet = any(h["rain"] >= 50 or h["code"] >= 51 for h in subset) if subset else None
    return dict(sky, hours=subset, start=start, end=end, wet=wet)


def change_summary(old, now):
    if not old:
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
        feedback_facts={},
    )


def restored(ctx, ident):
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


def undo(ctx, ident):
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
                for key in ("id", "last_change", "expires", "fetched_at"):
                    obj.pop(key, None)
        return view

    return business(before) == business(candidate)


class PlanTurn:
    """A provisional plan belongs to this request, never to the undo stack."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.candidate = None
        self.ready = False
        self.is_undo = False
        self.cards = {}
        self.failed = None

    def working(self, ident):
        if self.candidate and self.candidate["id"] == ident:
            return dict(self.ctx, current=self.candidate)
        return self.ctx

    def invalidate(self):
        # Keep the object addressable for a repair, but no longer publishable.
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
            effect="答复时自动生效，无需另点确认。若与本人委托不符，先用本次 id 更正或撤回。",
            changed=True,
        )

    def withdraw(self, ident):
        if self.candidate and ident == self.candidate["id"]:
            self.invalidate()
            self.candidate = None
            return dict(
                status="ok",
                changed=False,
                discarded=True,
                active=context.plan_view(self.ctx["current"]),
            )
        previous = restored(self.ctx, ident)
        if previous and any(
            self.ctx["limits"].get(flag) and previous.get(key)
            for key, flag in (("energy", "skip_forecast"), ("weather", "skip_weather"))
        ):
            raise ValueError("上一版引用了本轮不用的依据，可以按当前许可重算")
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
    # Do not silently replace a stated total when explicit legs disagree.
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
        if args.get("base_id") or not all(k in args for k in ("day", "start", "end")):
            raise ValueError("新排程需要日期和完整时段，不沿用旧版本")
        day = target(ctx, args["day"])
    # Old booleans did not encode a duration. Keep the old card intact, never
    # infer a permanent preference from it when editing.
    for tool in ("forecast", "weather"):
        original.pop("skip_" + tool, None)
        if args.get(tool + "_use") == "restore":
            original.pop(tool + "_use", None)
    changes = {
        k: v
        for k, v in args.items()
        if k
        not in (
            "action",
            "base_id",
            "day",
            "evidence",
            "forecast_id",
            "weather_id",
            "clear",
        )
        and (not k.endswith("_use") or v == "omit_plan")
    }
    if args.get("clear") and action != "edit":
        raise ValueError("clear 仅适用于 edit")
    for path in args.get("clear", []):
        remove_constraint(original, changes, path)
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


class Actions:
    def __init__(self, bot, ctx, turn, authorized, *, staged=False):
        self.bot, self.ctx, self.turn, self.authorized = bot, ctx, turn, authorized
        self.partial = None
        self.plan_turn = PlanTurn(ctx) if staged else None
        self.readable = {}
        self.versions = {}
        self.visible = {}

    def bind(self, snapshot):
        self.versions = dict(snapshot["versions"])
        sent = set(snapshot["user_turn_ids"])
        self.visible = {p["id"]: p for p in context.allowed_pairs(self.ctx) if p["id"] in sent}

    def preflight(self, calls):
        """Apply restrictions before the first read, regardless of proposal order."""
        from . import protocol

        # A sibling tool's output is not yet visible to the model. Never let
        # array order opt into a prediction that it has not had a chance to read.
        self.readable = context.subset(self.ctx, "forecast", "weather")
        for call in calls:
            fn = call["function"]
            if fn["name"] != "plan_activity":
                continue
            try:
                args = protocol.decode(fn["arguments"])
            except (ValueError, RecursionError):
                continue  # validation will reject it without executing
            if not isinstance(args, dict):
                continue
            scope = self.plan_turn.working(args.get("base_id")) if self.plan_turn else self.ctx
            current = scope.get("current") or {}
            prior = current.get("facts", {}) if args.get("action") == "edit" else {}
            for tool in ("forecast", "weather"):
                key = tool + "_use"
                if args.get(key, prior.get(key)) in ("omit_turn", "omit_plan"):
                    self.ctx["limits"]["skip_" + tool] = True

    def forecast_energy(self, target_day):
        ctx = self.ctx
        day = target(ctx, target_day)
        enabled = not ctx["limits"].get("skip_forecast")
        status = runtime.eligibility(ctx["diary"], day, entered=ctx["entered"], enabled=enabled)
        previous = ctx.get("forecast")
        if enabled and previous and previous["day"] == day and previous["status"] == status:
            return dict(context.energy_view(previous), cached=True)
        result = dict(id=token("f"), day=day, status=status)
        if status == "ok":
            try:
                result.update(
                    runtime.forecast(
                        ctx["diary"],
                        day,
                        entered=ctx["entered"],
                        folder=self.bot.folder,
                        backend=self.bot.backend,
                        explain=True,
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

    def plan_activity(self, **args):
        transaction = self.plan_turn
        ctx = transaction.working(args.get("base_id")) if transaction else self.ctx
        if transaction:
            transaction.invalidate()
            ctx = dict(ctx, **self.readable)
        if ctx["limits"].get("no_plan"):
            raise ValueError("本轮禁止更改计划")
        if args["action"] == "undo":
            if set(args) - {"action", "base_id", "evidence"}:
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
            ctx["diary"], day, entered=ctx["entered"], enabled=permitted("forecast")
        )
        required = []
        f = w = None
        old = ctx.get("current") if args["action"] == "edit" else None
        if status == "ok" and slot:
            f = ctx.get("forecast")
            if (not f or f["day"] != day) and old:
                f = old["energy"]
            if not f or f["day"] != day or f["status"] not in ("ok", "unavailable"):
                required.append(dict(tool="forecast_energy", target_day=day))
                f = None
        elif status == "already_reviewed":
            row = next(r for r in ctx["diary"] if r["day"] == day)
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
        for k, v in (("forecast_id", f), ("weather_id", w)):
            if args.get(k) and (not v or args[k] != v["id"]):
                raise ValueError("结果引用已过期或日期、时段不一致")
        defaults = ranking.for_ranking(dict(self.ctx) if transaction else self.ctx, facts)
        facts = {k: v for k, v in facts.items() if not k.startswith("_usual_")}
        facts.update(defaults)
        result = planning.plan(facts, f if f and f["status"] == "ok" else None, w)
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

    def update_diary_draft(self, **args):
        from . import drafts

        if self.ctx["limits"].get("no_diary"):
            raise ValueError("本轮未授权使用回顾")
        day = resolve_day(self.ctx, args["day"])
        observed = self.versions.get(day, "d0")
        if args.setdefault("base_version", observed) != observed:
            raise ValueError("请核对当前可见的草稿版本")
        pending = self.partial
        if pending is not None:
            self.partial = None
            pending.check(self.ctx, args)
        draft, issues = drafts.update(self.ctx, **args, repair=pending, visible=self.visible)
        failed = {e["index"] for e in issues}
        accepted = [op for i, op in enumerate(args["operations"]) if i not in failed]
        for op in accepted:
            if isinstance(op["evidence"], list):
                for ref in op["evidence"]:
                    if "turn_id" in ref:
                        pair = self.visible[ref["turn_id"]]
                        pair["fields"] = sorted(set(pair.get("fields", ())) | {op["field"]})
        self.versions[day] = draft["version"]
        if pending is None and issues:
            repair = drafts.PartialUpdate(draft, args["operations"], issues)
            if repair.pending:
                self.partial = repair
        result = dict(
            context.draft_view(self.ctx, draft),
            status="ok",
            ignored=issues,
            accepted_fields=[op["field"] for op in accepted],
            changed=draft["version"] != observed,
            saved=False,
        )
        if self.partial:
            result["retry_missing_parameters_only"] = list(self.partial.pending)
        return result

    def card_scope(self, base_id):
        if self.plan_turn and self.plan_turn.ready:
            if not self.plan_turn.candidate or base_id != self.plan_turn.candidate["id"]:
                raise ValueError("请核对本轮最新版本")
            return self.plan_turn.working(base_id), self.plan_turn.cards
        return self.ctx, self.ctx

    def preview_change(self, base_id, change, **params):
        ctx, cards = self.card_scope(base_id)
        entry = exact_plan(ctx, base_id)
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
            trace=[dict(id=base_id, params=entry["facts"])],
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

    def propose_feedback(self, base_id, choice, reason, feeling=None, evidence=None):
        ctx, cards = self.card_scope(base_id)
        entry = exact_plan(ctx, base_id, feedback_only=True)
        item = entry["plan"][choice]
        if not item:
            raise ValueError("当前没有这项活动")
        card = dict(
            id=token("a"),
            base_id=base_id,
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
    # This receipt belongs only to the current session. Never rebuild it from stored records.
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
    # Feedback on the backup cannot close the user's primary plan or change its time.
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

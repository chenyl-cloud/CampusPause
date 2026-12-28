"""Revisioned browser commands. No locks across model or weather requests."""

import json
import re
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from threading import RLock
from time import monotonic

from . import actions, context, drafts, forms, protocol, ranking
from .agent import Assistant
from .clock import local_now
from .runtime import day_value
from .state import invalidate, token
from .storage import Records
from .weather import CITIES

COMMANDS = {
    "consent": "enabled",
    "new": "",
    "chat": "text",
    "stop": "",
    "retry": "",
    "remember": "enabled",
    "diary_save": "day values",
    "diary_undo": "id day",
    "delete": "day confirmed",
    "feedback": "id confirmed",
    "apply": "id confirmed",
    "undo": "id",
    "preference": "action field value confirmed",
    "example": "name",
    "arrange": "values",
    "forecast": "values",
    "variant": "values",
    "trial": "values",
    "propose": "values",
    "settings": "values",
    "erase": "confirmed",
    "refresh": "id",
}


class Conflict(ValueError):
    pass


def settings(ctx, values):
    protocol.validate(
        values,
        protocol.obj(
            dict(
                city=protocol.choice(*CITIES),
                source=protocol.choice("clear", "rain", "off", "live"),
            )
        ),
    )
    if not values:
        raise ValueError("设置为空")
    allowed = ("live", "off") if ctx["profile"] == "personal" else ("clear", "rain", "off")
    if values.get("source", ctx["settings"]["source"]) not in allowed:
        raise ValueError("实时天气请使用个人空间，情景天气仅用于示例")
    if any(ctx["settings"][k] != v for k, v in values.items()):
        if (ctx.get("current") or {}).get("weather"):
            ctx["outdated"] = ctx["current"]["id"]
            ctx.update(current=None, feedback_card=None, preview=None)
        ctx.update(previous=None, weather=None, pending=None, retry=None)
        context.drop_sources(ctx, "get_weather")
        ctx["settings"].update(values)


class Service:
    def __init__(self, root, *, assistant=None, clock=local_now):
        self.records = Records(root)
        self.bot = assistant or Assistant()
        self.clock = clock
        self.cache = {}
        self.lock = RLock()
        self.requests = {}
        self.busy = set()

    def _load(self, owner, space):
        if space not in ("personal", "demo"):
            raise ValueError("请选择有效空间")
        key = owner, space
        now = self.clock()
        tick = monotonic()
        for pair in list(self.cache):
            if tick - self.cache[pair]["_access"] > 8 * 3600:
                del self.cache[pair]
        if key not in self.cache:
            if len(self.cache) >= 64:
                self.cache.pop(min(self.cache, key=lambda k: self.cache[k]["_access"]))
            if space == "personal":
                ctx = context.workspace(day=str(now.date()))
                saved = self.records.read(owner)
                if saved:
                    ctx.update(
                        {
                            k: saved[k]
                            for k in ("diary", "entered", "feedback", "origins")
                            if k in saved
                        }
                    )
                    ctx["remember"] = True
                    actions.refresh_forecast(self.bot, ctx)
                ctx["preferences"] = self.records.preferences(owner, now)
                ctx["preferences_enabled"] = bool(ctx["preferences"])
            else:
                ctx = context.workspace("demo")
            self.cache[key] = ctx
        ctx = self.cache[key]
        if ctx["settings"].get("history_window") != context.HISTORY_LIMIT:
            context.clear(ctx)
            ctx["settings"].update(online=False, history_window=context.HISTORY_LIMIT)
            ctx["revision"] = token("r")
        if context.expire_weather(ctx):
            ctx["revision"] = token("r")
        ctx["_access"] = tick
        if space == "personal":
            if ctx["day"] != str(now.date()):
                context.clear(ctx)
                ctx.update(day=str(now.date()), revision=token("r"))
                actions.refresh_forecast(self.bot, ctx)
            ctx["now"] = now.strftime("%H:%M")
            prefs = {k: v for k, v in ctx["preferences"].items() if ranking.valid(v, now)}
            if prefs != ctx["preferences"]:
                ctx.update(
                    preferences=prefs,
                    preferences_enabled=bool(prefs),
                    revision=token("r"),
                    retry=None,
                )
        return ctx

    def _view(self, ctx, space):
        data = {
            k: v
            for k, v in ctx.items()
            if k
            not in (
                "history",
                "limits",
                "retry",
                "epoch",
                "_access",
                "previous",
                "refresh_args",
                "diary_undo",
            )
        }
        yesterday = str(day_value(ctx["day"]) - timedelta(days=1))
        data.update(
            space=space,
            yesterday=yesterday,
            diary_yesterday=drafts.day_summary(ctx, yesterday),
            diary_today=drafts.day_summary(ctx, ctx["day"]),
            can_diary_undo=bool(ctx.get("diary_undo")),
            can_undo=bool(ctx["previous"] or (ctx.get("undo_empty") and ctx["current"])),
            can_retry=bool(ctx["retry"]),
            remote_available=bool(self.bot.provider),
            history_count=len(ctx["history"]),
            cities=list(CITIES),
            events=list(protocol.EVENTS),
            tasks=list(protocol.TASKS),
            preference_max_age=max(
                [0]
                + [
                    int(v["expires"] - self.clock().timestamp())
                    for v in ctx["preferences"].values()
                ]
            ),
        )
        return deepcopy(data)

    def read(self, owner, space):
        with self.lock:
            ctx = self._load(owner, space)
            other = (owner, "demo" if space == "personal" else "personal")
            if other in self.cache:
                previous = self.cache[other]
                context.clear(previous)
                previous["settings"]["online"] = False
                previous["revision"] = token("r")
            return self._view(ctx, space)

    def change(self, owner, body):
        if not isinstance(body, dict) or not isinstance(body.get("op"), str):
            raise ValueError("请求格式有误")
        space, op = body.get("space"), body["op"]
        if op not in COMMANDS or set(body) - {
            "op",
            "revision",
            "space",
            "request_id",
            *COMMANDS[op].split(),
        }:
            raise ValueError("不支持的操作或参数")
        rid = body.get("request_id")
        if rid is not None and (
            not isinstance(rid, str) or not re.fullmatch(r"[-_A-Za-z0-9]{12,96}", rid)
        ):
            raise ValueError("请求号无效")
        digest = sha256(json.dumps(body, sort_keys=True, allow_nan=False).encode()).hexdigest()
        with self.lock:
            original = self._load(owner, space)
            revision = original["revision"]
            key = owner, space, rid
            now = monotonic()
            self.requests = {k: v for k, v in self.requests.items() if v[2] > now}
            if rid and key in self.requests:
                a, b, _ = self.requests[key]
                if (a == digest or a is None) and revision == b:
                    return self._view(original, space)
                raise Conflict("操作编号已使用")
            if body.get("revision") != revision:
                raise Conflict("内容已更新，请核对最新状态")
            ctx = deepcopy(original)
            token_key = (owner, space, revision)
            external = op in ("chat", "retry", "arrange", "variant", "refresh")
            if external and token_key in self.busy:
                raise Conflict("上一条请求仍在进行")
            if external:
                self.busy.add(token_key)

        def authorized():
            with self.lock:
                return (
                    self.cache.get((owner, space)) is original
                    and original["revision"] == revision
                    and (space == "demo" or str(self.clock().date()) == ctx["day"])
                )

        try:
            result = self._execute(ctx, op, body, authorized)
            ephemeral = result if result and result.get("private") else None
            with self.lock:
                if not authorized():
                    raise Conflict("本次请求已被更新的操作取代")
                if space == "personal":
                    now = self.clock()
                    ctx["now"] = now.strftime("%H:%M")
                    current = ctx.get("current")
                    if current and current["id"] != (original["current"] or {}).get("id"):
                        try:
                            actions.exact_plan(ctx, current["id"])
                            if any(not ranking.valid(p, now) for p in ctx["preferences"].values()):
                                raise ValueError("偏好已过期")
                        except ValueError as exc:
                            raise Conflict("计划依据或时段已过期，请重新核对") from exc
                    diary_changed = (
                        ctx["diary"] != original["diary"] or ctx["origins"] != original["origins"]
                    )
                    if op == "erase":
                        self.records.save_preferences(owner, {}, self.clock(), erase=True)
                    elif op == "preference" and ctx["preferences"] != original["preferences"]:
                        self.records.save_preferences(owner, ctx["preferences"], self.clock())
                    elif op == "remember" and not ctx["remember"]:
                        self.records.remove(owner)
                    elif ctx["remember"] and (
                        op in ("diary_save", "diary_undo", "delete", "remember", "feedback")
                        or (op == "chat" and diary_changed and not ephemeral)
                    ):
                        self.records.save(owner, ctx)
                ctx.update(revision=token("r"), _access=monotonic())
                self.cache[owner, space] = ctx
                if rid:
                    if len(self.requests) >= 4096:
                        self.requests.pop(next(iter(self.requests)))
                    self.requests[key] = (
                        None if ephemeral else digest,
                        ctx["revision"],
                        monotonic() + 120,
                    )
                view = self._view(ctx, space)
                if ephemeral:
                    if ephemeral.get("ephemeral_plan"):
                        view["current"] = deepcopy(ephemeral["ephemeral_plan"])
                    view["turns"].append({k: v for k, v in ephemeral.items() if k != "ephemeral_plan"})
                return view
        except ValueError:
            if not authorized():
                raise Conflict("会话已切换，旧结果已丢弃") from None
            raise
        finally:
            if external:
                with self.lock:
                    self.busy.discard(token_key)

    def _execute(self, ctx, op, body, authorized):
        ctx.pop("notice", None)
        if op != "retry":
            ctx["retry"] = None
        if op != "refresh":
            ctx.pop("refresh_args", None)
            ctx.pop("refresh_id", None)
        if op == "consent":
            flag = body.get("enabled")
            if type(flag) is not bool or flag and not self.bot.provider:
                raise ValueError("需要先配置 DeepSeek")
            if not flag:
                context.clear(ctx)
            ctx["settings"]["online"] = flag
        elif op == "new":
            context.clear(ctx)
            actions.refresh_forecast(self.bot, ctx)
        elif op == "stop":
            ctx["notice"] = "已停止后续请求，已发往服务的内容无法撤回。"
        elif op == "diary_save":
            res = drafts.form_save(ctx, body)
            actions.refresh_forecast(self.bot, ctx)
            if res["changed"]:
                ctx["notice"] = (
                    "回顾已更新并保存到本机。" if ctx["remember"] else "回顾已更新（当前会话有效）。"
                )
        elif op == "diary_undo":
            drafts.undo_change(ctx, undo_id=body.get("id"), day=body.get("day"))
            actions.refresh_forecast(self.bot, ctx)
            ctx["notice"] = "已撤回上次状态更新。"
        elif op == "refresh":
            if not ctx.get("refresh_id") or ctx["refresh_id"] != body.get("id"):
                raise ValueError("原操作已过期")
            self._refresh(ctx, authorized)
        elif op == "delete":
            day = body.get("day")
            if body.get("confirmed") is not True or not any(r["day"] == day for r in ctx["diary"]):
                raise ValueError("请核对要删除的记录")
            ctx["diary"] = [r for r in ctx["diary"] if r["day"] != day]
            ctx["origins"].pop(day, None)
            ctx["entered"].pop(day, None)
            ctx["last_diary_change"] = None
            invalidate(ctx, day)
            actions.refresh_forecast(self.bot, ctx)
            ctx["notice"] = "已删除该日回顾。"
        elif op == "undo":
            actions.undo(ctx, body.get("id"))
            if not ctx["current"]:
                ctx["notice"] = "已撤销，本轮之前没有安排。"
        elif op in ("feedback", "apply"):
            if body.get("confirmed") is not True:
                raise ValueError("请在卡片核对后确认")
            if op == "feedback":
                actions.feedback(ctx, body.get("id"))
            else:
                actions.apply_trial(self.bot, ctx, body.get("id"), authorized)
        elif op == "chat":
            return self.bot.send(ctx, body.get("text"), still_authorized=authorized)
        elif op == "retry":
            if not ctx.get("retry"):
                raise ValueError("没有可重试的结果")
            self.bot.send(ctx, ctx["retry"]["text"], retry=True, still_authorized=authorized)
        elif op == "settings":
            settings(ctx, body.get("values"))
        elif op == "example":
            if ctx["profile"] == "personal":
                raise ValueError("请先进入示例空间")
            ctx.clear()
            ctx.update(forms.example(self.bot, body.get("name")))
        elif op in ("arrange", "variant", "forecast", "trial", "propose"):
            args = body.get("values")
            if not isinstance(args, dict):
                raise ValueError("请核对表单")
            forms.structured(self.bot, ctx, op, args, authorized)
        elif op == "preference":
            ctx["notice"] = ranking.action(ctx, body, self.clock())
        elif op == "remember":
            if ctx["profile"] != "personal" or type(body.get("enabled")) is not bool:
                raise ValueError("仅支持个人空间")
            ctx["remember"] = body["enabled"]
        elif op == "erase":
            if ctx["profile"] != "personal" or body.get("confirmed") is not True:
                raise ValueError("请确认要清除个人数据")
            fresh = context.workspace(day=ctx["day"], now=ctx["now"])
            ctx.clear()
            ctx.update(fresh)

    def _refresh(self, ctx, authorized):
        try:
            forms.structured(self.bot, ctx, "arrange", ctx["refresh_args"], authorized)
        except ValueError:
            ctx["notice"] = "回顾已更新，原安排未能重算，请核对条件。"
            return
        ctx.pop("refresh_args", None)
        ctx.pop("refresh_id", None)
        ctx["notice"] = "已按最新状态重新核算安排。"

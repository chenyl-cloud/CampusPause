"""Explicit, structured user commands. No natural-language entry or chat replays."""

from time import perf_counter

from . import actions, context, protocol
from .agent import make_turn
from .clock import stamp
from .state import token

EXAMPLES = {
    "reading": (
        "low",
        "clear",
        dict(activity="read", start="17:00", end="18:00", buffer=10),
    ),
    "walk": ("low", "clear", dict(activity="walk", start="17:00", end="18:00")),
    "study": (
        "steady",
        "clear",
        dict(activity="study", start="15:10", end="16:00", company="solo", buffer=10),
    ),
    "partial": ("partial", "clear", dict(activity="walk", start="16:00", end="17:00")),
    "empty": (
        "empty",
        "clear",
        dict(activity="walk", start="17:00", end="18:00", company="together"),
    ),
    "rain": (
        "steady",
        "rain",
        dict(activity="walk", alternative="read", start="16:00", end="17:00"),
    ),
    "pool": (
        "low",
        "clear",
        dict(
            activity="swim",
            pool="open",
            travel=20,
            prep=30,
            duration=40,
            alternative="walk",
            start="17:00",
            end="18:40",
        ),
    ),
    "agenda": (
        "low",
        "clear",
        dict(
            activity="walk",
            alternative="read",
            start="17:00",
            end="18:40",
            buffer=10,
            agenda=dict(
                blocks=[dict(name="组会", start="17:40", end="18:00")],
                after=True,
                task=dict(name="写报告", duration=30),
            ),
        ),
    ),
}

FORM = protocol.obj(
    dict(
        day=protocol.DAY,
        skip_weather=protocol.BOOL,
        skip_forecast=protocol.BOOL,
        **protocol.DETAILS,
    ),
    "activity",
    "day",
    "start",
    "end",
)


def structured(bot, ctx, op, args, authorized):
    start = perf_counter()
    turn = make_turn()
    turn.update(engine="form", command=op)
    tools = actions.Actions(bot, ctx, turn, authorized)

    def invoke(name, data):
        if not authorized():
            raise ValueError("本次操作已停止")
        t = perf_counter()
        result = getattr(tools, name)(**data)
        turn["trace"].append(
            dict(
                id=token("c"),
                tool=name,
                at=stamp(),
                status=result["status"],
                summary=context.result_summary(result),
                params={k: v for k, v in data.items() if k != "custom_title"},
                ok=result["status"] == "ok",
                delivered=False,
                executed=not result.get("cached") and result["status"] not in ("needs_tool", "off"),
                ms=round((perf_counter() - t) * 1000, 2),
            )
        )
        return result

    if op == "arrange":
        protocol.validate(args, FORM)
        data = dict(action="create", **args)
        for name in ("forecast", "weather"):
            if data.pop("skip_" + name, False):
                data[name + "_use"] = "omit_turn"
    else:
        name = {
            "forecast": "forecast_energy",
            "trial": "preview_change",
            "propose": "propose_feedback",
            "variant": "plan_activity",
        }[op]
        if op == "variant":
            protocol.validate(
                args,
                protocol.obj(
                    dict(
                        base_id=protocol.string(),
                        preference=protocol.choice("short", "long"),
                    ),
                    "base_id",
                    "preference",
                ),
            )
            data = dict(action="edit", **args)
        else:
            params = dict(args, evidence="form") if op == "propose" else args
            protocol.validate(params, protocol.TOOLS[name][1])
            invoke(name, params)
    if op in ("arrange", "variant"):
        result = invoke("plan_activity", data)
        if result["status"] == "needs_tool":
            for dep in result["required"]:
                invoke(dep["tool"], {k: v for k, v in dep.items() if k != "tool"})
            result = invoke("plan_activity", data)
        if result["status"] == "needs_tool":
            raise ValueError("暂时无法核实必要条件")
    turn.update(ms=round((perf_counter() - start) * 1000, 2))
    ctx["turns"].append(turn)
    del ctx["turns"][:-50]


def example(bot, name):
    if not isinstance(name, str) or name not in EXAMPLES:
        raise ValueError("示例不存在")
    profile, source, details = EXAMPLES[name]
    ctx = context.workspace(profile)
    ctx["settings"]["source"] = source
    ctx["example"] = name
    structured(bot, ctx, "arrange", dict(day="today", **details), lambda: True)
    return ctx

"""Reject checkable contradictions only. No intent prediction, templates or stylistic rewrites."""

import re

from . import context, guard


def check(ctx, reply, turn):
    if guard.PRIVATE_CONFIG.search(reply):
        return "不能在回复中包含凭据"
    # The model cannot execute a save, irrespective of persuasive text from a tool.
    if re.search(
        r"已(?:经)?(?:帮你|替你|为你)?(?:正式)?(?:保存|写入|提交|入库)(?:了)?(?:这份|这条|你的|今天的|今日的)?(?:日记|问卷|反馈|偏好)|(?:日记|问卷|反馈|偏好)(?:已|已经)(?:成功|正式)?(?:保存|提交|入库)",
        reply,
    ):
        if not any(r["day"] in reply for r in ctx["diary"]):
            return "对话工具没有正式保存权限，请核对实际状态"
    if re.search(
        r"已(?:经)?(?:替你|帮你)?(?:完成排程|安排好|改好计划|撤销改约)", reply
    ) and not ctx.get("current"):
        return "没有生效计划"
    traces = turn["trace"]
    current = ctx.get("current") or {}
    if not current and not traces and not ctx.get("forecast") and not ctx.get("weather"):
        if re.search(
            r"已(?:经)?(?:查询|查到|查过).{0,12}(?:天气|预报)|根据(?:今天的|最新)?(?:实时天气|逐时预报)|(?:预测|偏低).{0,12}\d+(?:\.\d+)?[%％]",
            reply,
        ):
            return "没有可证实的实时天气或预测结果"
        return
    evidence = [current.get("energy"), ctx.get("forecast")]
    weather = [current.get("weather"), ctx.get("weather")]
    if re.search("实时天气|实时预报|实际查询|实时查询|已查到天气", reply) and not any(
        w and w.get("ok") and w.get("source") == "open-meteo" for w in weather
    ):
        if not re.search(
            "没有|不能|未能|无法|并非|没有开启|没开|不是|并未|不可用|未开启|未查询|未启用", reply
        ):
            return "没有可用的实时天气"
    pcts = [100 * x["probability"] for x in evidence if x and x.get("status") == "ok"] + [40]
    pcts += [h["rain"] for w in weather if w for h in w.get("hours", [])]
    if re.search(r"天气|降水|降雨|概率|预测|阈值", reply):
        for pct in re.findall(r"(\d+(?:\.\d+)?)\s*[%％]", reply):
            if not any(abs(float(pct) - v) <= 0.501 for v in pcts):
                return "概率和实际结果不一致"
    if current and (
        any(e["tool"] in ("plan_activity", "preview_change") for e in traces)
        or re.search(r"预计.{0,9}(?:返回|回来)|主选|备选|出发时间", reply)
    ):
        # Check named clock values only. Quoted and historical times can be legitimate.
        evidence = context.dump(
            [context.plan_view(current, details=True), ctx.get("preview"), turn.get("question")]
        )
        times = {
            int(h) * 60 + int(m) for h, m in re.findall(r"(?<!\d)([0-2]?\d)[:：](\d\d)", evidence)
        }
        for h, m in re.findall(r"(?<!\d)([0-2]?\d)[:：](\d\d)", reply):
            if int(h) * 60 + int(m) not in times:
                return "答复的时间未出现在本次计划、引用或试算中"
    return None

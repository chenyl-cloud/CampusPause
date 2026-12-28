"""Reject checkable contradictions only. No intent prediction, templates or stylistic rewrites."""

import re

from . import guard

# A number in the user's quote cannot authorize a numerical claim. The model
# can still discuss the quote without reasserting the unsupported percentage.
UNVERIFIED = "没有支持这项说法的工具结果。若在辨析引文，说明为何不能证实，不复述未经证实的比例。"


def bound_return_error(plan, text):
    """Check numeric claims explicitly attached to the primary or alternative.

    Do not infer an activity or an intent, or constrain unrelated prose.
    """
    parts = re.split(r"(首选|主选|主方案|备选|备份方案)", text)
    for label, clause in zip(parts[1::2], parts[2::2]):
        part = re.split(r"[。！？\n；;]", clause[:72], maxsplit=1)[0]
        expected = plan.get("backup" if label.startswith("备") else "first")
        clock = re.search(r"(?<!\d)([0-2]?\d)[:：](\d\d)\s*(?:前后|左右)?(?:回到|返回|回来)", part)
        if clock and (not expected or f"{int(clock[1]):02d}:{clock[2]}" != expected["return_at"]):
            return "请按当前主备各自的返回时刻解释"
        duration = re.search(r"(?:净时长|活动时长|净活动)\s*(?:是|为|约)?\s*(\d+)\s*分钟", part)
        if duration and (not expected or int(duration[1]) != expected["duration"]):
            return "请使用该选项的活动净时长"
    return None


def proof(ctx, turn):
    """An explanation-only retry refers to the same original execution."""
    if turn.get("retry_of"):
        return next((r for r in reversed(ctx["turns"]) if r["id"] == turn["retry_of"]), turn)
    return turn


def verified_change(ctx, receipt):
    pub = receipt.get("publication")
    if (
        not pub
        or pub["id"] != (ctx.get("current") or {}).get("id")
        or pub["id"] == pub["previous_id"]
    ):
        return False
    return any(
        r["tool"] == "plan_activity"
        and r.get("committed")
        and r["executed"]
        and r["ok"]
        and r.get("committed_id") == pub["id"]
        and r["summary"].get("id") == pub["proposed_id"]
        for r in receipt["trace"]
    )


def result_claim(ctx, text, receipt):
    """Check only explicit claims about a named measurement, never free-floating numbers."""
    active = ctx.get("current") or {}
    limits = ctx.get("limits", {})
    f = None if limits.get("skip_forecast") else ctx.get("forecast") or active.get("energy")
    w = None if limits.get("skip_weather") else ctx.get("weather") or active.get("weather")

    def fetched(tool, record):
        return record and any(
            row["tool"] == tool
            and row["ok"]
            and row["executed"]
            and row["summary"].get("id") == record["id"]
            for row in receipt["trace"]
        )

    if re.search(r"(?:已经?|刚刚?)(?:帮你|为你)?(?:重新)?查(?:询|到|过).{0,10}(?:天气|预报)", text):
        if not fetched("get_weather", w) or w.get("source") != "open-meteo":
            return "这次没有新取得实时天气，区分复用、模拟和实查"
    if re.search(r"(?:实时天气|实时预报)(?:显示|为|是)|根据实时天气", text):
        if not w or not w["ok"] or w["source"] != "open-meteo":
            return "没有可用的实时天气"
    if re.search(r"(?:已经?|刚刚?)(?:帮你|为你)?(?:重新)?(?:预测了|完成预测|算出.{0,6}精力)", text):
        if not fetched("forecast_energy", f):
            return "这次未新计算预测，已得结果只能说明沿用"
    # Two distinct metrics. The decision threshold is never a measurement.
    for pattern, value in (
        (
            r"(?:精力偏低|偏低|预测)(?:的)?(?:预测)?(?:概率|可能性)?",
            100 * f["probability"] if f and f.get("status") == "ok" else None,
        ),
        (
            r"(?:最高|最大)?(?:降水|降雨)概率(?:最高|最大)?",
            max((h["rain"] for h in w.get("hours", [])), default=None)
            if w and w.get("ok")
            else None,
        ),
    ):
        m = re.search(
            pattern + r"\s*(?:就是|是|为|约为|约|[:：])?\s*(\d{1,3}(?:\.\d+)?)\s*[%％]", text
        )
        if m and (value is None or abs(float(m[1]) - value) > 0.501):
            return UNVERIFIED
    return None


def check(ctx, reply, turn):
    if re.search(r"<[/]?(?:[｜|]+DSML[｜|]+|tool_calls?\b|function_calls?\b)", reply, re.I):
        return "仅用自然语言说明实际结果，不要把调用协议当成回答或声称它已执行"
    if guard.PRIVATE_CONFIG.search(reply):
        return "不能在回复中包含凭据"
    text = guard.unquoted(reply.replace("**", "")).strip()
    # None of the six model tools owns a user confirmation event.
    if re.search(
        r"已(?:经)?(?:帮你|替你|为你)?(?:正式)?(?:保存|写入|提交|入库)(?:了)?(?:这份|这条|你的|今天的|今日的)?(?:日记|问卷|反馈|偏好)|(?:日记|问卷|反馈|偏好)已经?(?:成功|正式)?(?:保存|提交|入库)",
        text,
    ):
        return "本次对话没有正式保存权限，请核对实际状态"
    receipt = proof(ctx, turn)
    if re.search(
        r"已经?(?:替你|帮你|为你)?(?:完成排程|安排好|改好计划|撤销改约|把.{0,6}(?:时间|安排|计划|时段)改成)|(?:^|[，。！\n])(?:[\u4e00-\u9fff]{0,5}安排好了|(?:计划|安排)(?:改|换|排)好了|排好了)",
        text,
    ):
        if not verified_change(ctx, receipt):
            return "本轮没有生效的计划变化，请区分已有安排、试算与新改动"
    if issue := result_claim(ctx, text, receipt):
        return issue
    current = ctx.get("current")
    if not current:
        return None
    # A hypothetical trial never replaces a deadline explicitly labelled as current.
    if not ctx.get("preview") or text.startswith(("现在", "当前")):
        deadline = re.match(
            r"(?:现在的?|当前的?)?\s*最晚返回(?:时间|时刻)?\s*(?:是|为|[:：])?\s*(\d{1,2})[:：](\d{2})(?!\d)",
            text,
        )
        if deadline and f"{int(deadline[1]):02d}:{deadline[2]}" != current["plan"]["end"]:
            return "最晚返回时间取当前 end，finish_by 只是扣除预留后的活动边界"
    if ctx.get("preview"):
        return None
    if not text.startswith(("如果", "假如", "之前", "原来")):
        if issue := bound_return_error(current["plan"], text):
            return issue
    if verified_change(ctx, receipt):
        estimate = re.match(r"预计\s*(\d{1,2})[:：](\d{2})(?:回来|返回)", text)
        if (
            estimate
            and f"{int(estimate[1]):02d}:{estimate[2]}" != current["plan"]["first"]["return_at"]
        ):
            return "按主选实际返回时间核对"
    return None

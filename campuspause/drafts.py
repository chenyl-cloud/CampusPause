"""A session draft is separate from a confirmed diary. Evidence is deliberately ephemeral."""

from copy import deepcopy
from unicodedata import numeric

from . import guard
from .runtime import BINS, FIELDS, validate_diary
from .scale import bucket
from .state import invalidate, resolve_day, token


def begin(ctx, day, version):
    day = resolve_day(ctx, day)
    if day > ctx["day"]:
        raise ValueError("回顾只接受今天或昨天")
    existing = ctx["drafts"].get(day)
    if version != (existing or {}).get("version", "d0"):
        raise ValueError("草稿已更新，请使用新版本")
    if existing:
        return deepcopy(existing)
    data = next((r for r in ctx["diary"] if r["day"] == day), {})
    answers = {k: data[k] for k in FIELDS if k in data}
    return dict(
        day=day,
        version="d0",
        state="active",
        answers=answers,
        sources={k: ctx["origins"].get(day, {}).get(k, "explicit") for k in answers},
        suggestions={},
        fragments={},
        skipped=[],
        conflicts={},
        focus=None,
        last_user_fields=[],
    )


CONTENT = (
    "answers",
    "sources",
    "suggestions",
    "fragments",
    "conflicts",
    "skipped",
    "focus",
    "state",
    "last_user_fields",
)


def retire(ctx, day, fields, removed=()):
    """Retain a narrative for discussion, never as evidence for a superseded answer."""
    if not fields:
        return
    purge = set()
    for pair in ctx["history"]:
        if pair["subject_day"] == day:
            pair["stale"] = sorted(set(pair.get("stale", ())) | set(fields))
            if set(pair.get("fields", ())) & set(removed):
                purge.add(pair["id"])
    if purge:
        ctx["history"] = [p for p in ctx["history"] if p["id"] not in purge]
        ctx["turns"] = [p for p in ctx["turns"] if p["id"] not in purge]
        ctx["history_clipped"] = True


def publish(ctx, d):
    before = ctx["drafts"].get(d["day"])
    if before and all(d[key] == before[key] for key in CONTENT):
        return before
    if before:
        keys = ("answers", "sources", "fragments", "conflicts", "suggestions")
        removed = {
            k
            for k in FIELDS
            if any(k in before[g] for g in keys) and not any(k in d[g] for g in keys)
        }
        changed = {k for k in FIELDS if any(d[g].get(k) != before[g].get(k) for g in keys)}
        changed.update(set(d["skipped"]) - set(before["skipped"]))
        retire(ctx, d["day"], changed, removed)
    d["missing"] = [k for k in FIELDS if k not in d["answers"] or k in d["conflicts"]]
    d["can_save"] = "q4" in d["answers"] and not d["conflicts"] and d["state"] == "active"
    d["version"] = token("d")
    ctx["drafts"][d["day"]] = d
    ctx["focus_day"] = d["day"] if d["state"] == "active" else None
    return d


def valid(field, v):
    if field not in FIELDS or type(v) is not int or not 1 <= v <= (6 if field in BINS else 5):
        raise ValueError("请检查量表档位")
    return v


def answer(d, k, v, source):
    valid(k, v)
    d["answers"][k] = v
    d["sources"][k] = source
    for group in ("fragments", "suggestions", "conflicts"):
        d[group].pop(k, None)
    if k in d["skipped"]:
        d["skipped"].remove(k)


def forget(d, k):
    for group in ("answers", "sources", "fragments", "suggestions", "conflicts"):
        d[group].pop(k, None)
    if k in d["last_user_fields"]:
        d["last_user_fields"].remove(k)
    if d["focus"] == k:
        d["focus"] = None


def evidence(op, text, visible, day):
    supplied = op["evidence"]
    refs = supplied if isinstance(supplied, list) else [dict(quote=supplied)]
    current = []
    for ref in refs:
        if "turn_id" not in ref:
            current.append(guard.exact(ref["quote"], text))
        else:
            pair = visible.get(ref["turn_id"])
            if not pair or pair["subject_day"] != day or op["field"] in pair.get("stale", ()):
                raise ValueError("历史依据不在同日授权窗口内或已失效")
            guard.exact(ref["quote"], guard.unquoted(pair["user"]))
    if not current and (op["op"] in ("adjust", "skip", "remove") or guard.private_turn(text)):
        raise ValueError("此操作需本轮本人依据")
    if op["op"] not in ("remove", "skip") and any(guard.refused(q, text) for q in current):
        raise ValueError("拒记的内容已略过")
    return [ref["quote"] for ref in refs]


def cites_score(quote, value):
    """A pending candidate needs a matching score, not a digit inside another amount."""
    q = "".join(guard.normalize(quote).split()).replace("两", "二")
    for i, ch in enumerate(q):
        if numeric(ch, None) != value or (i and q[i - 1].isnumeric()):
            continue
        tail = q[i + 1 :]
        if not tail or tail[0] in ",。.!?、，！？" and not tail[1:2].isnumeric():
            return True
        if tail.startswith("分") and not tail.startswith("分钟"):
            return True
    return False


def apply_one(d, op, text, seen, focus, visible):
    k, action = op["field"], op["op"]
    v = op.get("value")
    quotes = evidence(op, text, visible, d["day"])
    if action in ("remove", "skip"):
        if "value" in op:
            raise ValueError("跳过与移除不接受数值")
        if action == "remove":
            forget(d, k)
        else:
            d["suggestions"].pop(k, None)
        if k not in d["skipped"]:
            d["skipped"].append(k)
        return
    if op.get("source", "suggested" if action == "suggest" else "explicit") != (
        "suggested" if action == "suggest" else "explicit"
    ):
        raise ValueError("来源与动作不一致")
    if action == "suggest" and v is None:
        raise ValueError("建议也要由你提供 value（1 至 5），unit=score，待本人确认")
    if action == "fragment":
        if (
            k not in BINS
            or op.get("scope", "fragment") != "fragment"
            or op.get("unit", "minutes") != "minutes"
        ):
            raise ValueError("片段只接受单次活动分钟")
        bucket(v)
        parts = d["fragments"].setdefault(k, [])
        if len(parts) >= 12:
            raise ValueError("有多段活动，请核对全天总量")
        parts.append(v)
        return
    if op.get("scope", "day") != "day":
        raise ValueError("请将单次活动作为待核片段")
    if action == "suggest":
        if (
            k not in ("q3", "q5")
            or k in d["answers"]
            or k in d["skipped"]
            or op.get("unit", "score") != "score"
        ):
            raise ValueError("这项不接受对话建议")
        d["suggestions"][k] = valid(k, v)
        return
    if action == "set" and k in d["suggestions"]:
        # Keep an unconfirmed candidate apart from the student's own score.
        # Validate the supplied value only. Never infer a score from the narrative.
        if not any(cites_score(q, v) for q in quotes):
            raise ValueError("待选项仍未确认。改为本人自报须引用本人说出的分数，补充描述不算采纳")
    if action == "adjust":
        if (
            k in seen
            or k not in d["answers"]
            or k in d["conflicts"]
            or not v
            or op.get("unit", "step") not in ("step", "bin" if k in BINS else "score")
        ):
            raise ValueError("相对调整需有明确旧值，unit=step，value 为带方向的非零档差")
        v = d["answers"][k] + v
    elif k in BINS:
        if op.get("unit") == "minutes" and op.get("scope") == "day":
            v = bucket(v)
        elif op.get("unit") != "bin":
            raise ValueError("全天总分钟必须同时指定 unit=minutes、scope=day。本人选档用 unit=bin")
    elif op.get("unit", "score") != "score":
        raise ValueError("四项量表只接受分数")
    valid(k, v)
    # A set accompanied by an explicit request to clarify this same field
    # leaves the previous answer in place. A correction without that request
    # is a normal replacement. Relative edits already have an unambiguous base.
    previous = d["answers"].get(k)
    check_again = action == "set" and focus == k and previous is not None
    if (k in seen or check_again) and previous != v:
        d["conflicts"][k] = [previous, v]
    else:
        answer(d, k, v, "explicit")
        if k not in seen:
            seen.append(k)


def update(
    ctx,
    day,
    base_version,
    operations,
    *,
    text,
    focus=None,
    state="active",
    repair=None,
    visible=None,
):
    d = begin(ctx, day, base_version)
    issues = []
    seen = []
    accepted = 0
    for i, item in enumerate(operations):
        try:
            apply_one(d, item, text, seen, focus, visible or {})
            accepted += 1
        except ValueError as e:
            issues.append(dict(index=i, field=item["field"], reason=str(e)))
    if not accepted and (issues or (state == d["state"] and focus in (None, "none", d["focus"]))):
        raise ValueError(
            issues[0]["reason"] if issues else "草稿无变化。请让本人在原卡确认，无需更新草稿。"
        )
    if seen:
        d["last_user_fields"] = seen
    d["focus"] = focus if focus != "none" else None
    if d["focus"] in d["skipped"]:
        d["focus"] = None
    d["state"] = state
    if repair:
        repair.restore_order(d, issues)
    return publish(ctx, d), issues


class PartialUpdate:
    """A single turn may fill omitted parameters only on failed, unambiguous operations."""

    def __init__(self, draft, operations, ignored):
        self.day = draft["day"]
        self.version = draft["version"]
        self.pending = {}
        self.order = []
        self.repaired = set()
        failed = {x["index"] for x in ignored}
        for i, op in enumerate(operations):
            field = op["field"]
            if i not in failed:
                if op["op"] in ("set", "adjust"):
                    self.order.append(field)
                continue
            if sum(other["field"] == field for other in operations) != 1:
                continue
            if (op["op"] == "suggest" and "value" not in op) or (
                op["op"] == "set"
                and "value" in op
                and field in BINS
                and ("unit" not in op or (op["unit"] == "minutes" and "scope" not in op))
            ):
                self.pending[field] = op
                if op["op"] == "set":
                    self.order.append(field)

    def check(self, ctx, args):
        fields = set()
        if resolve_day(ctx, args["day"]) != self.day or args["base_version"] != self.version:
            raise ValueError("补充参数只能引用刚返回的草稿版本")
        for op in args["operations"]:
            field = op["field"]
            original = self.pending.get(field)
            if (
                not original
                or field in fields
                or any(op.get(k) != v for k, v in original.items() if k != "source")
            ):
                raise ValueError("只能补足被忽略项缺少的参数，不可改动原值、依据或重复提交")
            fields.add(field)
        if not fields:
            raise ValueError("本轮草稿已更新")
        self.repaired = fields
        draft = ctx["drafts"][self.day]
        args.update(state=draft["state"], focus=draft["focus"])

    def restore_order(self, draft, ignored):
        valid = self.repaired - {item["field"] for item in ignored}
        fields = [
            k
            for k in self.order
            if (k not in self.pending or k in valid)
            and k in draft["answers"]
            and k not in draft["conflicts"]
        ]
        if fields:
            draft["last_user_fields"] = list(dict.fromkeys(fields))


def edit(ctx, body):
    d = begin(ctx, body.get("day"), body.get("version"))
    action = body.get("action")
    k = body.get("field")
    if action in ("accept", "reject"):
        if k not in d["suggestions"]:
            raise ValueError("该建议已过期")
        if action == "accept":
            answer(d, k, d["suggestions"][k], "accepted")
        else:
            d["suggestions"].pop(k)
            if k not in d["skipped"]:
                d["skipped"].append(k)
    elif action == "form":
        values = body.get("values")
        if not isinstance(values, dict) or not values or set(values) - set(FIELDS):
            raise ValueError("请核对表单项目")
        for field, v in values.items():
            if v is None:
                forget(d, field)
            else:
                answer(d, field, v, "manual")
        d["last_user_fields"] = [k for k, v in values.items() if v]
        d["state"] = "active"
    elif action in ("pause", "resume"):
        d["state"] = "paused" if action == "pause" else "active"
    elif action == "discard":
        ctx["drafts"].pop(d["day"], None)
        ctx["focus_day"] = None
        retire(ctx, d["day"], FIELDS, FIELDS)
        return
    else:
        raise ValueError("请核对草稿操作")
    publish(ctx, d)


def save(ctx, body):
    if body.get("confirmed") is not True:
        raise ValueError("请核对草稿后保存")
    d = begin(ctx, body.get("day"), body.get("version"))
    if not d.get("can_save"):
        raise ValueError("请先核对身体精力和冲突项")
    day = d["day"]
    row = dict(day=day, **d["answers"])
    diary = [r for r in ctx["diary"] if r["day"] != day] + [row]
    validate_diary(diary)
    ctx["diary"] = sorted(diary, key=lambda r: r["day"], reverse=True)
    ctx["entered"][day] = ctx["day"]
    ctx["origins"][day] = d["sources"].copy()
    del ctx["drafts"][day]
    retire(ctx, day, FIELDS)
    ctx["focus_day"] = None
    invalidate(ctx, day)
    return day

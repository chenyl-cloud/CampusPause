"""Six clean capabilities shared by model tool calls and local forms."""

import json

from .clock import minutes
from .planning import ACTIVITIES, CATALOG
from .runtime import FIELDS
from .schedule import EVENTS, TASKS
from .weather import CITIES


def obj(props, *required):
    return dict(
        type="object",
        properties=props,
        required=list(required),
        additionalProperties=False,
    )


def choice(*values):
    return dict(type="string", enum=list(values))


def array(item, n=12):
    return dict(type="array", items=item, maxItems=n)


def string(n=80):
    return dict(type="string", minLength=1, maxLength=n)


def integer(low=0, high=720):
    return dict(type="integer", minimum=low, maximum=high)


def describe(schema, help_text):
    return dict(schema, description=help_text)


BOOL = {"type": "boolean"}
TIME = describe(string(5), "HH:MM，同一天 24 小时制")
DAY = describe(string(10), "today / tomorrow / yesterday 或 YYYY-MM-DD")
WINDOW = {"start": TIME, "end": TIME}
CREATE_WINDOW = "create 需要提供 day、start、end 表示完整空档。agenda.blocks 只填其中被占用的固定事项。"
BLOCK = obj(dict(name=choice(*EVENTS), **WINDOW), "name", "start", "end")
TASK = obj(dict(name=choice(*TASKS), duration=integer(1), before=BOOL), "name", "duration")
AGENDA = obj(dict(blocks=array(BLOCK, 8), task=TASK, before=BOOL, after=BOOL, prefer_before=BOOL))
COSTS = dict(
    travel=describe(integer(), "往返总分钟，明确原地用 0"),
    prep=describe(integer(), "活动前后准备合计分钟"),
    duration=describe(integer(1), "指定不含路程的净时长，不固定时省略"),
    legs=describe(
        obj({k: integer() for k in ("outbound", "inbound", "before", "after")}),
        "分段耗时：去程 outbound、返程 inbound、事前 before、事后 after",
    ),
    shorter=describe(integer(1), "本人许可的更短时长"),
    library=BOOL,
    walk_choices=array(choice("long_walk", "short_walk"), 2),
    walk_minutes=obj(dict(long_walk=integer(1), short_walk=integer(1))),
)
GOALS = sorted(set(ACTIVITIES + tuple(CATALOG)))
SITES = ("校园", "操场", "图书馆")
ACTIVITY_GUIDE = (
    "按活动含义选择最贴切的一项。"
    + "、".join(f"{k}={CATALOG[k].title}" for k in ACTIVITIES if k in CATALOG)
    + "、walk=散步、auto=由系统挑选。"
)

DETAILS = dict(
    **WINDOW,
    **COSTS,
    activity=describe(choice(*ACTIVITIES), ACTIVITY_GUIDE),
    alternative=choice(*(a for a in ACTIVITIES if a not in ("auto", "custom"))),
    alternative_costs=obj(COSTS),
    buffer=describe(integer(), "在 end 前须空出的预留分钟数。end 保持原始截止时刻，勿手动扣减。"),
    company=choice("any", "solo", "together"),
    place=choice("any", "inside", "outside", "outside_only"),
    preference=describe(
        choice("auto", "short", "long"),
        "仅本人明确选短版/常规版时传 short/long；交给系统排序传 auto。",
    ),
    feeling=describe(
        choice("unknown", "good", "tired"),
        "本人此刻的当下体感。历史预测和假设试算不算当下体感。",
    ),
    pool=choice("open", "closed", "unknown"),
    pool_hours=obj(WINDOW, "start", "end"),
    activity_site=choice(*SITES),
    exclusive=describe(BOOL, "只允许指定活动"),
    no_backup=describe(BOOL, "不安排备选活动"),
    custom_title=string(24),
    avoid=array(choice(*GOALS), 24),
    restore=array(choice(*GOALS), 24),
    latest=describe(choice("depart", "leave"), "问最晚出发传 depart，问最晚离馆传 leave"),
    agenda=describe(
        AGENDA,
        "仅在空档内另有固定占用或必做任务时填写。blocks 为被占用的时段，任务用 task。",
    ),
    forecast_use=describe(
        choice("omit_turn", "omit_plan", "restore"),
        "本轮不用(omit_turn) / 这份计划不用(omit_plan) / 恢复(restore)，平常省略",
    ),
    weather_use=describe(
        choice("omit_turn", "omit_plan", "restore"),
        "本轮不用(omit_turn) / 这份计划不用(omit_plan) / 恢复(restore)，平常省略",
    ),
    indoor_backup=BOOL,
    wet_now=describe(BOOL, "仅用户明确说此刻现场下雨或没下雨时传"),
    check_visit=BOOL,
)
GROUPS = {
    "route": ("legs", "walk_choices", "walk_minutes", "latest"),
    "venue": ("library", "pool", "pool_hours", "activity_site", "check_visit"),
}


def conversation_fields():
    fields = DETAILS.copy()
    fields["end"] = describe(TIME, "HH:MM。原始最晚返回截止时刻，不要提前扣 buffer。")
    for group, keys in GROUPS.items():
        fields[group] = obj({k: fields.pop(k) for k in keys})
    fields["venue"]["properties"]["pool_hours"] = obj(WINDOW)
    fields["agenda"] = dict(
        DETAILS["agenda"],
        properties=dict(AGENDA["properties"], task=obj(TASK["properties"])),
    )
    return fields


def paths(fields, prefix=""):
    for name, value in fields.items():
        key = prefix + name
        if key in ("restore", "weather_use", "forecast_use"):
            continue
        yield key
        if value["type"] == "object":
            yield from paths(value["properties"], key + ".")


def normalize_plan_input(data):
    """Accept route/venue leaf fields at top level as well as grouped, to reduce friction."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for group, keys in GROUPS.items():
        moved = {k: out.pop(k) for k in keys if k in out}
        if moved:
            existing = out.get(group)
            out[group] = {**(existing if isinstance(existing, dict) else {}), **moved}
    return out


def flatten_plan(data):
    args = dict(data)
    for group in GROUPS:
        args.update(args.pop(group, {}))
    if "clear" in args:
        normalized = []
        for path in args["clear"]:
            group, dot, rest = path.partition(".")
            if group in GROUPS:
                normalized.extend([rest] if dot else GROUPS[group])
            else:
                normalized.append(path)
        args["clear"] = normalized
    return args


CHAT_FIELDS = conversation_fields()
PLAN = obj(
    dict(
        action=describe(choice("create", "edit", "undo"), CREATE_WINDOW),
        base_id=describe(string(), "可选。省略时自动作用于当前生效或本轮暂定计划。"),
        day=DAY,
        **CHAT_FIELDS,
        clear=describe(array(string()), "仅 edit 时清除已有约束路径，如 route.legs 或 agenda.task"),
    ),
    "action",
)

DIARY = obj(
    dict(
        day=describe(string(10), "yesterday / today 或 YYYY-MM-DD（仅限今天或昨天）"),
        q4=describe(integer(1, 5), "全天身体精力 1–5 分（仅本人明确说明）"),
        q2=describe(integer(1, 5), "睡眠质量 1–5 分（仅本人明确说明）"),
        q3=describe(integer(1, 5), "全天专注程度 1–5 分（可本人说明或对话估计）"),
        q5=describe(integer(1, 5), "全天情绪精力 1–5 分（可本人说明或对话估计）"),
        q6_7=describe(integer(1, 6), "身体活动档位 1–6（1=0分 2=1–59分 3=1–2h 4=2–4h 5=4–8h 6=>8h）"),
        q6_6=describe(integer(1, 6), "社交时长档位 1–6（同上）"),
        q6_7_minutes=describe(integer(0, 1440), "全天身体活动总分钟数，自动换算为 1–6 档"),
        q6_6_minutes=describe(integer(0, 1440), "全天社交活动总分钟数，自动换算为 1–6 档"),
        adjust=describe(
            obj({k: integer(-5, 5) for k in FIELDS}),
            "相对现有分值/档位加减，例如 {\"q5\": 1} 或 {\"q6_7\": -1}",
        ),
        inferred_fields=describe(
            array(choice("q3", "q5"), 2),
            "本次由对话估计出的字段列表（仅限 q3、q5），其余字段视为本人明确说明",
        ),
        clear_fields=describe(array(choice(*FIELDS), 6), "要清除的字段名列表"),
    ),
    "day",
)

REASONS = dict(
    done="顺利完成",
    tired="太累了",
    conflict="临时有事",
    dislike="不喜欢",
    venue="场地不可用",
    other="其他原因",
)

TOOLS = {
    "forecast_energy": (
        "调用自训六题神经网络 F6，估计目标日晚间全天身体精力自评为 1 或 2 分的概率（40% 为短版优先参考线）。"
        "目标日前一天六项齐备即可计算，当天补填也支持。",
        obj(dict(target_day=DAY), "target_day"),
    ),
    "get_weather": (
        "查询所选城市在目标日期与时段的逐小时天气预报（Open-Meteo 实时预报或示例情景天气）。weather_mode 为 off 时跳过。",
        obj(dict(city=choice(*CITIES), day=DAY, **WINDOW), "city", "day", "start", "end"),
    ),
    "plan_activity": (
        "为用户安排、修改或撤销活动计划。create 需明确日期与起止空档；edit 仅传变化项；undo 撤销上一版或放弃本轮暂定。"
        "base_id 可省略（默认当前计划）。单聊倾诉、解释原因或假设比较不要调 create/edit。回复以返回的 summary_for_reply 与真实字段为准。",
        PLAN,
    ),
    "preview_change": (
        "假设试算（提前返回、固定事项延长、转雨、疲劳、精神好、去掉预测），不修改正式计划。"
        "base_id 可省略（默认当前计划）。仅 can_apply=true 时界面提供应用按钮。",
        obj(
            dict(
                base_id=describe(string(), "可选，省略时默认当前计划"),
                change=choice("meeting", "deadline", "rain", "tired", "fresh", "baseline"),
                minutes=integer(1),
                name=choice(*EVENTS),
            ),
            "change",
        ),
    ),
    "update_diary": (
        "按日直接更新用户的状态回顾并立即生效（用户可随时在界面修改或撤回）。"
        "基础四项（q4 身体精力、q2 睡眠质量、q6_7 身体活动、q6_6 社交时长）按本人明确表达填写；"
        "专注 q3 与情绪 q5 可根据用户对那一天的自然描述估计并在 inferred_fields 中标出，绝不覆盖本人已亲口给出的分数。"
        "凑齐昨天六项后会自动计算今日 F6 预测并返回。别人的经历或单纯当下吐槽不要写入。",
        DIARY,
    ),
    "propose_feedback": (
        "为用户刚刚完成的活动生成待确认反馈卡（确认后记录）。base_id 可省略，默认当前计划。",
        obj(
            dict(
                base_id=describe(string(), "可选，省略时默认当前计划"),
                choice=choice("first", "backup"),
                reason=choice(*REASONS),
                feeling=choice("tired", "good"),
            ),
            "choice",
            "reason",
        ),
    ),
}

SCHEMAS = [
    dict(type="function", function=dict(name=k, description=v[0], parameters=v[1]))
    for k, v in TOOLS.items()
]


def validate(value, schema, path="args"):
    if "oneOf" in schema:
        return validate(value, schema["oneOf"][int(isinstance(value, list))], path)
    kind = schema["type"]
    if (
        type(value)
        is not dict(object=dict, array=list, integer=int, string=str, boolean=bool)[kind]
    ):
        raise ValueError(f"{path} 类型应为 {kind}")
    if kind == "object":
        props = schema["properties"]
        if not value.keys() <= props.keys():
            hints = [f"{path} 含未定义字段，请仅提交工具定义的参数"]
            unknown = value.keys() - props.keys()
            for group, spec in props.items():
                nested = spec.get("properties", {})
                for name in sorted(unknown & nested.keys()):
                    hints.append(f"可用路径 {path}.{group}.{name}")
            if schema is PLAN:
                if "task" in unknown:
                    hints.append("额外必做事项请放入 agenda.task，活动本身放入 activity")
                if value.get("action") == "create" and not {"day", "start", "end"} <= value.keys():
                    hints.append(CREATE_WINDOW)
            raise ValueError("。".join(hints))
        missing = set(schema["required"]) - value.keys()
        if missing:
            raise ValueError(f"{path} 缺少 " + ",".join(sorted(missing)))
        for key, v in value.items():
            validate(v, props[key], path + "." + key)
    elif kind == "array":
        if len(value) < schema.get("minItems", 0):
            raise ValueError(path + " 至少需要一项")
        if len(value) > schema["maxItems"]:
            raise ValueError(path + " 超出数量限制")
        for v in value:
            validate(v, schema["items"], path + "[]")
    elif kind == "string":
        if (
            ("enum" in schema and value not in schema["enum"])
            or not value.strip()
            or len(value) > schema.get("maxLength", 120)
        ):
            if "enum" in schema:
                raise ValueError(f"{path} 需从下列值选择一个：" + "、".join(schema["enum"]))
            raise ValueError(f"{path} 需要 1 到 {schema.get('maxLength', 120)} 字")
        value.encode("utf8")
        if schema == TIME:
            try:
                minutes(value)
            except ValueError:
                raise ValueError(f"{path} 请使用同一天的 HH:MM") from None
    elif kind == "integer" and not schema["minimum"] <= value <= schema["maximum"]:
        raise ValueError(f"{path} 需要 {schema['minimum']} 到 {schema['maximum']} 的整数")
    return value


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("重复字段")
    return result


def reject_number(_):
    raise ValueError("非法数值")


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_number)


def normalize_diary_input(data):
    """Accept friendly bin aliases like q6_7_bin / q6_6_bin without failing validation."""
    if not isinstance(data, dict):
        return data
    out = dict(data)
    for col in ("q6_7", "q6_6"):
        alias = col + "_bin"
        if alias in out and col not in out:
            out[col] = out.pop(alias)
    return out


def arguments(name, raw):
    if name not in TOOLS or not isinstance(raw, str) or len(raw) > 10000:
        raise ValueError("不支持的工具或参数")
    try:
        data = decode(raw)
    except (ValueError, RecursionError):
        raise ValueError("参数须为唯一键、有限数值的 JSON 对象") from None
    if name == "plan_activity":
        data = normalize_plan_input(data)
    elif name == "update_diary":
        data = normalize_diary_input(data)
    validate(data, TOOLS[name][1])
    if name == "plan_activity":
        if data["action"] == "create" and not {"day", "start", "end"} <= data.keys():
            raise ValueError(CREATE_WINDOW)
        if set(data.get("clear", ())) - set(paths(CHAT_FIELDS)):
            raise ValueError(
                "args.clear 仅接受已有可选约束路径。恢复预测或天气请用对应的 use=restore"
            )
        return flatten_plan(data)
    return data

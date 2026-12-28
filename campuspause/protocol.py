"""Six capabilities. The very same schema is sent to the model and validated locally."""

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
TIME = describe(string(5), "HH:MM，同一天24小时制")
DAY = describe(string(10), "today / tomorrow 或对应 YYYY-MM-DD。回顾限 today / yesterday。")
PROOF = describe(
    string(500),
    "本轮用户原文中的连续依据，照抄，含相关主体、否定、限定。不可引用助手、历史或工具输出。",
)
WINDOW = {"start": TIME, "end": TIME}
CREATE_WINDOW = "create 须在顶层给 day、start、end，表示完整时段。agenda.blocks 只填其中实际被占用的区间，不能填整个可用窗口。"
BLOCK = obj(dict(name=choice(*EVENTS), **WINDOW), "name", "start", "end")
TASK = obj(dict(name=choice(*TASKS), duration=integer(1), before=BOOL), "name", "duration")
AGENDA = obj(dict(blocks=array(BLOCK, 8), task=TASK, before=BOOL, after=BOOL, prefer_before=BOOL))
COSTS = dict(
    travel=describe(integer(), "往返总分钟，明确原地用 0"),
    prep=describe(integer(), "活动前后准备合计"),
    duration=describe(integer(1), "指定不含路程的净时长。不固定时省略"),
    legs=describe(
        obj({k: integer() for k in ("outbound", "inbound", "before", "after")}),
        "有分段时在此成对提交去回 outbound/inbound、准备收尾 before/after。不要只合计，不再重复扣时。",
    ),
    shorter=describe(integer(1), "本人许可的更短时长"),
    library=BOOL,
    walk_choices=array(choice("long_walk", "short_walk"), 2),
    walk_minutes=obj(dict(long_walk=integer(1), short_walk=integer(1))),
)
GOALS = sorted(set(ACTIVITIES + tuple(CATALOG)))
SITES = ("校园", "操场", "图书馆")
# Supply the shared action vocabulary to the model. No matching against the message.
ACTIVITY_GUIDE = (
    "按活动含义选择最贴切的一项。"
    + "、".join(f"{k}={CATALOG[k].title}" for k in ACTIVITIES if k in CATALOG)
    + "、walk=散步、auto=委托系统挑选。"
)

DETAILS = dict(
    **WINDOW,
    **COSTS,
    activity=describe(choice(*ACTIVITIES), ACTIVITY_GUIDE),
    alternative=choice(*(a for a in ACTIVITIES if a not in ("auto", "custom"))),
    alternative_costs=obj(COSTS),
    buffer=describe(integer(), "end 是最晚返回时刻。预留只从可用时长扣一次，勿提前改 end。"),
    company=choice("any", "solo", "together"),
    place=choice("any", "inside", "outside", "outside_only"),
    preference=describe(
        choice("auto", "short", "long"),
        "只有本人明确选择短版或常规版才传 short 或 long。委托系统选长短用 auto，让求解器根据实际结果排序。",
    ),
    feeling=describe(
        choice("unknown", "good", "tired"),
        "当下的本人自述。预测、假如和备选条件均不算体感。",
    ),
    pool=choice("open", "closed", "unknown"),
    pool_hours=obj(WINDOW, "start", "end"),
    activity_site=choice(*SITES),
    exclusive=describe(BOOL, "只能用指定活动"),
    no_backup=describe(BOOL, "不展示备选。只准指定活动时另设 exclusive。"),
    custom_title=string(24),
    avoid=array(choice(*GOALS), 24),
    restore=array(choice(*GOALS), 24),
    latest=describe(choice("depart", "leave"), "问最迟出发用 depart，问离开目的地用 leave。"),
    agenda=describe(
        AGENDA,
        "仅另有不可挪动的占用或额外必做任务时填写。blocks 为占用，空档起止不填入 blocks。"
        "主备只填 activity 及 alternative。agenda.before/after 表示活动在固定事项前/后。agenda.task.before 为真时额外任务必须排在首个固定事项前。",
    ),
    forecast_use=choice("omit_turn", "omit_plan", "restore"),
    weather_use=choice("omit_turn", "omit_plan", "restore"),
    indoor_backup=BOOL,
    wet_now=describe(BOOL, "仅用户明确说此刻现场下雨或无雨时用"),
    check_visit=BOOL,
)
GROUPS = {
    "route": ("legs", "walk_choices", "walk_minutes", "latest"),
    "venue": ("library", "pool", "pool_hours", "activity_site", "check_visit"),
}


def conversation_fields():
    fields = DETAILS.copy()
    fields["end"] = describe(
        TIME, "HH:MM。本人给出的原始截止时刻，包含预留。不减 buffer，扣减交给工具。"
    )
    fields["buffer"] = describe(integer(), "在 end 前须空出的分钟数。编辑不变时省略。")
    for group, keys in GROUPS.items():
        fields[group] = obj({k: fields.pop(k) for k in keys})
    # An edit can supply a single leaf. The composed result is checked as a unit.
    fields["venue"]["properties"]["pool_hours"] = obj(WINDOW)
    fields["agenda"] = dict(
        DETAILS["agenda"],
        properties=dict(AGENDA["properties"], task=obj(TASK["properties"])),
    )
    for k in ("forecast_use", "weather_use"):
        fields[k] = describe(
            fields[k],
            "仅据本人原话。本轮不用 / 这份计划不用 / 恢复。缺资料或无需要省略。",
        )
    return fields


def paths(fields, prefix=""):
    for name, value in fields.items():
        key = prefix + name
        if key in ("restore", "weather_use", "forecast_use"):
            continue  # commands are not stored constraints
        yield key
        if value["type"] == "object":
            yield from paths(value["properties"], key + ".")


def flatten_plan(data):
    """Validated chat arguments and the form share one solver vocabulary."""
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
        base_id=describe(string(), "编辑或撤销引用最新计划 id（含本轮暂定）；独立安排用 create"),
        evidence=describe(
            string(500),
            "照抄本轮本人委托或修订日程的连续原话，含主体、否定和限定。提到活动、引文或作品不构成委托。",
        ),
        day=DAY,
        **CHAT_FIELDS,
        clear=describe(
            array(string()),
            "仅编辑时删除原有约束，用参数路径如 route.legs 或 agenda.task。",
        ),
        forecast_id=string(),
        weather_id=string(),
    ),
    "action",
    "evidence",
)
DIARY_OP = obj(
    dict(
        op=choice("set", "adjust", "remove", "skip", "fragment", "suggest"),
        field=choice(*FIELDS),
        value=describe(
            integer(-1440, 1440),
            "set、adjust、suggest、fragment 都必传。suggest 也须给出具体候选分 1 至 5。",
        ),
        source=describe(
            choice("explicit", "suggested"),
            "本人亲自给值才是 explicit。模型推断始终为 suggested，说明简短依据。",
        ),
        scope=describe(
            choice("day", "fragment"),
            "全天分钟必须同时用 set、unit=minutes、scope=day。单次用 fragment。",
        ),
        unit=describe(
            choice("score", "bin", "minutes", "step"),
            "adjust 用 step，value 为相对旧值加减的档数或分数。set 用 score、bin 或全天 minutes。",
        ),
        evidence=describe(
            {
                "oneOf": [
                    PROOF,
                    dict(
                        array(obj(dict(turn_id=string(), quote=string(500)), "quote"), 6),
                        minItems=1,
                    ),
                ]
            },
            "本轮本人连续原文字符串，或多条引用数组。历史本人原文需 turn_id，按历史 user 消息顺序对应 state.user_turn_ids。未标轮号只匹配本轮。不能引用代拟、转述、助手和已撤回或更正的旧值。",
        ),
    ),
    "op",
    "field",
    "evidence",
)
DIARY = obj(
    dict(
        day=DAY,
        base_version=describe(string(), "可省略，绑定本次可见版本。明确传入须匹配。"),
        operations=array(DIARY_OP),
        focus=choice(*FIELDS, "none"),
        state=choice("active", "paused"),
    ),
    "day",
    "operations",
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
        "自建 F6 计算目标日晚间身体精力自评 1 或 2 的概率。forecast_eligibility 为 ok 且无可复用结果才查。须在当日开始前已保存前一天六项。incomplete 缺资料，replay_only 补记已过截止，already_reviewed 目标日已回顾，off 禁用。不可用仍能排程。",
        obj(dict(target_day=DAY), "target_day"),
    ),
    "get_weather": (
        "查已设置城市及完整时段的逐时天气。weather_mode 为 off 不查；scenario 是情景演示，open-meteo 是实查预报。max_rain_pct 指逐小时最大降水概率，非必然实况。",
        obj(dict(city=choice(*CITIES), day=DAY, **WINDOW), "city", "day", "start", "end"),
    ),
    "plan_activity": (
        "仅用于本人的实际日程。create 须有排程委托和已知空档，now 只是时钟，不是空档，不能自行编造起止。edit 传变化，undo 撤销当前或放弃本轮暂定。只读追问不调。needs_tool 先取依赖读回再排；will_publish 表示回复即生效，无需用户确认，可用最新 id 当轮再改。主备独立，end 是最晚返回，finish_by 是扣预留的活动边界，各自 return_at 是预计返回。仅 model_changes 列出的主或备受预测改变，本人选择优先。",
        PLAN,
    ),
    "preview_change": (
        "试算组会延长、提前返回、下雨、疲劳、精神好、去掉预测，不改正式计划。duration_delta_min 分主备给出净时长差，缺一侧为 null。reason 是整体排序依据，原安排中被预测改变的选项看 forecast_changed_before，不能归给固定时长的项目。只有 can_apply=true 的时间试算有应用按钮。",
        obj(
            dict(
                base_id=string(),
                change=choice("meeting", "deadline", "rain", "tired", "fresh", "baseline"),
                minutes=integer(1),
                name=choice(*EVENTS),
            ),
            "base_id",
            "change",
        ),
    ),
    "update_diary_draft": (
        "依原话顺序一次提交多项。q2 睡眠质量、q3 专注、q4 身体精力、q5 情绪精力均 1–5 分，越高越好。q6_6 社交、q6_7 身体活动，全天总分钟用 minutes+day，本人选档用 bin 1–6，fragment 只收这两项的单次分钟，重叠不相加。set 须引本人明确选的分数、档位或时长。叙述只用 suggest，仅限本人全天 q3/q5，单次经历先听。补充叙述不代表采纳，不把待选分改写为自报。adjust 相对档差，如减一级填 -1；remove 清除；skip 跳过。指代看 last_user_fields 和 focus。矛盾待核时 set 并用 focus 指该项，明确改口直接 set。retry_missing_parameters_only 仅补缺项。if_saved_now 是此刻保存后的预测资格。缺项和超时可同时成立，cutoff_passed 为真时即使补全也不能预测目标日，跳过不算补全。",
        DIARY,
    ),
    "propose_feedback": (
        "仅为当前计划主选或备选生成待确认反馈。feedback_pending 待本人确认，feedback_context 是本人已确认的反馈，别重复提交。",
        obj(
            dict(
                base_id=string(),
                choice=choice("first", "backup"),
                reason=choice(*REASONS),
                evidence=PROOF,
                feeling=choice("tired", "good"),
            ),
            "base_id",
            "choice",
            "reason",
            "evidence",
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
            # Only mention schema-owned paths. Never echo unknown keys or values.
            hints = [f"{path} 含未定义字段，请仅提交工具定义的参数"]
            unknown = value.keys() - props.keys()
            for group, spec in props.items():
                nested = spec.get("properties", {})
                for name in sorted(unknown & nested.keys()):
                    hints.append(f"可用路径 {path}.{group}.{name}")
            if schema is PLAN:
                if "task" in unknown:
                    hints.append("额外必做事项才放入 agenda.task，所选活动只放在 activity")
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
            raise ValueError(path + " 至少需要一项依据")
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


def arguments(name, raw):
    if name not in TOOLS or not isinstance(raw, str) or len(raw) > 10000:
        raise ValueError("不支持的工具或参数")
    try:
        data = decode(raw)
    except (ValueError, RecursionError):
        raise ValueError("参数须为唯一键、有限数值的 JSON 对象") from None
    validate(data, TOOLS[name][1])
    if name == "plan_activity":
        if data["action"] == "create" and not {"day", "start", "end"} <= data.keys():
            raise ValueError(CREATE_WINDOW)
        if set(data.get("clear", ())) - set(paths(CHAT_FIELDS)):
            raise ValueError(
                "args.clear 仅接受已有可选约束路径。恢复预测或天气用对应的 use=restore"
            )
        return flatten_plan(data)
    return data

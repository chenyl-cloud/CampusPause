# 课间 CampusPause V7 系统架构

## 1　整体协作链路

```text
浏览器 → Service（按空间保存状态、检查版本、隔离拒记轮）
  ├── 表单速填或修改 → 本机按日更新记录 → 按条件刷新 F6 → 更新卡片
  └── 授权后的自然对话
      → guard.py（敏感标识过滤、拒发和拒记、紧急情况与越权处理）
      → DeepSeek 原生多步工具调用循环（deepseek-flash，最多 32 对历史问答）
      ├── 日常倾诉 / 追问预测敏感度与排程原因 → 直接自然回复
      └── 按需单步或多步调用六个确定性工具（同批顺序可见，支持同轮纠错与原子提交）
            ├── update_diary     （4+2 统一回顾更新、按字段撤回、保护本人明确分值、补齐即算 F6）
            ├── forecast_energy  （调用冻结 23 维六题神经网络 F6，含输入快照、单项敏感度与 40% 参考线）
            ├── get_weather      （Open-Meteo 逐小时天气预报，30 分钟缓存与超时重试）
            ├── plan_activity    （可行性求解、分段路程/固定日程核算、PlanTurn 原子暂存与撤销）
            ├── preview_change   （假设试算，不修改正式计划，合格时间试算支持确认应用）
            └── propose_feedback （生成待确认活动反馈卡）
      → 工具按需返回结构化结果、敏感度摘要 top_drivers 和中文摘要 summary_for_reply
      → DeepSeek 读取真实结果组织自然回答（facts.py 仅防裸协议标签与密钥泄漏）
  → 前端双栏实时渲染回复、单行协作过程条、4+2 状态卡、计划卡、F6 概率条与 14 天体力趋势图
```

同一天的手动记录和对话更新共享一份状态。昨天六项齐全、今天没有身体精力自评且允许使用预测时，F6 可参与排序。今天已有自评、明确跳过预测、昨日缺项这三种情况的提示各自独立。修改回顾不会自动改写正式计划。

## 2　核心模块分工

| 模块 | 职责 |
|---|---|
| `campuspause/agent.py`、`remote.py` | 驱动 DeepSeek 原生多步 Tool Calling（默认 `thinking="disabled"`、`temperature=0.3`、`max_tokens=2048`，每轮至多 5 次请求、8 次工具调用），负责拒记隔离与网络重试 |
| `campuspause/protocol.py` | 定义 6 个简洁宽容的工具 Schema（无原话逐字 `evidence` 校验，编辑/试算/反馈的 `base_id` 可省略，顶层路线与场馆参数自动归一） |
| `campuspause/drafts.py` | 实现「4 项基础表单 + 2 项对话自动补全」统一的按日状态更新、来源标记（`manual` / `explicit` / `dialogue`）、本人显式分值保护，以及**按字段精准撤回与前值链式传递**（空记录同步清理元数据） |
| `campuspause/runtime.py` | 仅用 Python 标准库执行冻结六题残差集成网络 `residual_F6_28_day` 前向推理（SHA-256 校验，23 维特征与带截距的逻辑校准），`explain=True` 时随预测冻结保存 `inputs` 与 `sensitivity`；支持当日补填昨日记录即时体验预测并透明标记 `retrospective` / `dialogue_fields` |
| `campuspause/actions.py`、`planning.py`、`itinerary.py`、`schedule.py`、`preview.py` | 确定性活动求解器与 `PlanTurn` 同轮事务管理，负责时间窗、分段路程、固定占用、必做任务、独处/室内外约束、天气与精力排序、假设试算与单步撤销 |
| `campuspause/ranking.py` | 管理 30 天跨天偏好与用途范围 `scope`（`ranking` 仅本机排序 / `chat` 本机排序并可供对话软性参考）；提供只读 `for_chat()`，在暂停期间隐藏偏好且不提前消耗 `preference_pause` |
| `campuspause/context.py` | 管理最近 32 对问答（约 14,000 字符预算）、状态快照（含 `chat_preferences`）、`energy_view()` 单项敏感度 `top_drivers`、嵌套自动预测日志摘要以及按活动类型区分的 `summary_for_reply` |
| `campuspause/guard.py`、`facts.py` | 极窄安全底线：紧急健康提示、凭据与居住门牌脱敏、明确拒发/拒记与外泄注入拦截；不对普通中文对话做意图正则拦截或措辞重写 |
| `campuspause/weather.py` | 接入 Open-Meteo 逐小时气温、降水概率与 WMO 天气代码（30 分钟同城缓存、自动重试与优雅降级） |
| `campuspause/service.py`、`storage.py`、`web.py` | 同源回环 HTTP 服务、CSP 防护、会话修订冲突检测、可选 SQLite 持久化，以及将拒记轮临时建议隔离在 `ephemeral_plan` 中返回 |
| `web/index.html`、`app.js`、`components.js`、`app.css` | 零外部依赖原生前端，提供按北京时间自适应的「开始前三步」引导卡、气泡下单行协作过程条、0–100% 预测参考线横条与敏感度明细、独立只读拒记临时卡、跨天偏好用途开关及回顾页 14 天实填体力柱状图 |

## 3　离线学术资产与在线交互的清晰边界

- 自训神经网络 `models/energy/full.json` 与 33 人留出集终评结果 `results/v6/holdout.json` 由 `checks/pins64.json` 直接做 SHA-256 校验，配套配置清单 `manifest.json` 与迁移记录 `research/v63/migration.csv` 保持版本冻结不变。
- 在线应用支持今天补填昨日状态以及对话自动估计专注与情绪，以便新用户和演示场景第一时间完整体验“自然对话 → 补齐六项 → F6 神经网络 → 敏感度解释 → 活动规划”闭环；在线补记与对话估分均带透明来源标记，单项敏感度仅反映模型对输入的局部响应，不混入离线学术终评结论。

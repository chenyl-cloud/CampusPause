# V6.5 核对入口

[验收报告与九段失分](../../docs/V6.5验收.md) · [复核程序](../../scripts/verify65.py) · [工程命令](../../docs/VALIDATION.md)

在仓库根目录使用 Python 3.9 或更新版本执行 `python3 -B -m scripts.verify65`。不需要密钥，不访问网络。正常结束会打印 `Original 15 /24` 和 `release False`，表示复算与原始判断相符。脚本核对散列、两位评审的交集、逐轮计数、耗时、调用关联、日记来源和排序结果。它使用锁定的语言判断，不能独立判断一句话的含义。

## 文件对应哪一次运行

| 前缀与文件 | 代码 | 用途 | 规模 |
|---|---|---|---|
| [live](live.metrics.json) | `5d58c43` | 唯一的 V6.5 独立首测 | 24 段、121 个对话点 |
| [paired](paired.metrics.json) | `7258c26` | 同一批题中预选的 V6.4 对照，新版对应 `live.metrics.json` 内的 `on_pair` | 12 段、55 个对话点 |
| [regression](regression.metrics.json) | `23a4ea6` | 第一次回归，含 [9 个缺测步骤](regression.skips.json) | U01–U20 |
| [recheck](recheck.metrics.json) | `c2d11fe` | 第二次回归，含 [U09 轮内修订](recheck.chain.json) | U01–U20 |
| [focused](focused/metrics.json) | `f91da22` | 补充上下文后逐项核对。[预定范围和离线测试](focused/build.json) · [可见结果](focused/events.json) | U05、U10、U16 |

[版本清单](build.json)给出基线、候选、两次修复的文件指纹、环境、封题、评审散列与测试结果。末次仅变动应用内的 `campuspause/context.py`，最终散列在 `focused/build.json`。前四组和末次分别使用[原清单](SHA256SUMS.txt)与[补充清单](focused/SHA256SUMS.txt)。Markdown 导览不参与原始数据校验。开题后的界面适配另见 [adapter.json](adapter.json)。

## 怎样跟踪一个回答

以 U09.8 为例，`U09` 是第九段，`.8` 是包括点击、跨日在内的第八步。流水的 `step` 从 0 开始，需要加 1。

1. [events](live.events.json) 记录可公开的输入、浏览器答复、关键操作、请求编号和前后状态。U21–U24 在此不保留对话正文。拒记、停发和其他敏感轮不导出正文，用[边界核对](live.security.json)的状态和布尔量检查。
2. [rows](live.rows.json) 给出应调机会、模型首次提议、参数问题、实际调用数、送达情况、冗余以及浏览器耗时。`status=ok` 表示此轮正常收尾，不能代表回答事实正确。`fully_valid` 指工具接受且没有忽略字段。`ok` 在首次决策行还要求符合预标的顺序与关键参数。
3. [operations](live.operations.json) 通过 `point` 关联轮次。`request` 是提出操作的模型请求序号，`delivered` 是读到相应结果的后续模型请求序号。`executed` 是工具是否执行，`published` 只表示新版计划的实际提交。`before_id`、`after_id` 指整轮前后生效版本。旧版没有新版的提交标记，要核对其实际对象变化。
4. [requests](requests.ndjson) 逐行记录尝试，包含开发比较。模型和天气的序号分开，用 `kind` 区分。[末次请求](focused/requests.json) 另列。超时未返回用量，密钥、完整模型上下文与模型内部推理不在这些文件中。
5. [跨日链](live.chain.json) 对照 [输入与天气](live.replay.json) 及 [Open-Meteo 原始响应](weather.json)。运行时读取已冻结权重和公开预报，在本机重算原条件、关闭 F6、用户指定常规版和天气未知四种情形。第二轮的 [recheck.replay.json](recheck.replay.json) 复用同一份预报。
6. 最后查[原始两轮评审](reviews.json)。`first` 是屏评，`final` 是核对真实证据后的结论，`a`、`b` 为两位评审，各有完整性、关键错误和理由。[first.json](first.json) 记录交集、分歧、人工核对注记和各项放行条件。

## 其他证据

- [明确字段](live.fields.json) 按日期、本人字段、量表档位、单位及来源计。[主动建议](live.suggestions.json) 中 `writes` 统计同轮工具提议，不一定是打分。[保存记录](saves.json) 包含用户最终确认的值和来源。
- [记忆](live.memory.json) 中 `basis` 为指定依据所在步骤，`sent` 为送达步骤。即使材料在场也可能仅来自助手，不能认作本人决定。按 [旧版](paired.memory.json) 比较时只取双方共有点。
- [配置决策](dev/decision.json) 和 [第一轮](dev/selection.scored.json)、[第二轮](dev/selection2.scored.json)、[第三轮](dev/selection3.scored.json) 只用于已知例的推理配置选择。
- [排程映射](qa/base/fields.csv) · [旧断言迁移](qa/fix2/assertions.csv) · [旧排程结果](qa/base/plan-cases.json) · [新排程结果](qa/fix2/plan-cases.json) · [基线诊断](qa/base/probe.json) · [修复诊断](qa/fix2/probe.json) · [D01–D12 与风险](qa/fix2/public.json) · [数值事实核对](qa/fix2/factual.json)。

只使用虚构资料。未将封存题包、完整请求消息、私人配置或训练数据加入应用分发包。后续跑已知题只能作回归。

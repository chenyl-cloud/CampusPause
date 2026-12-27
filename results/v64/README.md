# V6.4 验收数据索引

[查看验收结论、失败原因和版本差异](../../docs/V6.4验收.md)

以下为虚构用户材料和评测摘要，无密钥、个人日记、真实用户身份或模型内部推理。应用的分发清单排除了本目录。执行 `python3 -m scripts.verify64` 可离线核验校验值、计分与统计。若先用 `python3 -m scripts.package64` 构建本地包，也会核对包内文件。复核以现存评分为输入，不重新评判语义。

| 文件 | 如何阅读 |
|---|---|
| [tasks.json](tasks.json) | 封存原题。`paired` 指事前指定对照。`tools` 为允许的调用次序集合，空序列要求零次。题中用户均为虚构人物。`blocked` 步骤不得发送给模型 |
| [ratings.json](ratings.json) | 36 段，每段含两份独立判定。`visible` 是可见对话，`checked` 是核对执行事实后的结论。`anon` 为打乱编号 |
| [metrics.json](metrics.json) | 版本和冻结信息、双评合计、同题四格、每轮及每项工具统计、问卷、等待时间和请求用量 |
| [live_events.json](live_events.json) · [live_check.json](live_check.json) | `e7d0e7d` 独立首测。82 个操作，73 个聊天决策。`T09.1` 即第 9 段第 1 步 |
| [paired_events.json](paired_events.json) · [matched_events.json](matched_events.json) | V6.3 原配置对照和单独对齐采样参数的复跑，后者未盲评。未发出模型请求时 `requests` 为空 |
| [controls.json](controls.json) | `synthetic` 受控正文采纳、`windows` 同一问法的实发历史窗口对照、`contrast` 本人意愿、F6、已知混合对话等实发对照 |
| [release_events.json](release_events.json) · [release_check.json](release_check.json) | `fdb87d0` 已知题最后一次完整实发。`release` 仅为采集目录标记，版本未放行 |
| [verified_events.json](verified_events.json) · [verified_check.json](verified_check.json) | `9177148` 定向重测 T07、T09、T10。没有重跑所有新题 |
| [replay.json](replay.json) | 隔离网络后，在解压包中用上述两批已保存的返回重放 90 步。`changes` 比较记录中的主要状态、执行与回复。`unused` 是不再需要的旧返回编号。`ablation` 记录依赖移除、预测故障和错误提议注入，其中 `literal` 暴露误改风险 |
| [legacy_inputs.csv](legacy_inputs.csv) | 原 82 个公开或已开封输入、校验值、198 个计算快照的分布及非排程行为测试入口 |
| [quality.json](quality.json) · [SHA256SUMS.txt](SHA256SUMS.txt) | 独立候选与交付程序的套件结果、环境、版本、原件校验值、包文件散列和本目录 15 份数据校验值 |

`exchanges` 记录每次请求的编号、耗时、返回状态、用量与输入中包含的工具结果数。`events` 记录模型原提议、是否执行、实际返回及是否传回。`strict` 和 `fulfilled` 还考虑对象及依赖，不能用 HTTP 成功率替代。`state` 是动作后的选择性快照。`end_ms` 为浏览器端耗时，`service_ms` 为服务端耗时，二者不能相加。

为方便复查，原题保留出题人设计的虚构拒记与停发表述。事件日志省略对应正文和敏感参数。T21.1 仅凭这份导出可复核字段名、数量和评分，不能仅靠该事件的快照再次还原原始答案。严格计分保留两位评审原判，修复后没有新增盲评。

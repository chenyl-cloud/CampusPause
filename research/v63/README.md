# V6.3 历史材料

本目录不进入正式应用。原始研究清单与一题版权重留给历史研究，六题权重仍在 models/energy。旧应用测试和工具依赖当年的包布局，须在独立的 `git archive d387fe2` 工作副本复现。切勿在当前应用导入旧对话入口。

离线计算样本的生成方式为在上述干净副本设置 `PYTHONPATH=.`，运行此处的 `capture.py`，把标准输出与当前 `checks/calculations.json` 比对。只捕获已公开合成材料的求解输入和预期散列。输入中的旧排序信号只作布尔条件，不重新加载任何一题版权重参与新系统的验收。

## 锁定的历史试验

在研究依赖环境运行 `python -m unittest discover -s tests -v`。其中 `tests/test_historical.py` 在临时目录核对 `results/v6/final_protocol.json` 的 11 个文件散列，复制原始研究运行时和两组旧权重布局，单独启动一个 Python 子进程跑 `research/v63/tests` 下原封不动的 6 项合成检查。缺文件、改动锁定内容、跳过或少跑都会报错。此流程不读取真实问卷，不重评 33 人终评集。正式包不包含这一目录。

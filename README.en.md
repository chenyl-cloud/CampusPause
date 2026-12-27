# CampusPause · 课间

[简体中文](README.md) · [Download ZIP](https://github.com/chenyl-cloud/CampusPause/archive/refs/heads/main.zip) · [V6.1 changes and evaluation](docs/V6.1更新.md) · [What changed in V6](docs/V6更新.md) · [Architecture](docs/ARCHITECTURE.md) · [Validation](docs/V6验证.md)

CampusPause helps a student fit a break around a class, a meeting or a required task. It checks continuous time, travel, preparation, venue hours and weather. When two lengths of the same activity fit, a locally trained network can move the shorter version up. An explicit choice or current feeling takes priority.

![The report and meeting leave a 30-minute window. A short walk returns at 18:20.](docs/images/v6-agenda-1440.png)

V6.1 can listen, return to planning, and explain the last recommendation without changing it. Diary drafts carry over between messages and the form. You confirm ratings before saving. When prediction is enabled, all six eligible answers select the full model. A partial entry with physical energy selects the one-item model. Without physical energy the forecast is skipped.

[V6.3 evaluation](docs/V6.3验收.md) · The development branch `feature/v6.3` separates conversation from plan changes, checks which diary entries the user means to keep and selects relevant chat history. The first independent run found an unwanted diary entry and left seven live scenarios per version unverified. Offline regression passed after repairs. The ZIP above still points to V6.1 on `main`.

## Run the Chinese-language app

Extract the archive and run one of these commands in the directory containing `run.py`. Python 3.9 or later is sufficient. The local application uses the standard library and the included model weights.

```sh
# macOS / Linux
python3 run.py --offline

# Windows
py -3 run.py --offline
```

Open [the local app](http://127.0.0.1:8765/) if a browser does not launch. Use `--port 8766` to change the port. Ctrl+C stops the service.

1. Select **切换示例 → 报告、组会与散步**. The initial plan is a long walk, returning at 18:30.
2. Select **试用六题预测**. The forecast moves the short loop to the top, returning at 18:20.
3. Try **先试算** to preview a hypothetical change. Cancel it and say **我现在精神很好** to prefer the longer walk.
4. Try **切换雨天，恢复自动排序** and **组会延长 15 分钟**. The indoor option now ends at 18:25. Inspect the reasoning under **看依据**.

## Evidence and limits

[Human Rhythms](https://github.com/HAI-lab-UVA/Human-Rhythms-Dataset/tree/3fe83300ca9726a1ff6755d235347bc63a976022) provided 13,857 adjacent-day pairs from 132 development participants. After freezing the prediction models, the 40% threshold and scoring code, one same-source evaluation used 3,163 complete pairs from 33 held-out participants. Predictions estimate a low end-of-day physical energy rating. They cannot establish exercise safety or the benefit of an activity.

| Method | Person-averaged probability error, Brier ↓ | Mean per-person accuracy | Within-person ranking, AUC ↑ |
| --- | ---: | ---: | ---: |
| Fixed training rate | 0.22927 | 65.12% | 0.5000 |
| Smoothed 28-day rule | 0.19901 | 64.89% | 0.5349 |
| One item | 0.19572 | 68.06% | 0.5585 |
| Six items | 0.19384 | 68.97% | 0.5751 |

The six-item model flagged 150 of 516 new low days compared with 202 for the rule. Paired intervals for differences in Brier score between each network and the rule include zero. We retained the original networks. The [Fitbit sleep experiments](docs/V6模型选择.md) did not meet the replacement criteria. See the [frozen protocol](results/v6/final_protocol.json) and [aggregate evaluation](results/v6/holdout.json).

The local agent passed 28 scripted tasks including 13 multi-turn cases. An earlier V6 DeepSeek run passed the same 28 tasks with local checks. Unmodified tool proposals matched 36 of 38 remote turns. Subsequent runs of that set were offline. Further [challenge cases](checks/challenges/) retain their [initial judgments and retests](results/v6/challenge_review.json). These are synthetic regression checks. User benefit remains unmeasured.

On 12 previously unseen fictional tasks, V6 passed 3 locally and 2 online. V6.1 passed 8 locally and 7 online. After fixes to both the app and the evaluator, V6.1 passed all 12 in both modes on the same tasks. These are [initial results](results/v61/first.json) and a [regression run](results/v61/recheck.json). They measure task completion. The networks and previous holdout evaluation are unchanged.

```sh
python3 -m unittest discover -s checks
python3 -m scripts.assess --extended
python3 -m scripts.challenges
python3 -m scripts.review_examples
python3 -m scripts.replay61
python3 -m scripts.dialogue_demo
```

[Training code](energy/) · [Reproduction guide](docs/METHODS.md) · [Usage](docs/USAGE.md) · [Sources](NOTICE.md)

## Optional services

Start without `--offline` to make external options available. Live forecasts use city-level Open-Meteo requests. For DeepSeek, configure `DEEPSEEK_API_KEY` locally, restart and enable it in settings. Calls may incur charges and share screened text and limited planning context. The separate chat continuity switch is off by default. Turning it on can send up to two eligible question and answer pairs collected after opt-in to DeepSeek during later casual conversation. Turning it off clears the selection. Use offline mode for sensitive information. Personal storage is optional and unencrypted on this device. Raw study data, credentials and personal records are excluded from the repository.

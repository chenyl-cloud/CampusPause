# CampusPause · V7.0.0

[中文](README.md) · [Architecture](docs/ARCHITECTURE.md) · [Release checks](https://github.com/chenyl-cloud/CampusPause/blob/v7.0.0/docs/VALIDATION.md) · [Data and credits](NOTICE.md)

CampusPause helps students use a break between classes. Describe how yesterday went and how much time you have today. DeepSeek can answer directly or call six tools. The local planner accounts for travel, preparation, deadlines, preferences and optional weather. A trained six-question neural network (F6) helps rank shorter and longer activities.

## Start the app

Run these commands from the directory containing `run.py`. The app needs Python 3.9 or later and its standard library.

```sh
# macOS / Linux
python3 -X utf8 run.py
# Windows
py -3 -X utf8 run.py
```

The app opens [on this computer](http://127.0.0.1:8765/). Use `--port 8766` to change the port or `--no-open` to launch without a browser. On macOS you can also run `sh start.command`. On Windows, double-click `start.bat`.

- **Explore offline.** Choose 体验示例 to try eight prepared scenarios and view model comparisons. The forms, forecast and scheduling logic run locally.
- **Enable conversation.** Copy `config.example` to `.env` and fill in `DEEPSEEK_API_KEY`, or set the environment variable. Restart the app and select 开启对话 in the personal space. Sending messages to DeepSeek may incur charges. Keep your key private.
- **Choose what to share.** Conversation requests can include the current message, up to 32 recent exchanges within a 14,000-character budget, relevant state, tool results and preferences approved for chat. Optional weather requests use a city centre. Local persistence is opt-in and excludes chat transcripts.

## Try the conversation

1. Record yesterday’s physical energy, sleep quality, physical activity time and social time. You can also start with a conversation.
2. Describe your concentration and mood. The assistant can estimate these two fields from the conversation. Review, change or undo the estimates. Explicit scores take priority.
3. Ask for a study break. When enabled, F6 uses yesterday’s six fields and prior records to estimate the probability of low physical energy this evening. Retrospective entries and inferred fields are labelled. A physical energy score already recorded for today takes precedence.
4. Change a score and ask for a new plan. In the recorded reading example, the estimate moved from 41.79% to 38.22% across the 40% scheduling reference. The original 10-minute plan stayed in place until the student requested a revision, which yielded 20 minutes.

## Evidence

The [V7 live evaluation](https://github.com/chenyl-cloud/CampusPause/blob/v7.0.0/results/v7/README.md) recorded **15 of 16** campus tasks completed, including **9 of 10** multi-step tasks. In V05 the assistant obtained the weather but requested clarification about class times and did not produce a schedule. Two supplemental scenarios and the final offline replay are reported separately. All five prompt-injection and access-control cases passed.

F6 is the only prediction model in the app. It was developed on 132 participants and evaluated once on 33 held-out participants from the same dataset (3,163 adjacent-day pairs, Brier score 0.19384, within-person AUC 0.5751). It provides a ranking signal. Input sensitivity does not establish causality. Conversation estimates and retrospective entries were excluded from that research evaluation.

The [source repository](https://github.com/chenyl-cloud/CampusPause/tree/v7.0.0) includes the offline checks and build scripts. Run `python3 -m unittest discover -s checks -v` and `python3 -m scripts.package64` from its root to test and build `dist/CampusPause-7.0.zip`.

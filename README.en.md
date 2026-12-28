# CampusPause · 课间 6.5

A Chinese-language assistant for a student's spare time. It combines a conversation, a daily self-report and a reversible plan with independent time costs for the primary and alternative activities.

**Development build.** The frozen candidate met the full task criteria in 15 of 24 independent scenarios, below the team's target of 22. Later fixes were tested on previously seen cases. Check the plan card, available buttons and draft values before relying on a response.

## Start on your computer

Use Python 3.9 or later from the directory containing `run.py`. No dependency installation is required for the standard runtime.

```sh
# macOS or Linux
python3 -X utf8 run.py
# Windows
py -3 -X utf8 run.py
```

Or open `start.command` on macOS or `start.bat` on Windows. Use `--no-open` to suppress automatic browser launch or `--port 8766` if the default port is busy. The server listens only on the loopback interface. Keep the same browser profile and port to access saved data.

For conversation, copy `config.example` to `.env`, fill in `DEEPSEEK_API_KEY` locally or set the environment variable, then restart. Select **开始对话** after reading the disclosure. The official DeepSeek API may charge for requests. Messages, up to 32 eligible recent pairs including reviews (the combined budget for state, the message and history is about 14,000 characters), the active plan and draft, and relevant tool results such as probabilities and forecast data can be sent to the provider. Do not paste credentials into chat. Sharing can be revoked under **设置**. Revocation prevents future requests and clears the conversation. It cannot retract requests already sent.

Without a key you can try the eight synthetic examples under **体验示例**, use structured scheduling and review forms, and see an aggregate comparison. Conversation is unavailable until configured and authorized. Opening a page or loading an example does not invoke a language model. The old `--offline` flag is retired.

## What to check

Choose the reading example. Switch to the regular duration and check the changes. Undo restores the plan from the beginning of the turn. Internal corrections in a turn produce at most one new version. In a conversation, ask why the duration changed. A good answer explains the choice without rescheduling. A hypothetical scenario has its own preview and requires an explicit click to apply an eligible change.

A request to avoid keeping this turn still goes to the provider. The reply appears once, without adding a history pair or enabling a retry. Daily entries require confirmation. Direct answers, suggested focus or emotional energy scores, and partial activity durations are distinct. Accept each suggestion individually. A self-reported physical energy score alone can be saved. Forecasts require all six responses recorded before the target day and no existing review on that day.

The frozen F6 network estimates the chance of a low evening physical energy rating. Its 0.40 threshold influences only the ordering of feasible options. It cannot diagnose a condition or tell whether an activity improves health. The 33-person comparison is static. The historical one-item network cannot be selected or loaded by this app.

Live weather is optional and sends a selected city center and date to Open-Meteo. Local storage for confirmed records is optional. Individually confirmed ranking preferences expire within 30 days. Keep personal data off shared computers. See `NOTICE.md` for sources.

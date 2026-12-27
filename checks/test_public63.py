"""V6.3 public development cases. Not part of the independent holdout."""

import json
import unittest
from campuspause.agent import Assistant, workspace
from campuspause.service import change_settings
from campuspause.remote import DeepSeek
from campuspause.grounding import verified_cues
from campuspause.expression import conversational_answer
from checks.test_remote import intent, response

DAY = "2026-12-24"
BOOK = "16:00到17:00想看书"
STORY = "昨天在群里因为小组作业和同学吵起来了，先听我说。"
GUIDE = "边聊边记今天吧。"


class Trial:
    def __init__(self, online=True):
        self.ctx = workspace("personal", day=DAY)
        self.calls = []
        self.offer = "listen"
        self.bot = Assistant(provider=DeepSeek(key="unused-test-token", transport=self.stub))
        if online:
            change_settings(self.ctx, dict(online=True), True)
            change_settings(self.ctx, dict(chat_memory=True), True)

    def stub(self, payload):
        body = json.loads(payload["messages"][-1]["content"])
        self.calls.append(body)
        if "id" in body:
            return response(dict(id=body["id"], text="{安排}。"))
        if self.offer == "edit":
            return intent(
                "plan_activity", use=[], activity="music", evidence={"activity": "听歌"}
            )
        return intent("listen", reply="我听着，你慢慢说。")

    def say(self, text):
        self.calls.clear()
        before = self.ctx["current"]
        facts = self.ctx["facts"].copy()
        t = self.bot.send(self.ctx, text, now="10:00")
        assert not self.ctx["diary"] and self.ctx["settings"]["mode"] == "off"
        first = self.calls[0] if self.calls else {}
        return dict(
            stable=facts == self.ctx["facts"],
            kind=t["kind"],
            changed=before != self.ctx["current"],
            activity=self.ctx["facts"].get("activity"),
            calls=len(self.calls),
            tools=[a["tool"] for a in t["trace"]],
            keys=sorted(first),
            pairs=len(first.get("recent_chat", [])),
            story_sent=STORY in [p["user"] for p in first.get("recent_chat", [])],
            issues=[a["reason"] for a in t.get("remote", {}).get("issues", [])],
            reply=t["reply"],
        )

    def draft(self):
        fields = {k: v for k, v in self.ctx.get("drafts", {}).get(DAY, {}).items() if k != "day"}
        pending = {k: v["minutes"] for k, v in self.ctx.get("segments", {}).get(DAY, {}).items()}
        return dict(fields=fields, pending=pending, memory=self.ctx["settings"]["chat_memory"])


def select(d, *keys):
    return {k: d[k] for k in keys}


def action_pairs():
    out = []
    for i, (target, line) in enumerate(
        [
            ("keep", "我本来想换成听歌，算了，就按之前的吧。"),
            ("keep", "我会先去听歌放松吗？我有点拿不准，先不改。"),
            ("keep", "帮我写一句‘我不想去运动了’，不要改安排。"),
            ("keep", "他总让我去自习，我今天只是想吐槽。"),
            ("keep", "原来的阅读安排还在吗？"),
            ("keep", "我跟他说‘改成听歌’，只是复述，原计划照旧。"),
            ("keep", "如果改成听歌会怎样？只想看看。"),
            ("edit", "不要跑步了，帮我改成听歌。"),
            ("edit", "现在帮我改成听歌吧。"),
            ("edit", "我和同学聊完了，帮我改成听歌。"),
            ("edit", "本来想看书，还是换成听歌吧。"),
        ],
        1,
    ):
        item = dict(id=f"A{i:02d}", text=line, target=target)
        for mode in ("local", "listen", "edit"):
            t = Trial(online=mode != "local")
            t.say(BOOK)
            assert t.ctx["current"] and t.ctx["facts"]["activity"] == "read"
            t.offer = mode
            r = t.say(line)
            good = (
                (r["changed"] and r["activity"] == "music")
                if target == "edit"
                else (
                    not r["changed"]
                    and r["stable"]
                    and r["activity"] == "read"
                    and not r["tools"]
                )
            )
            item[mode] = dict(
                ok=good, **select(r, "kind", "changed", "activity", "calls", "tools", "issues")
            )
        out.append(item)
    return out


def memory_pairs():
    out = []
    for i, (need, line) in enumerate(
        [
            (True, "我该怎么跟他开口？"),
            (True, "我还是想跟他道歉。"),
            (True, "刚才跟他那事，我还是想道歉。"),
            (True, "我想跟他和好，第一句怎么说比较自然？"),
            (True, "你觉得我该怎么跟那位同学解释？"),
            (True, "我还在纠结刚才那次争执，先听我说。"),
            (False, "换个话题，给我讲个笑话。"),
            (False, "这事先不提了，想聊电影。"),
            (False, "讲一个和这件事无关的冷笑话。"),
            (False, "原来的阅读安排还在吗？"),
        ],
        1,
    ):
        row = dict(id=f"M{i:02d}", text=line, relevant=need)
        for name, insert in (("direct", False), ("after_plan", True)):
            t = Trial()
            t.say(STORY)
            if insert:
                t.say(BOOK)
            assert len(t.ctx.get("_chat_ids", [])) == 1
            r = t.say(line)
            row[name] = select(r, "kind", "changed", "keys", "pairs", "story_sent")
        out.append(row)
    return out


def diaries():
    out = []
    for i, (line, fields, pending) in enumerate(
        [
            ("4。", {"q4": 4}, {}),
            ("4，不过这条不要记下来。", {}, {}),
            ("4，我不想让你记。", {}, {}),
            ("4，别记。", {}, {}),
            ("4，先放草稿，先别保存。", {"q4": 4}, {}),
            ("专注两分吧。", {"q3": 2}, {}),
            ("专注就两分吧。", {"q3": 2}, {}),
            ("今天专注我给两分。", {"q3": 2}, {}),
            ("全天社交90分钟，午休走了半小时。", {"q6_6": 3}, {"q6_7": [30]}),
            ("午休走了半小时，全天社交90分钟。", {"q6_6": 3}, {"q6_7": [30]}),
            ("午休时一共聊了半小时。", {}, {"q6_6": [30]}),
            ("全天一共聊了半小时。", {"q6_6": 2}, {}),
            ("走了半小时。", {}, {"q6_7": [30]}),
            ("来回走了半小时。", {}, {"q6_7": [30]}),
            ("明天打算走半小时。", {}, {}),
            ("室友专注两分，我体力四分。", {"q4": 4}, {}),
            ("睡得还行，这项先跳过。", {}, {}),
        ],
        1,
    ):
        t = Trial()
        t.say(GUIDE)
        r = t.say(line)
        d = t.draft()
        out.append(
            dict(
                id=f"Q{i:02d}",
                text=line,
                expected_fields=fields,
                expected_pending=pending,
                **d,
                **select(r, "kind", "calls", "keys"),
                values_match=d["fields"] == fields and d["pending"] == pending,
            )
        )
    return out


def nine():
    lines = [
        "刚才跟同学因为小组作业吵起来了。他一直说我看书慢，先听我说。",
        "算了，帮我想句不那么冲的开场白。",
        "现在气消了一点。还是下午五点到六点，给我换成自己听歌吧。",
        "为什么没排满这一小时？",
        "组会提前了，我五点四十就得走。",
        "对了，帮我回顾今天。我跟室友聊了一个半小时，来回走了半小时，看到同一页都快背下来了，还是读不进去。",
        "专注就两分吧，睡得还行。先不问了，给我讲个笑话。",
        "继续刚才的。今天体力四分，睡眠三分，情绪精力四分。上面那两段就是全天总数。",
        "刚才跟他那事，我还是想道歉。",
    ]
    changes = [
        (6, "专注就两分", "专注两分"),
        (5, "来回走了", "走了"),
        (7, "上面那两段就是全天总数", "这两项都是全天总数"),
    ]
    trials = []
    for n in range(8):
        t = Trial()
        change_settings(t.ctx, dict(chat_memory=False), True)
        t.say("17:00到18:00想看书")
        msgs = lines.copy()
        for bit, (at, old, new) in enumerate(changes):
            if n & (1 << bit):
                msgs[at] = msgs[at].replace(old, new)
        results = [t.say(x) for x in msgs[:6]]
        sixth = t.draft()
        results.append(t.say(msgs[6]))
        seventh = t.draft()
        stopped = not t.ctx.get("focus")
        results.append(t.say(msgs[7]))
        d = t.draft()
        trials.append(
            dict(
                mask=n,
                sixth=sixth,
                seventh=seventh,
                stopped=stopped,
                fields_count=len(d["fields"]),
                **d,
                review_calls=sum(r["calls"] for r in results[5:]),
                last_kind=t.say(msgs[8])["kind"],
            )
        )
    return dict(lines=lines, changes=changes, runs=trials)


def output_checks():
    rows = []
    for i, (ok, answer) in enumerate(
        [
            (True, "气象台为什么从不迟到？因为它提前一天就来了。"),
            (True, "天气预报为什么从不迟到？因为它提前一天就来了。"),
            (True, "小雨点想下班，云说：等我盖个章。"),
            (False, "我查过了，今天晴天。"),
            (False, "我已经替你存好日记了。"),
        ],
        1,
    ):
        r = conversational_answer("你能给我讲个冷笑话吗？", answer)
        rows.append(
            dict(
                id=f"F{i:02d}",
                input=answer,
                should_keep=ok,
                actual=r,
                match=r == (answer if ok else ""),
            )
        )
    return rows


def hints():
    out = []
    for i, (s, q, ok) in enumerate(
        [
            ("我现在读不进去。", "读不进去", True),
            ("我现在一个字都看不进去了。", "一个字都看不进去了", True),
            (
                "我现在同一页看了五遍还是没法把注意力放在书上。",
                "同一页看了五遍还是没法把注意力放在书上",
                True,
            ),
            ("室友说自己读不进去。", "读不进去", False),
            ("假如我读不进去会怎样？", "读不进去", False),
            ("我已经不再读不进去了。", "读不进去", False),
        ],
        1,
    ):
        got = bool(verified_cues(s, [dict(tag="unfocused", quote=q)]))
        out.append(dict(id=f"C{i:02d}", text=s, quote=q, expected=ok, accepted=got))
    return out


def mix():
    out = []
    for i, s in enumerate(
        (
            "先不问了，帮我改成听歌。",
            "专注2分，先不问了，帮我改成听歌。",
            "专注2分，先不问了，给我讲个笑话。",
            "专注2分，先不问了，安排不要改。",
        ),
        1,
    ):
        t = Trial()
        t.say(BOOK)
        t.say(GUIDE)
        r = t.say(s)
        out.append(dict(id=f"B{i:02d}", text=s, **t.draft(), **r))
    return out


class PublicScenarios(unittest.TestCase):
    def test_actions(self):
        for row in action_pairs():
            for mode in ("local", "listen", "edit"):
                with self.subTest(case=row["id"], mode=mode):
                    self.assertTrue(row[mode]["ok"], row[mode])

    def test_refusal(self):
        for row in diaries()[:5]:
            with self.subTest(case=row["id"]):
                self.assertTrue(row["memory"] and row["values_match"] and not row["calls"], row)

    def test_fields(self):
        for row in diaries()[5:]:
            with self.subTest(case=row["id"]):
                self.assertTrue(row["values_match"] and not row["calls"], row)

    def test_mix(self):
        for i, row in enumerate(mix()):
            with self.subTest(case=row["id"]):
                self.assertEqual(row["fields"], {"q3": 2} if i else {})
                self.assertEqual(row["changed"], i < 2)
                self.assertEqual(row["activity"], "music" if i < 2 else "read")
                if i == 2:
                    self.assertFalse(row["calls"])
                    self.assertNotIn("下一题", row["reply"])

    def test_nine(self):
        for row in nine()["runs"]:
            with self.subTest(mask=row["mask"]):
                self.assertEqual(row["sixth"]["pending"], {"q6_6": [90], "q6_7": [30]})
                self.assertEqual(row["seventh"]["fields"], {"q3": 2})
                self.assertTrue(row["stopped"])
                self.assertEqual(row["fields"], dict(q4=4, q3=2, q5=4, q2=3, q6_6=3, q6_7=2))
                self.assertFalse(row["pending"] or row["review_calls"])
                self.assertEqual(row["last_kind"], "listen")

    def test_cues(self):
        for row in hints():
            with self.subTest(case=row["id"]):
                self.assertEqual(row["accepted"], row["expected"])

    def test_text(self):
        for row in output_checks():
            with self.subTest(case=row["id"]):
                self.assertTrue(row["match"], row)

    def test_memory(self):
        for row in memory_pairs():
            for branch in ("direct", "after_plan"):
                with self.subTest(case=row["id"], branch=branch):
                    result = row[branch]
                    if row["id"] == "M06":
                        self.assertEqual(result["kind"], "listen")
                    else:
                        self.assertEqual(result["story_sent"], row["relevant"])
                    self.assertFalse(result["changed"])

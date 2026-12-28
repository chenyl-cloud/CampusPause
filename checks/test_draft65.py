"""Verify source, consent and version at the browser command / model boundary."""

from checks.support64 import Dialogue, call


def change(k, v, evidence, op="set", **kw):
    return dict(field=k, value=v, evidence=evidence, op=op, **kw)


def diary(*ops, day="today", **kwargs):
    return call("update_diary_draft", day=day, operations=list(ops), **kwargs)


class Versions(Dialogue):
    def test_same_values_order_and_focus_are_versioned_by_effect(self):
        text = "我睡眠三分，体力四分。"
        q2 = change("q2", 3, "睡眠三分")
        q4 = change("q4", 4, "体力四分")
        self.send(text, diary(q2, q4), "好。")
        first = self.ctx["drafts"][self.ctx["day"]]
        result = self.send(text, diary(q2, change("q4", 4, text)), "好。")
        self.assertFalse(result["trace"][0]["summary"]["changed"])
        self.assertEqual(first, self.ctx["drafts"][self.ctx["day"]])
        self.send("体力四分，睡眠三分。", diary(q4, q2), "请核对。")
        latest = self.ctx["drafts"][self.ctx["day"]]
        self.assertNotEqual(latest["version"], first["version"])
        self.assertEqual(latest["last_user_fields"], ["q4", "q2"])
        stale = self.send(text, diary(q2, q4, base_version=first["version"]), "没改。")
        self.assertFalse(stale["trace"][0]["ok"])
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]], latest)
        self.send(
            "后一个加一档",
            diary(change("q2", 1, "后一个加一档", op="adjust", unit="step")),
            "看一下。",
        )
        last = self.ctx["drafts"][self.ctx["day"]]
        self.assertEqual(last["answers"], dict(q2=4, q4=4))
        self.assertEqual(last["last_user_fields"], ["q2"])

    def test_missing_base_is_bound_to_visible_snapshot(self):
        text = "睡眠三分"

        def race(_):
            from campuspause import drafts

            drafts.edit(self.ctx, dict(day="today", values={"q4": 2}, version="d0", action="form"))
            return diary(change("q2", 3, text))

        t = self.send(text, race, "稍等。")
        self.assertFalse(t["trace"][0]["ok"])
        self.assertIn("版本", t["trace"][0]["summary"]["error"])
        self.assertEqual(self.ctx["drafts"][self.ctx["day"]]["answers"], {"q4": 2})

    def test_same_manual_values_do_not_expire_save_and_evidence(self):
        day = self.view["day"]

        def form(version):
            return self.op("draft", day=day, version=version, action="form", values={"q4": 4})[
                "drafts"
            ][day]

        old = form("d0")
        self.assertEqual(old, form(old["version"]))
        self.op("save", day=day, version=old["version"], confirmed=True)
        self.assertEqual(self.view["diary"], [{"day": day, "q4": 4}])


class Evidence(Dialogue):
    def test_references_match_only_visible_user_text_and_same_day(self):
        first = self.send("早上看两页就切屏。", "我猜你在等电话。")
        text = "下午也这样，全天都读不进去。"
        quotes = [dict(turn_id=first["id"], quote="看两页就切屏"), dict(quote="下午也这样")]

        def attempt(ref, day="today"):
            return self.send(text, diary(change("q3", 2, ref, "suggest"), day=day), "先核对一下。")

        for invalid in (
            [dict(turn_id=first["id"], quote="等电话")],
            [dict(turn_id="absent", quote="看两页就切屏")],
            "看两页就切屏",
            [],
            [dict(turn_id=first["id"], quote="看两页就切屏", role="assistant")],
        ):
            self.assertFalse(attempt(invalid)["trace"][0]["ok"])
        self.assertFalse(attempt(quotes, "yesterday")["trace"][0]["ok"])
        self.assertFalse(self.ctx["drafts"])
        self.assertTrue(attempt(quotes)["trace"][0]["ok"])
        draft = self.ctx["drafts"][self.ctx["day"]]
        self.assertEqual(draft["suggestions"], {"q3": 2})
        self.assertFalse(draft["answers"])
        self.assertNotIn("切屏", str(draft))
        self.assertFalse(self.ctx["diary"])
        self.send(
            "下午实验我其实很投入，全天专注四分。",
            diary(change("q3", 4, "全天专注四分")),
            "听清了。",
        )
        stale = self.send("那之前呢？", diary(change("q3", 1, quotes[:1])), "不改。")
        self.assertFalse(stale["trace"][0]["ok"])
        updated = self.ctx["drafts"][self.ctx["day"]]
        self.assertEqual(updated["answers"], {"q3": 4})
        self.assertFalse(updated["suggestions"])
        self.assertIn("实验", str(self.http.payloads[-1]))
        self.assertIn("切屏", str(self.http.payloads[-1]))

    def test_no_or_truncated_history_and_quoted_drafting_are_not_sources(self):
        quoted = self.send("把“体力三分”改写给室友。", "三分。")
        first = self.send("我昨晚睡得好。", "挺好。")

        def check(tid, quote, msg):
            t = self.send(msg, diary(change("q4", 3, [dict(turn_id=tid, quote=quote)])), "不确定。")
            self.assertFalse(t["trace"][0]["ok"])

        check(quoted["id"], "体力三分", "你说呢")
        check(first["id"], "我昨晚睡得好", "不要看之前的聊天。")
        for i in range(8):
            self.send("墨迹" * 480, "书签" * 480)
        check(first["id"], "昨晚睡得好", "好了吗")
        self.assertNotIn(first["id"], str(self.http.payloads[-2]["messages"]))
        self.assertFalse(self.ctx["drafts"])

    def test_rejected_or_removed_field_cannot_be_restored_from_history(self):
        text = "全天心里绷得很紧。"
        self.op("consent", enabled=True)
        self.http.queue.extend([diary(change("q5", 2, text, "suggest")), "要采纳吗？"])
        view = self.op("chat", text=text)
        day = view["day"]
        draft = view["drafts"][day]
        origin = view["turns"][-1]["id"]
        self.op("draft", day=day, action="reject", field="q5", version=draft["version"])
        self.http.queue.extend(
            [diary(change("q5", 2, [dict(turn_id=origin, quote=text)])), "好的。"]
        )
        view = self.op("chat", text="接着讲。")
        self.assertFalse(view["drafts"][day]["answers"])
        self.http.queue.extend([diary(change("q4", 3, "体力三分")), "先看草稿。"])
        view = self.op("chat", text="体力三分")
        self.http.queue.extend(
            [diary(dict(op="remove", field="q4", evidence="撤销体力")), "清掉了。"]
        )
        self.op("chat", text="撤销体力")
        self.http.queue.append("好。")
        self.op("chat", text="接着聊。")
        self.assertNotIn("体力三分", str(self.http.payloads[-1]["messages"]))
        self.assertFalse(self.view["drafts"][day]["answers"])

    def test_withdrawn_history_cannot_authorize_a_plan(self):
        t = self.send("我在考虑今天两点到三点读书。", "你先想想。")
        reply = self.send(
            "后面再说。",
            call(
                "plan_activity",
                action="create",
                day="today",
                start="14:00",
                end="15:00",
                activity="read",
                evidence=[dict(turn_id=t["id"], quote="两点到三点读书")],
            ),
            "好。",
        )
        self.assertFalse(reply["trace"][0]["ok"])
        self.assertIsNone(self.ctx["current"])

"""Browser fixtures for V7 automated UI checks. Only the remote LLM endpoint is synthetic."""

import json
import sys
from tempfile import TemporaryDirectory

from campuspause.agent import Assistant
from campuspause.remote import DeepSeek
from campuspause.service import Service
from campuspause.web import Server
from checks.support64 import NOW, call, completion

failed = set()


def respond(payload, timeout):
    messages = payload["messages"]
    if messages[-1]["role"] == "tool":
        result = json.loads(messages[-1]["content"])
        if result.get("status") != "ok":
            return completion("这次没有改动。")
        if "answers" in result:
            if result.get("forecast") and result["forecast"].get("status") == "ok":
                pct = round(result["forecast"]["probability"] * 100, 1)
                return completion(f"已更新昨天的专注和情绪，六题网络估算今晚低精力概率 {pct}%，已为你调整安排。")
            return completion("已把你说的内容更新到回顾里，随时可以修改或撤回。")
        return completion("已更新安排。")
    data = json.loads(messages[-1]["content"])
    text = data["message"]
    if "赶报告" in text and "读会儿书" in text:
        return completion(
            [
                call(
                    "update_diary",
                    uid="c_diary",
                    day="yesterday",
                    q3=2,
                    q5=2,
                    inferred_fields=["q3", "q5"],
                ),
                call(
                    "plan_activity",
                    uid="c_plan",
                    action="create",
                    day="today",
                    start="17:00",
                    end="18:00",
                    activity="read",
                    buffer=10,
                    no_backup=True,
                ),
            ]
        )
    if text == "今天体力3分，专注很费劲":
        return completion(
            call(
                "update_diary",
                day="today",
                q4=3,
                q3=2,
                inferred_fields=["q3"],
            )
        )
    if text.startswith("重发测试") and text not in failed:
        failed.add(text)
        return completion("")
    if text == "改成听歌":
        return completion(call("plan_activity", action="edit", activity="music"))
    if text == "请安排阅读":
        return completion(
            call(
                "plan_activity",
                action="create",
                day="today",
                start="17:00",
                end="18:00",
                activity="read",
                alternative="music",
            )
        )
    if text == "这轮别记，听我说说就好。":
        return completion("你慢慢说。")
    if text == "这轮别记，给个室内建议":
        return completion(
            call(
                "plan_activity",
                uid="c_ephem",
                action="create",
                day="today",
                start="15:00",
                end="16:00",
                activity="stretch",
                place="inside",
                weather_use="omit_turn",
            )
        )
    if text == "强调一处":
        return completion("**要点** <img src=x onerror=alert(1)>")
    return completion("你好，今天过得怎样？")


if __name__ == "__main__":
    bot = Assistant(provider=None if "--empty" in sys.argv else DeepSeek(transport=respond))
    with (
        TemporaryDirectory() as scratch,
        Server(Service(scratch, assistant=bot, clock=lambda: NOW), 0) as server,
    ):
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()

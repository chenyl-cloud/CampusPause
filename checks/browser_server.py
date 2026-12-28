"""Browser fixtures. Only the external language endpoint is synthetic."""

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
            return completion("我把你说的内容放进了草稿，专注那项可以自己选。")
        return completion("已更新安排。")
    data = json.loads(messages[-1]["content"])
    text = data["message"]
    if text == "今天体力3分，专注很费劲":
        return completion(
            call(
                "update_diary_draft",
                day="today",
                base_version="d0",
                operations=[
                    dict(op="set", field="q4", value=3, evidence="体力3分"),
                    dict(op="suggest", field="q3", value=2, evidence="专注很费劲"),
                ],
            )
        )
    if text.startswith("重发测试") and text not in failed:
        failed.add(text)
        return completion("")
    if text == "改成听歌":
        return completion(
            call(
                "plan_activity",
                action="edit",
                base_id=data["state"]["active"]["id"],
                activity="music",
                evidence=text,
            )
        )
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
                evidence=text,
            )
        )
    if text == "这轮别记，听我说说就好。":
        return completion("你慢慢说。")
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

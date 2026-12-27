"""Scripted replies at the external HTTP boundary only. No product test mode."""

import json
import unittest
from copy import deepcopy
from datetime import datetime
from tempfile import TemporaryDirectory

from campuspause.agent import Assistant, workspace
from campuspause.clock import ZONE
from campuspause.remote import DeepSeek
from campuspause.service import Service

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=ZONE)


def call(name, params=None, uid=None, **kw):
    args = params if params is not None else kw
    return dict(
        id=uid or "c_" + name,
        type="function",
        function=dict(
            name=name,
            arguments=args if isinstance(args, str) else json.dumps(args, ensure_ascii=False),
        ),
    )


def completion(item):
    if isinstance(item, Exception):
        raise item
    if isinstance(item, str):
        msg = dict(role="assistant", content=item)
    elif isinstance(item, dict) and "id" not in item:
        return item
    else:
        msg = dict(
            role="assistant", content=None, tool_calls=item if isinstance(item, list) else [item]
        )
    return dict(
        choices=[
            dict(message=msg, finish_reason="tool_calls" if msg.get("tool_calls") else "stop")
        ],
        usage=dict(prompt_tokens=10, completion_tokens=11),
    )


class Script:
    def __init__(self, *items):
        self.queue = list(items)
        self.payloads = []

    def __call__(self, payload, timeout):
        self.payloads.append(deepcopy(payload))
        item = self.queue.pop(0)
        return completion(item(payload) if callable(item) else item)


class Dialogue(unittest.TestCase):
    def setUp(self):
        self.http = Script()
        self.bot = Assistant(provider=DeepSeek(transport=self.http))
        self.ctx = workspace("personal", day=str(NOW.date()), now="09:00")
        self.ctx["settings"]["online"] = True
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.service = Service(self.tmp.name, assistant=self.bot, clock=lambda: NOW)
        self.owner = "a" * 48
        self.view = self.service.read(self.owner, "personal")

    def send(self, text, *messages):
        self.http.queue.extend(messages)
        return self.bot.send(self.ctx, text)

    def op(self, op, **kwargs):
        self.view = self.service.change(
            self.owner,
            dict(op=op, space=self.view["space"], revision=self.view["revision"], **kwargs),
        )
        return self.view

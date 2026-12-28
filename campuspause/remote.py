"""The only production language transport. No client URLs, redirects or automatic retries."""

import http.client
import json
import re
import urllib.error
import urllib.request
from time import perf_counter

from .protocol import SCHEMAS, decode
from .transport import https

TOOL_MODEL = "deepseek-flash"
ENDPOINT = "https://api.deepseek.com/chat/completions"
REQUEST_LIMIT = 5
TOOL_LIMIT = 6
DEFAULT_THINKING = "enabled"
# Thinking shares the completion budget with the tool arguments and visible answer.
COMPLETION_BUDGET = 4096


class RemoteError(Exception):
    pass


class DeepSeek:
    def __init__(self, *, key=None, transport=None, reserve=None, thinking=DEFAULT_THINKING):
        if thinking not in ("enabled", "disabled"):
            raise ValueError("不支持的推理设置")
        self.thinking = thinking
        if not key and transport is None:
            raise ValueError("尚未配置 DeepSeek")
        self._key = key
        self.transport = transport or self.post
        self.reserve = reserve

    def post(self, payload, timeout):
        req = urllib.request.Request(
            ENDPOINT,
            data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(),
            headers={"Authorization": "Bearer " + self._key, "Content-Type": "application/json"},
        )
        with https(req, timeout) as reply:
            if reply.geturl() != ENDPOINT:
                raise RemoteError("endpoint")
            return decode(reply.read(256_000))

    def complete(self, messages, attempts, *, final=False, authorized):
        payload = dict(
            model=TOOL_MODEL,
            thinking=dict(type=self.thinking),
            max_tokens=COMPLETION_BUDGET,
            messages=list(messages),
            tools=SCHEMAS,
            tool_choice="none" if final else "auto",
        )
        if self.thinking == "disabled":
            payload["temperature"] = 0.35
        if not authorized():
            raise RemoteError("cancelled")
        if len(attempts) >= REQUEST_LIMIT:
            raise RemoteError("limit")
        start = perf_counter()
        log = dict(step=len(attempts) + 1, final=final, ok=False)
        attempts.append(log)
        try:
            if self.reserve:
                self.reserve()
            if not authorized():
                raise RemoteError("cancelled")
            result = self.transport(payload, timeout=30)
            if not authorized():
                raise RemoteError("cancelled")
            usage = result.get("usage", {})
            log["usage"] = {
                k: v
                for k, v in usage.items()
                if k
                in ("prompt_tokens", "completion_tokens", "total_tokens", "prompt_cache_hit_tokens")
                and type(v) is int
            }
            item = result["choices"][0]
            if item.get("finish_reason") in ("length", "content_filter"):
                raise RemoteError("incomplete")
            msg = item["message"]
            if msg.get("role") != "assistant":
                raise RemoteError("malformed")
            calls = msg.get("tool_calls") or []
            text = msg.get("content") or ""
            if (
                not isinstance(text, str)
                or len(text) > 6000
                or not isinstance(calls, list)
                or len(calls) > TOOL_LIMIT
            ):
                raise RemoteError("malformed")
            text.encode("utf8")
            clean = dict(role="assistant", content=text.strip() or None)
            if calls:
                if final:
                    raise RemoteError("limit")
                # Forward required opaque provider state only within this tool loop.
                # No stack is used for retries, persisted histories or diagnostics.
                opaque = msg.get("reasoning_content")
                if self.thinking == "enabled" and isinstance(opaque, str):
                    clean["reasoning_content"] = opaque
                clean["tool_calls"] = []
                seen = set()
                for c in calls:
                    ident, fn = c["id"], c["function"]
                    if (
                        c.get("type") != "function"
                        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,130}", ident)
                        or ident in seen
                        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", fn["name"])
                        or not isinstance(fn["arguments"], str)
                        or len(fn["arguments"]) > 10000
                    ):
                        raise RemoteError("malformed")
                    fn["arguments"].encode("utf8")
                    seen.add(ident)
                    clean["tool_calls"].append(
                        dict(
                            type="function",
                            id=ident,
                            function=dict(name=fn["name"], arguments=fn["arguments"]),
                        )
                    )
            elif not clean["content"]:
                raise RemoteError("empty")
            log["ok"] = True
            return clean
        except urllib.error.HTTPError as exc:
            log["error"] = {401: "auth", 403: "auth", 402: "balance", 429: "rate"}.get(
                exc.code, "network" if exc.code >= 500 else "request"
            )
            exc.close()
        except (OSError, http.client.HTTPException):
            log["error"] = "network"
        except (
            TypeError,
            KeyError,
            ValueError,
            IndexError,
            AttributeError,
            RecursionError,
            OverflowError,
        ):
            log["error"] = "malformed"
        except RemoteError as error:
            log["error"] = str(error)
        finally:
            log["ms"] = round((perf_counter() - start) * 1000, 2)
        raise RemoteError(log["error"])

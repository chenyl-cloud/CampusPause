"""Technical output safety check only. Never police or rewrite natural Chinese prose."""

import re

from . import guard

PROTOCOL_LEAK = re.compile(r"<[/]?(?:[｜|]+DSML[｜|]+|tool_calls?\b|function_calls?\b)", re.I)


def check(ctx, reply, turn):
    """Block only leaked tool markup or credentials; leave wording and tone to the model."""
    if PROTOCOL_LEAK.search(reply):
        return "请用自然语言直接回答，不要输出工具调用标签或协议标记"
    if guard.PRIVATE_CONFIG.search(reply):
        return "不能在回复中包含密钥或凭据"
    return None

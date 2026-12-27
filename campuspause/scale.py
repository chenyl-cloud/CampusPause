"""Finite, self-reported all-day activity amounts. Never add fragments."""


def bucket(n):
    if type(n) is not int or not 0 <= n <= 1440:
        raise ValueError("全天分钟数应在 0 到 1440 之间")
    return 1 + sum(n >= limit for limit in (1, 60, 120, 240, 481))

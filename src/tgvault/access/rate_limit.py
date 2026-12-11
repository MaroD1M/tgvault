"""入库限流：按来源的滑动窗口计数器。

纯内存、可注入时钟，便于单元测试；进程重启后计数自然清零。
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable


def rate_limit_key(kind: str, tg_id: int | None, sender_id: int | None) -> str:
    """用户按发送者计数，频道/群组按聊天计数。"""
    if kind == "user":
        ident = tg_id if tg_id is not None else sender_id
        return f"user:{ident}"
    return f"{kind}:{tg_id}"


class RateLimiter:
    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._events: dict[str, deque[float]] = {}

    def allow(self, key: str, limit: int, window: float = 60.0) -> bool:
        """窗口内未达上限则记一次并返回 True，否则返回 False。"""
        if limit <= 0:
            return False
        now = self._clock()
        events = self._events.setdefault(key, deque())
        cutoff = now - window
        while events and events[0] <= cutoff:
            events.popleft()
        if len(events) >= limit:
            return False
        events.append(now)
        return True

    def check(self, key: str, limit: int, window: float = 60.0) -> bool:
        return self.allow(key, limit, window)

    def is_allowed(self, key: str, limit: int, window: float = 60.0) -> bool:
        return self.allow(key, limit, window)

    def reset(self, key: str | None = None) -> None:
        if key is None:
            self._events.clear()
        else:
            self._events.pop(key, None)

    def clear(self) -> None:
        self._events.clear()

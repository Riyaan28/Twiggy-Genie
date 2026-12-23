"""Process-local sliding-window limits for the single-worker deployment."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from math import ceil

from app.core.errors import AppError, ErrorCode


class RateLimiter:
    def __init__(self, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._now = monotonic
        self._lock = threading.Lock()
        self._windows: dict[str, deque[float]] = {}

    def check(self, limits: list[tuple[str, int]], seconds: int = 60) -> None:
        now = self._now()
        with self._lock:
            if len(self._windows) >= 10000:
                self._windows = {
                    key: values
                    for key, values in self._windows.items()
                    if values and values[-1] > now - seconds
                }
            for key, limit in limits:
                values = self._windows.get(key, deque())
                while values and values[0] <= now - seconds:
                    values.popleft()
                if len(values) >= limit:
                    retry = max(1, ceil(values[0] + seconds - now))
                    raise AppError(ErrorCode.RATE_LIMITED, details={"retry_after": retry})
            if len(self._windows) >= 10000 and any(key not in self._windows for key, _ in limits):
                raise AppError(ErrorCode.RATE_LIMITED, details={"retry_after": seconds})
            for key, _ in limits:
                self._windows.setdefault(key, deque()).append(now)

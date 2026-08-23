from __future__ import annotations
import random
import time
from collections import deque
from typing import Callable

class Pacer:
    """Enforces a minimum, jittered gap between consecutive Instagram calls.

    Instagram calls are single-flight; this is the throttle in front of them.
    """

    def __init__(self, min_gap: float = 1.2, jitter: float = 0.4,
                 rng: random.Random | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._min_gap = min_gap
        self._jitter = jitter
        self._rng = rng or random.Random()
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            target = self._min_gap + self._rng.uniform(0, self._jitter)
            remaining = target - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock() + remaining
        self._last = now

class AdaptiveSchedule:
    """Poll fast just after activity, slowly when idle — always jittered."""

    def __init__(self, active: tuple[float, float] = (8, 12),
                 idle: tuple[float, float] = (90, 150),
                 active_window: float = 300,
                 rng: random.Random | None = None) -> None:
        self._active = active
        self._idle = idle
        self._active_window = active_window
        self._rng = rng or random.Random()

    def next_delay(self, now: float, last_activity: float) -> float:
        lo, hi = self._active if (now - last_activity) <= self._active_window else self._idle
        return self._rng.uniform(lo, hi)

class Backoff:
    """Exponential backoff for rate limits. Never retries into a challenge —
    that decision belongs to the challenge state machine, not here."""

    def __init__(self, base: float = 60, factor: float = 2, cap: float = 3600) -> None:
        self._base, self._factor, self._cap = base, factor, cap
        self._attempt = 0

    def next_delay(self) -> float:
        delay = min(self._base * (self._factor ** self._attempt), self._cap)
        self._attempt += 1
        return delay

    def reset(self) -> None:
        self._attempt = 0

class SendCap:
    """Outbound rate limits. Refuses loudly; callers must surface the refusal."""

    def __init__(self, per_hour: int = 30, new_convos_per_day: int = 3,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._per_hour = per_hour
        self._per_day = new_convos_per_day
        self._clock = clock
        self._sends: deque[float] = deque()
        self._convos: deque[float] = deque()

    def _prune(self, window: deque[float], age: float) -> None:
        cutoff = self._clock() - age
        while window and window[0] < cutoff:
            window.popleft()

    def allow_send(self) -> bool:
        self._prune(self._sends, 3600)
        return len(self._sends) < self._per_hour

    def record_send(self) -> None:
        self._sends.append(self._clock())

    def allow_new_convo(self) -> bool:
        self._prune(self._convos, 86400)
        return len(self._convos) < self._per_day

    def record_new_convo(self) -> None:
        self._convos.append(self._clock())

from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime
from typing import Any, Callable

from igdc.core.pacing import AdaptiveSchedule

log = logging.getLogger(__name__)


class Poller:
    """Polls the Instagram inbox on a jittered, adaptive schedule and hands
    threads whose activity advanced to the router.

    Never a fixed interval — a metronome is a bot signal.
    """

    def __init__(self, ig: Any, router: Any,
                 schedule: AdaptiveSchedule | None = None,
                 on_error: Callable[[Exception], Any] | None = None,
                 inbox_limit: int = 20,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.ig = ig
        self.router = router
        self.schedule = schedule or AdaptiveSchedule()
        self.on_error = on_error
        self._inbox_limit = inbox_limit
        self._clock = clock
        self._last_activity: dict[str, datetime] = {}
        self._last_change = clock()
        self._running = False

    async def tick(self) -> int:
        """One poll pass. Returns how many threads were handled."""
        snapshots = await asyncio.to_thread(self.ig.fetch_inbox, self._inbox_limit)
        handled = 0
        for snap in snapshots:
            previous = self._last_activity.get(snap.thread_id)
            if previous is not None and snap.last_activity <= previous:
                continue
            try:
                await self.router.handle_thread(snap)
            except Exception as exc:
                # One bad thread must not cost us the whole tick.
                log.exception("thread %s failed this tick: %s", snap.thread_id, exc)
                if self.on_error is not None:
                    result = self.on_error(exc)
                    if asyncio.iscoroutine(result):
                        await result
                continue
            # Recorded only after a successful handle, so a failure retries.
            self._last_activity[snap.thread_id] = snap.last_activity
            handled += 1
        if handled:
            self._last_change = self._clock()
        return handled

    async def run(self) -> None:
        """Loop `tick()` forever with jittered, activity-adaptive delays."""
        self._running = True
        while self._running:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("poll tick failed: %s", exc)
                if self.on_error is not None:
                    result = self.on_error(exc)
                    if asyncio.iscoroutine(result):
                        await result
            delay = self.schedule.next_delay(now=self._clock(), last_activity=self._last_change)
            await asyncio.sleep(delay)

    def stop(self) -> None:
        self._running = False

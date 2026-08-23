from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime
from typing import Any, Callable

from igdc.core.pacing import AdaptiveSchedule

log = logging.getLogger(__name__)

# How often to re-check a paused bridge. Not a poll interval — while paused the
# poller makes no Instagram calls at all, so there is nothing to jitter.
PAUSED_RECHECK_SECONDS = 5.0


class Poller:
    """Polls the Instagram inbox on a jittered, adaptive schedule and hands
    threads whose activity advanced to the router.

    Never a fixed interval — a metronome is a bot signal.
    """

    def __init__(self, ig: Any, router: Any,
                 schedule: AdaptiveSchedule | None = None,
                 on_error: Callable[[Exception], Any] | None = None,
                 inbox_limit: int = 20,
                 clock: Callable[[], float] = time.monotonic,
                 challenge: Any = None) -> None:
        self.ig = ig
        self.router = router
        self.schedule = schedule or AdaptiveSchedule()
        self.on_error = on_error
        self._inbox_limit = inbox_limit
        self._clock = clock
        self._last_activity: dict[str, datetime] = {}
        self._last_change = clock()
        self._running = False
        self.challenge = challenge
        self.ticks = 0
        self.errors = 0
        self.last_tick_at: float | None = None
        self.next_delay: float | None = None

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
                self.errors += 1
                if self.on_error is not None:
                    result = self.on_error(exc)
                    if asyncio.iscoroutine(result):
                        await result
                continue
            # Recorded only after a successful handle, so a failure retries.
            self._last_activity[snap.thread_id] = snap.last_activity
            handled += 1
        # After the tick, so a conversation that just moved to the top of the
        # Instagram inbox moves to the top of the Discord sidebar too.
        sync = getattr(self.router, "sync_sidebar", None)
        if sync is not None:
            try:
                await sync(snapshots)
            except Exception as exc:
                log.warning("sidebar sync failed: %s", exc)
        if handled:
            self._last_change = self._clock()
        self.ticks += 1
        self.last_tick_at = time.time()
        return handled

    async def run(self) -> None:
        """Loop `tick()` forever with jittered, activity-adaptive delays."""
        self._running = True
        while self._running:
            if self.challenge is not None and not self.challenge.running:
                # Never poll past a challenge, a block, or a manual pause.
                await asyncio.sleep(PAUSED_RECHECK_SECONDS)
                continue
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.exception("poll tick failed: %s", exc)
                self.errors += 1
                if self.on_error is not None:
                    result = self.on_error(exc)
                    if asyncio.iscoroutine(result):
                        await result
            delay = self.schedule.next_delay(now=self._clock(), last_activity=self._last_change)
            self.next_delay = delay
            await asyncio.sleep(delay)

    def stop(self) -> None:
        self._running = False

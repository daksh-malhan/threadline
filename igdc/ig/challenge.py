from __future__ import annotations

import asyncio
import logging
from enum import Enum
from typing import Any, Callable

from igdc.ig.client import IGChallenge, IGRateLimited

log = logging.getLogger(__name__)


class BridgeState(Enum):
    """Whether the poller is allowed to talk to Instagram."""

    RUNNING = "running"
    PAUSED_MANUAL = "paused (manual)"
    PAUSED_CHALLENGE = "paused (instagram challenge)"
    PAUSED_RATE_LIMIT = "paused (rate limited)"


class ChallengeManager:
    """State only — no timers, no auto-retry, no backoff that eventually pokes
    Instagram again.

    A challenge or a rate limit means a human has to look. The spec's rule is
    absolute: never retry into a block. Resolving a challenge therefore clears
    only the challenge; a manual pause underneath it stays.
    """

    def __init__(self, on_notify: Callable[[str], Any] | None = None) -> None:
        self._notify = on_notify
        self._manual = False
        self._blocked: BridgeState | None = None
        self.resolver: Callable[[str], Any] | None = None

    @property
    def state(self) -> BridgeState:
        if self._blocked is not None:
            return self._blocked
        return BridgeState.PAUSED_MANUAL if self._manual else BridgeState.RUNNING

    @property
    def running(self) -> bool:
        return self.state is BridgeState.RUNNING

    async def _say(self, text: str) -> None:
        log.warning("bridge: %s", text)
        if self._notify is None:
            return
        result = self._notify(text)
        if asyncio.iscoroutine(result):
            await result

    async def on_error(self, exc: Exception) -> BridgeState:
        if isinstance(exc, IGChallenge):
            self._blocked = BridgeState.PAUSED_CHALLENGE
            await self._say(
                "Instagram wants a challenge **code**. Polling is stopped and will not "
                "retry.\n"
                "This bridge never stores your password, so it cannot answer the "
                "challenge itself: run `uv run python -m igdc.ig.session login` in the "
                "terminal, then `/resume` here.")
        elif isinstance(exc, IGRateLimited):
            self._blocked = BridgeState.PAUSED_RATE_LIMIT
            await self._say(f"Instagram is rate limiting us — polling stopped, no retry. "
                            f"`/resume` when you are ready. ({exc})")
        return self.state

    async def submit_code(self, code: str) -> bool:
        """Only meaningful while a challenge is open. Returns whether Instagram
        accepted it."""
        if self.state is not BridgeState.PAUSED_CHALLENGE:
            return False
        if self.resolver is None:
            await self._say("There is no way to submit a code from here — this bridge "
                            "holds no password. Clear the challenge with "
                            "`uv run python -m igdc.ig.session login`, then `/resume`.")
            return False
        try:
            result = self.resolver(code)
            if asyncio.iscoroutine(result):
                result = await result
        except Exception as exc:
            await self._say(f"Instagram rejected that code: {exc}")
            return False
        if not result:
            await self._say("Instagram rejected that code.")
            return False
        self._blocked = None
        await self._say(f"Challenge cleared. Bridge is {self.state.value}.")
        return True

    def pause(self, reason: str = "manual") -> BridgeState:
        self._manual = True
        log.info("bridge paused: %s", reason)
        return self.state

    def resume(self) -> BridgeState:
        """Clears everything, including a rate-limit pause — the human is
        asserting they have looked."""
        self._manual = False
        self._blocked = None
        return self.state


__all__ = ["BridgeState", "ChallengeManager"]

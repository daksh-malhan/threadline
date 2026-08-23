from __future__ import annotations

import asyncio
import logging

from igdc.core.models import Message, Participant, ThreadSnapshot

log = logging.getLogger(__name__)


class Router:
    """Decides what crosses from Instagram into Discord, and forwards it.

    Every rule here exists to make delivery exactly-once in the face of a
    poller that re-reads the same window on every tick.
    """

    def __init__(self, store, inbox, ig, me_id: str) -> None:
        self.store, self.inbox, self.ig, self.me_id = store, inbox, ig, me_id

    def should_forward(self, msg: Message) -> bool:
        if self.store.is_outbound(msg.item_id):   # we sent it from Discord
            return False
        if self.store.has_seen(msg.item_id):
            return False
        cursor = self.store.get_cursor(msg.thread_id)
        if cursor is not None and msg.timestamp <= cursor:
            return False
        return True

    async def handle_thread(self, snap: ThreadSnapshot) -> int:
        thread_id = await self.inbox.ensure_thread(snap)
        messages = await asyncio.to_thread(self.ig.fetch_messages, snap.thread_id, 25)
        forwarded = 0
        for msg in sorted(messages, key=lambda m: m.timestamp):
            if not self.should_forward(msg):
                continue
            sender = snap.participant(msg.sender_id) or Participant(msg.sender_id, "unknown", "unknown")
            # post_message is what advances mark_seen/set_cursor — dedupe state
            # moves only after Discord has accepted the message, so a crash
            # mid-post re-forwards rather than loses.
            await self.inbox.post_message(thread_id, msg, sender)
            forwarded += 1
        return forwarded

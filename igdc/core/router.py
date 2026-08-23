from __future__ import annotations

import asyncio
import logging

from igdc.core.models import (
    Message, Participant, ReactionEvent, ThreadSnapshot, UnsendEvent,
)

log = logging.getLogger(__name__)


class Router:
    """Decides what crosses from Instagram into Discord, and forwards it.

    Every rule here exists to make delivery exactly-once in the face of a
    poller that re-reads the same window on every tick.
    """

    def __init__(self, store, inbox, ig, me_id: str, backfill_messages: int = 25,
                 me: Participant | None = None) -> None:
        self.store, self.inbox, self.ig, self.me_id = store, inbox, ig, me_id
        self.backfill_messages = backfill_messages
        # Instagram's `thread.users` excludes the logged-in account, so no
        # snapshot can name the sender of your own messages. Without this they
        # post to Discord as `@unknown`.
        self.me = me or Participant(me_id, "you", "you")
        # Which item ids we have mirrored per thread, so a vanished one reads
        # as an unsend rather than as noise.
        self._mirrored: dict[str, set[str]] = {}

    def should_forward(self, msg: Message) -> bool:
        if self.store.is_outbound(msg.item_id):   # we sent it from Discord
            return False
        if self.store.has_seen(msg.item_id):
            return False
        cursor = self.store.get_cursor(msg.thread_id)
        if cursor is not None and msg.timestamp <= cursor:
            return False
        return True

    async def _backfill(self, thread_id: int, snap: ThreadSnapshot) -> None:
        """A brand-new thread opens with recent history, so the conversation is
        not decapitated. Backfilled ids are marked seen and the cursor jumps to
        the newest of them, so the live loop resumes without re-posting."""
        history = await asyncio.to_thread(
            self.ig.fetch_messages, snap.thread_id, self.backfill_messages)
        # The newest message is what made this thread appear; it belongs in the
        # live feed below the history, not inside it. Everything older is context.
        context = sorted(history, key=lambda m: m.timestamp)[:-1]
        if not context:
            return
        await self.inbox.post_backfill(thread_id, context, snap)
        for msg in context:
            self.store.mark_seen(msg.item_id)
        self.store.set_cursor(snap.thread_id, max(m.timestamp for m in context))

    @staticmethod
    def _fingerprint(reactions: list[dict]) -> str:
        """Emoji and actor ids only — a reaction fingerprint is not message text."""
        return "|".join(sorted(f"{r.get('actor_id', '')}:{r.get('emoji', '')}" for r in reactions))

    def detect_events(self, ig_thread_id: str, rows: list[dict]) -> list[ReactionEvent | UnsendEvent]:
        """Diff a freshly fetched window against what we already mirrored.

        A reaction whose fingerprint changed is new; an item we forwarded that
        has vanished from a window still holding its neighbours was unsent.
        """
        events: list[ReactionEvent | UnsendEvent] = []
        present = set()
        for row in rows:
            item_id = row["item_id"]
            present.add(item_id)
            reactions = row.get("reactions") or []
            fingerprint = self._fingerprint(reactions)
            if fingerprint == (self.store.reaction_fingerprint(item_id) or ""):
                continue
            self.store.set_reaction_fingerprint(item_id, fingerprint)
            for reaction in reactions:
                events.append(ReactionEvent(ig_thread_id, item_id,
                                            reaction.get("emoji", ""), reaction.get("actor_id", "")))
        if present:
            for item_id in self._mirrored.get(ig_thread_id, set()) - present:
                events.append(UnsendEvent(ig_thread_id, item_id))
                self._mirrored[ig_thread_id].discard(item_id)
        return events

    async def handle_events(self, snap: ThreadSnapshot, thread_id: int) -> int:
        rows = await asyncio.to_thread(self.ig.fetch_events, snap.thread_id)
        applied = 0
        for event in self.detect_events(snap.thread_id, rows):
            if isinstance(event, ReactionEvent):
                ok = await self.inbox.apply_reaction(thread_id, event.item_id, event.emoji)
            else:
                ok = await self.inbox.mark_unsent(thread_id, event.item_id)
            applied += int(bool(ok))
        return applied

    def _sender(self, snap: ThreadSnapshot, msg: Message) -> Participant:
        if msg.is_from_me or msg.sender_id == self.me_id:
            return self.me
        return (snap.participant(msg.sender_id)
                or Participant(msg.sender_id, "unknown", "unknown"))

    async def handle_thread(self, snap: ThreadSnapshot) -> int:
        thread_id, created = await self.inbox.ensure_thread(snap)
        if created:
            await self._backfill(thread_id, snap)
        messages = await asyncio.to_thread(self.ig.fetch_messages, snap.thread_id, 25)
        forwarded = 0
        for msg in sorted(messages, key=lambda m: m.timestamp):
            if not self.should_forward(msg):
                continue
            sender = self._sender(snap, msg)
            # post_message is what advances mark_seen/set_cursor — dedupe state
            # moves only after Discord has accepted the message, so a crash
            # mid-post re-forwards rather than loses.
            await self.inbox.post_message(thread_id, msg, sender)
            self._mirrored.setdefault(snap.thread_id, set()).add(msg.item_id)
            forwarded += 1
        await self.handle_events(snap, thread_id)
        return forwarded

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.core.store import Store
from igdc.dc.markers import (
    decode_message_marker,
    decode_thread_marker,
    encode_message_marker,
    encode_thread_marker,
)

log = logging.getLogger(__name__)


class DiscordInbox:
    """Owns the Discord side of one Instagram conversation: the thread it lives
    in, the messages posted into it, and the markers that make Discord — not
    SQLite — the system of record."""

    def __init__(self, gateway: Any, store: Store) -> None:
        self.gateway = gateway
        self.store = store

    async def ensure_thread(self, snap: ThreadSnapshot) -> int:
        existing = self.store.discord_thread_for(snap.thread_id)
        if existing is not None:
            return existing
        name = snap.title[:90] or "instagram"
        footer = encode_thread_marker(snap.thread_id)
        thread_id = await self.gateway.create_thread(name, footer)
        self.store.put_mapping(snap.thread_id, thread_id)
        return thread_id

    async def post_message(self, discord_thread_id: int, msg: Message, sender: Participant) -> int:
        footer = encode_message_marker(msg.item_id, msg.timestamp)
        message_id = await self.gateway.post_webhook(
            thread_id=discord_thread_id,
            username=sender.label,
            avatar_url=sender.avatar_url,
            content=msg.text or "",
            footer=footer,
        )
        self.store.mark_seen(msg.item_id)
        self.store.put_message_ref(msg.item_id, message_id)
        self.store.set_cursor(msg.thread_id, msg.timestamp)
        return message_id

    async def rebuild_mappings(self) -> dict[str, int]:
        """Discord is the system of record. This is what makes the DB throwaway."""
        found: dict[str, int] = {}
        for thread in await self.gateway.list_threads():
            ig_id = decode_thread_marker(thread.starter_footer)
            if ig_id:
                self.store.put_mapping(ig_id, thread.id)
                found[ig_id] = thread.id
        return found

    async def recover_cursor(self, discord_thread_id: int) -> tuple[str, datetime] | None:
        return decode_message_marker(await self.gateway.newest_message_footer(discord_thread_id))

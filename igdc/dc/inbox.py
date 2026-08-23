from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from pathlib import Path

from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.core.store import Store
from igdc.dc.media import download_for_discord
from igdc.dc.markers import (
    decode_message_marker,
    decode_thread_marker,
    encode_message_marker,
    encode_thread_marker,
)

log = logging.getLogger(__name__)

BACKFILL_HEADER = "*— earlier messages —*"
BACKFILL_CHUNK_LIMIT = 1900

_ATTACHMENT_LABEL = {
    "photo": "[photo]",
    "video": "[video]",
    "voice": "[voice note]",
    "share": "[shared post]",
    "other": "[attachment]",
}


def _speaker(msg: Message, snap: ThreadSnapshot) -> str:
    if msg.is_from_me:
        return "you"
    participant = snap.participant(msg.sender_id)
    return participant.username if participant else msg.sender_id


def _body(msg: Message) -> str:
    if msg.text:
        return msg.text
    if msg.attachments:
        return " ".join(_ATTACHMENT_LABEL.get(a.kind, "[attachment]") for a in msg.attachments)
    return "[no content]"


def format_backfill(messages: list[Message], snap: ThreadSnapshot) -> list[str]:
    """Render recent history as quoted context, oldest first, split into chunks
    Discord will accept. Pure — downloads nothing, persists nothing."""
    if not messages:
        return []
    lines = [BACKFILL_HEADER]
    for msg in sorted(messages, key=lambda m: m.timestamp):
        lines.append(f"> **{_speaker(msg, snap)}:** {_body(msg)}")
    chunks: list[str] = []
    current = ""
    for line in lines:
        candidate = line if not current else f"{current}\n{line}"
        if len(candidate) > BACKFILL_CHUNK_LIMIT and current:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


class DiscordInbox:
    """Owns the Discord side of one Instagram conversation: the thread it lives
    in, the messages posted into it, and the markers that make Discord — not
    SQLite — the system of record."""

    def __init__(self, gateway: Any, store: Store, ig: Any = None,
                 media_cache_dir: Path | str = "media_cache",
                 attachment_limit_bytes: int = 8 * 1024 * 1024) -> None:
        self.gateway = gateway
        self.store = store
        self.ig = ig
        self.media_cache_dir = Path(media_cache_dir)
        self.attachment_limit_bytes = attachment_limit_bytes

    async def ensure_thread(self, snap: ThreadSnapshot) -> tuple[int, bool]:
        """Returns (discord_thread_id, created). `created` is what tells the
        router a backfill is owed — see §8."""
        existing = self.store.discord_thread_for(snap.thread_id)
        if existing is not None:
            return existing, False
        name = snap.title[:90] or "instagram"
        footer = encode_thread_marker(snap.thread_id)
        thread_id = await self.gateway.create_thread(name, footer)
        self.store.put_mapping(snap.thread_id, thread_id)
        return thread_id, True

    async def post_backfill(self, discord_thread_id: int, messages: list[Message],
                            snap: ThreadSnapshot) -> None:
        """Post history as narration from the bot, with NO `igm:` marker.

        Backfilled messages are context, not forwarded traffic: a marker here
        would let cursor recovery jump past messages that were never forwarded.
        """
        for chunk in format_backfill(messages, snap):
            await self.gateway.post_webhook(
                thread_id=discord_thread_id,
                username="igdc",
                avatar_url=None,
                content=chunk,
                footer="",
            )

    def _collect_media(self, msg: Message) -> tuple[list[Path], list[str]]:
        """Download what Discord can carry; describe what it cannot."""
        files: list[Path] = []
        fallbacks: list[str] = []
        if self.ig is None:
            for attachment in msg.attachments:
                fallbacks.append(f"[{attachment.kind}] {attachment.url or ''}".strip())
            return files, fallbacks
        for attachment in msg.attachments:
            result = download_for_discord(self.ig, attachment, self.media_cache_dir,
                                          self.attachment_limit_bytes)
            if result.path is not None:
                files.append(result.path)
            elif result.fallback_text:
                fallbacks.append(result.fallback_text)
        return files, fallbacks

    async def post_message(self, discord_thread_id: int, msg: Message, sender: Participant) -> int:
        footer = encode_message_marker(msg.item_id, msg.timestamp)
        files, fallbacks = self._collect_media(msg)
        content = "\n".join(part for part in [msg.text or "", *fallbacks] if part)
        try:
            message_id = await self.gateway.post_webhook(
                thread_id=discord_thread_id,
                username=sender.label,
                avatar_url=sender.avatar_url,
                content=content,
                footer=footer,
                files=files or None,
            )
        finally:
            # No local archive, ever. The cache is a staging area, not storage.
            for path in files:
                try:
                    Path(path).unlink(missing_ok=True)
                except OSError as exc:
                    log.warning("could not delete cached media %s: %s", path, exc)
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

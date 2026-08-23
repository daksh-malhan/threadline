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

# Instagram has item types we deliberately do not render. They must still leave
# a visible row, or the thread shows an empty message from nobody.
NOTHING_TO_SHOW = "*(unsupported message — open Instagram)*"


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
    return NOTHING_TO_SHOW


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
                 attachment_limit_bytes: int = 8 * 1024 * 1024,
                 owner_user_id: int | None = None, sidebar_limit: int = 5) -> None:
        self.gateway = gateway
        self.store = store
        self.ig = ig
        self.owner_user_id = owner_user_id
        self.sidebar_limit = sidebar_limit
        self._in_sidebar: set[int] = set()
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
        await self._join(thread_id)
        return thread_id, True

    async def _join(self, thread_id: int) -> bool:
        """Discord lists a thread in the channel sidebar only for its members,
        so the owner is added to every conversation."""
        if self.owner_user_id is None:
            return False
        try:
            await self.gateway.add_member(thread_id, self.owner_user_id)
            return True
        except Exception as exc:
            log.info("could not add owner to thread %s: %s", thread_id, exc)
            return False

    async def _set_archived(self, thread_id: int, archived: bool) -> bool:
        """Archiving is how a conversation leaves the sidebar.

        Removing the owner from the thread would do it too, but that needs the
        Manage Threads permission and Discord answers `403 Missing Access`
        without it. The bot created these threads, so it may always archive
        them — and posting into an archived thread unarchives it automatically,
        which is exactly the behaviour wanted when a conversation wakes up.
        """
        try:
            await self.gateway.set_archived(thread_id, archived)
            return True
        except Exception as exc:
            log.info("could not %s thread %s: %s",
                     "archive" if archived else "unarchive", thread_id, exc)
            return False

    async def sync_sidebar(self, ordered_thread_ids: list[int]) -> tuple[int, int]:
        """Keep the owner in only the most recently active conversations.

        Discord lists a thread in the sidebar for its members, and orders those
        by recency itself, so membership is the whole mechanism. The argument
        is newest-first. Returns (joined, left).
        """
        if self.owner_user_id is None:
            return 0, 0
        keep = list(dict.fromkeys(ordered_thread_ids))[:self.sidebar_limit]
        wanted = set(keep)
        known = set(ordered_thread_ids) | self._in_sidebar
        joined = left = 0
        for thread_id in keep:
            if thread_id in self._in_sidebar:
                continue
            await self._join(thread_id)
            await self._set_archived(thread_id, False)
            joined += 1
        for thread_id in known - wanted:
            if await self._set_archived(thread_id, True):
                left += 1
        self._in_sidebar = wanted
        return joined, left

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

    async def post_notice(self, discord_thread_id: int, text: str) -> None:
        """A line from the bridge itself, never from a person. No marker: it is
        not a mirrored message and must not move the cursor."""
        await self.gateway.post_webhook(
            thread_id=discord_thread_id, username="igdc", avatar_url=None,
            content=text, footer="")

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
        if not content and not files:
            content = _body(msg)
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

    async def _locate(self, discord_thread_id: int, item_id: str) -> int | None:
        """Cache first, then Discord. Discord is the system of record, so a
        wiped database must still be able to find the message by its marker."""
        message_id = self.store.discord_message_for(item_id)
        if message_id is not None:
            return message_id
        history = getattr(self.gateway, "history_footers", None)
        if history is None:
            return None
        for candidate_id, footer in await history(discord_thread_id):
            decoded = decode_message_marker(footer)
            if decoded and decoded[0] == item_id:
                self.store.put_message_ref(item_id, candidate_id)
                return candidate_id
        return None

    async def apply_reaction(self, discord_thread_id: int, item_id: str, emoji: str) -> bool:
        message_id = await self._locate(discord_thread_id, item_id)
        if message_id is None:
            log.info("no discord message for %s; reaction dropped", item_id)
            return False
        try:
            await self.gateway.add_reaction(discord_thread_id, message_id, emoji)
        except Exception as exc:
            # Discord refuses emoji it does not know. Say it in words instead
            # of losing the signal.
            log.info("discord rejected reaction %s (%s); posting a note", emoji, exc)
            await self.post_notice(discord_thread_id, f"*reacted {emoji}*")
        return True

    async def mark_unsent(self, discord_thread_id: int, item_id: str) -> bool:
        """Struck through, never deleted — an unsend should leave a scar, not a
        hole, or the Discord copy silently disagrees with Instagram."""
        message_id = await self._locate(discord_thread_id, item_id)
        if message_id is None:
            log.info("no discord message for %s; unsend not mirrored", item_id)
            return False
        # Read the text back from Discord rather than from any local cache —
        # the cache holds no message text by design, and Discord is the record.
        current = await self.gateway.visible_content(discord_thread_id, message_id)
        await self.gateway.edit_message(discord_thread_id, message_id,
                                        f"~~{current}~~ *(unsent)*" if current
                                        else "*(unsent)*")
        return True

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

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import Any, Iterable

import discord

from igdc.core.models import clean_share_url
from igdc.dc.inbox import NOTHING_TO_SHOW
from igdc.dc.markers import (
    decode_message_marker,
    decode_thread_marker,
    hide_marker,
    reveal_marker,
    visible_text,
)

log = logging.getLogger(__name__)

WEBHOOK_NAME = "igdc"
CONTENT_LIMIT = 2000
ARCHIVE_MINUTES = 10080  # 7 days — the longest Discord allows

# Discord allows 15 webhooks per channel. Each Instagram participant gets their
# own so that Discord's profile popout — which is keyed by the *webhook* id,
# not by the per-message username override — resolves to the right person.
# Past the cap everyone shares the fallback webhook and the popout goes back to
# being approximate; the message itself is still labelled correctly.
MAX_IDENTITY_WEBHOOKS = 12
_UNSAFE_WEBHOOK_NAME = re.compile(r"clyde|discord", re.IGNORECASE)


def _webhook_name(identity: str) -> str:
    """Discord rejects webhook names containing `clyde` or `discord`, and caps
    them at 80 characters."""
    safe = _UNSAFE_WEBHOOK_NAME.sub("*", identity.strip()) or "unknown"
    return f"{WEBHOOK_NAME}:{safe}"[:80]


def _as_files(paths: Iterable[Any] | None) -> list[discord.File]:
    """`DiscordInbox` deals in filesystem paths; discord.py wants `File`
    objects. Skipping this conversion fails the send with
    `'PosixPath' object has no attribute 'to_dict'`."""
    if not paths:
        return []
    out: list[discord.File] = []
    for item in paths:
        if isinstance(item, discord.File):
            out.append(item)
        else:
            path = Path(item)
            out.append(discord.File(path, filename=path.name))
    return out


def _chunks(content: str, reserve: int = 0) -> list[str]:
    """Split to Discord's content limit, leaving `reserve` characters free on
    the final chunk for the hidden marker that gets appended to it."""
    limit = max(1, CONTENT_LIMIT - reserve)
    if len(content) <= limit:
        return [content]
    return [content[i:i + limit] for i in range(0, len(content), limit)]


def marker_of(message: Any) -> str:
    """The marker carried by a Discord message.

    Reads the hidden zero-width payload first and falls back to an embed
    footer, because every message posted before markers moved into the content
    still carries one and Discord is the system of record for those too.
    """
    hidden = reveal_marker(getattr(message, "content", "") or "")
    if hidden:
        return hidden
    for embed in getattr(message, "embeds", None) or []:
        footer = embed.footer.text if embed.footer else None
        if footer:
            return footer
    return ""


SHARE_PREFIX = "[shared post] "


def tidy_visible(text: str) -> str:
    """Bring an older message's visible text up to the current format.

    Shares used to post as `[shared post] <url with tracking query>`; they are
    now a bare permalink with the caption on the line below.
    """
    if not text.startswith(SHARE_PREFIX):
        return text
    url, _, caption = text[len(SHARE_PREFIX):].strip().partition(" ")
    url = clean_share_url(url)
    caption = caption.strip().lstrip("—").strip()
    return f"{url}\n{caption}" if caption else url


def rewritten_content(content: str, marker: str, has_attachments: bool = False) -> str | None:
    """What this message should say now, or None if it already says it.

    Handles both halves of the migration: moving a marker out of an embed, and
    reformatting text written in an older style. Idempotent by construction —
    it compares the desired content against the current content — so the
    migration can be re-run safely and picks up later format changes too.
    """
    visible = tidy_visible(visible_text(content).strip())
    if not visible and not has_attachments:
        # Editing a message down to zero-width characters alone leaves a row
        # that reads as blank.
        visible = NOTHING_TO_SHOW
    new = visible + (hide_marker(marker) if marker else "")
    return None if new == content else new


class DiscordThreadView:
    """What `list_threads()` hands back: a thread plus the marker of its
    starter message."""

    def __init__(self, id: int, name: str, starter_footer: str) -> None:
        self.id = id
        self.name = name
        self.starter_footer = starter_footer


class DiscordGateway:
    """The thin Discord surface `DiscordInbox` talks to. Everything discord.py
    specific lives here; `DiscordInbox` never sees a discord.py object."""

    def __init__(self, client: discord.Client, inbox_channel_id: int) -> None:
        self._client = client
        self._inbox_channel_id = inbox_channel_id
        self._webhooks: dict[str, discord.Webhook] | None = None

    @property
    def _channel(self) -> discord.TextChannel:
        channel = self._client.get_channel(self._inbox_channel_id)
        if channel is None:
            raise RuntimeError(f"inbox channel {self._inbox_channel_id} not visible to the bot")
        return channel

    async def _load_webhooks(self) -> dict[str, discord.Webhook]:
        if self._webhooks is None:
            self._webhooks = {h.name: h for h in await self._channel.webhooks()
                              if h.name.startswith(WEBHOOK_NAME)}
        return self._webhooks

    async def _webhook_for(self, identity: str | None) -> discord.Webhook:
        hooks = await self._load_webhooks()
        # The bridge's own notices post as "igdc" and share the fallback
        # webhook rather than burning an identity slot on themselves.
        wanted = (_webhook_name(identity)
                  if identity and identity != WEBHOOK_NAME else WEBHOOK_NAME)
        if wanted in hooks:
            return hooks[wanted]
        if wanted != WEBHOOK_NAME and len(hooks) >= MAX_IDENTITY_WEBHOOKS:
            log.info("webhook budget spent; %s shares the shared identity", identity)
            return await self._webhook_for(None)
        try:
            hook = await self._channel.create_webhook(name=wanted)
        except discord.HTTPException as exc:
            log.warning("could not create webhook %s (%s); using the shared one", wanted, exc)
            if wanted == WEBHOOK_NAME:
                raise
            return await self._webhook_for(None)
        hooks[wanted] = hook
        return hook

    async def create_thread(self, name: str, footer: str) -> int:
        """The starter message stays in the channel and is the durable record —
        its hidden marker is what `rebuild_mappings()` reads back."""
        starter = await self._channel.send(f"**{name}**{hide_marker(footer) if footer else ''}")
        thread = await starter.create_thread(name=name, auto_archive_duration=ARCHIVE_MINUTES)
        return thread.id

    async def post_webhook(self, thread_id: int, username: str, avatar_url: str | None,
                           content: str, footer: str, files: Iterable[Any] | None = None) -> int:
        webhook = await self._webhook_for(username)
        thread = self._client.get_channel(thread_id) or discord.Object(id=thread_id)
        hidden = hide_marker(footer) if footer else ""
        parts = _chunks(content or "", reserve=len(hidden))
        message: Any = None
        for index, part in enumerate(parts):
            is_last = index == len(parts) - 1
            message = await webhook.send(
                # The marker rides on the LAST chunk so cursor recovery reads
                # the newest marker, not a mid-message one.
                content=part + hidden if is_last else part,
                username=username,
                avatar_url=avatar_url,
                thread=thread,
                files=_as_files(files) if is_last else [],
                wait=True,
            )
        return message.id

    async def migrate_markers(self, pause: float = 0.4) -> tuple[int, int]:
        """Rewrite every message still carrying its marker in an embed.

        Threads created before markers moved into the content show a grey
        `igt:`/`igm:` block under every row. Discord is the system of record,
        so the markers cannot simply be deleted — each one moves into the
        message content as zero-width characters instead, and the embed goes.

        Returns (messages rewritten, messages skipped). Safe to re-run.
        """
        channel = self._channel
        hooks = {h.id: h for h in await channel.webhooks()}
        rewritten = skipped = 0

        async def rewrite(message: Any, thread: Any, fallback_text: str | None = None) -> bool:
            marker = marker_of(message)
            new = rewritten_content(message.content, marker,
                                    has_attachments=bool(message.attachments))
            if new is None:
                return False
            if fallback_text is not None and not visible_text(message.content).strip():
                new = fallback_text + hide_marker(marker)
            try:
                if message.webhook_id:
                    hook = hooks.get(message.webhook_id)
                    if hook is None:      # a webhook that has since been deleted
                        return False
                    await hook.edit_message(message.id, content=new, embeds=[], thread=thread)
                else:
                    await message.edit(content=new, embeds=[])
            except discord.HTTPException as exc:
                log.warning("could not rewrite message %s: %s", message.id, exc)
                return False
            await asyncio.sleep(pause)     # Discord rate-limits edits per channel
            return True

        threads = list(channel.threads)
        async for thread in channel.archived_threads(limit=None):
            threads.append(thread)
        for thread in threads:
            try:
                starter = await channel.fetch_message(thread.id)
            except discord.NotFound:
                continue
            # The starter is the row shown in #instagram itself, so give it the
            # conversation name rather than a bare marker.
            if await rewrite(starter, None, fallback_text=f"**{thread.name}**"):
                rewritten += 1
            else:
                skipped += 1
            async for message in thread.history(limit=None):
                if await rewrite(message, thread):
                    rewritten += 1
                else:
                    skipped += 1
            log.info("migrated thread %s (%s)", thread.name, thread.id)
        return rewritten, skipped

    async def list_threads(self) -> list[DiscordThreadView]:
        channel = self._channel
        threads = list(channel.threads)
        async for thread in channel.archived_threads(limit=None):
            threads.append(thread)
        views: list[DiscordThreadView] = []
        for thread in threads:
            try:
                # A thread's id equals its starter message's id.
                starter = await channel.fetch_message(thread.id)
            except discord.NotFound:
                continue
            views.append(DiscordThreadView(thread.id, thread.name, marker_of(starter)))
        return views

    async def _thread(self, thread_id: int):
        thread = self._client.get_channel(thread_id)
        return thread if thread is not None else await self._client.fetch_channel(thread_id)

    async def add_member(self, thread_id: int, user_id: int) -> None:
        """Adding someone to a thread is what puts it in their sidebar.
        Harmless if they are already a member."""
        thread = await self._thread(thread_id)
        await thread.add_user(discord.Object(id=user_id))

    async def set_archived(self, thread_id: int, archived: bool) -> None:
        """Archived threads drop out of the sidebar. Allowed without Manage
        Threads because this bot created them."""
        thread = await self._thread(thread_id)
        await thread.edit(archived=archived)

    async def add_reaction(self, thread_id: int, message_id: int, emoji: str) -> None:
        thread = await self._thread(thread_id)
        message = await thread.fetch_message(message_id)
        await message.add_reaction(emoji)

    async def visible_content(self, thread_id: int, message_id: int) -> str:
        """What a human sees in that message — marker stripped."""
        thread = await self._thread(thread_id)
        message = await thread.fetch_message(message_id)
        return visible_text(message.content)

    async def edit_message(self, thread_id: int, message_id: int, content: str) -> None:
        """Edit, never delete — see `DiscordInbox.mark_unsent`.

        The hidden marker is re-attached, because an edit replaces the whole
        content and would otherwise erase the only record of which Instagram
        message this is.
        """
        thread = await self._thread(thread_id)
        message = await thread.fetch_message(message_id)
        marker = marker_of(message)
        await message.edit(content=content + (hide_marker(marker) if marker else ""))

    async def history_footers(self, thread_id: int, limit: int = 100) -> list[tuple[int, str]]:
        """(message_id, marker) for the recent window — how a wiped database
        finds a message again."""
        thread = await self._thread(thread_id)
        rows: list[tuple[int, str]] = []
        async for message in thread.history(limit=limit):
            marker = marker_of(message)
            if marker:
                rows.append((message.id, marker))
        return rows

    async def newest_message_footer(self, thread_id: int) -> str | None:
        thread = await self._thread(thread_id)
        # 20 rather than 1: ordinary chatter (bot notices) may sit on top.
        async for message in thread.history(limit=20):
            marker = marker_of(message)
            if decode_message_marker(marker):
                return marker
        return None


class DiscordMessageView:
    """Flattens a discord.py message into the shape `OutboundHandler` expects,
    so the outbound rules stay transport-agnostic and unit-testable."""

    def __init__(self, message: discord.Message) -> None:
        self._message = message
        self.content = message.content
        self.author_id = message.author.id
        self.thread_id = message.channel.id
        self.is_bot = message.author.bot
        self.webhook_id = message.webhook_id
        self.attachments = list(message.attachments)

    async def add_reaction(self, emoji: str) -> None:
        await self._message.add_reaction(emoji)

    async def reply(self, text: str) -> None:
        await self._message.reply(text)


def build_client() -> discord.Client:
    intents = discord.Intents.default()
    intents.message_content = True
    return discord.Client(intents=intents)


__all__ = ["DiscordGateway", "DiscordMessageView", "DiscordThreadView", "build_client",
           "decode_thread_marker", "marker_of"]

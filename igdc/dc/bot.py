from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Iterable

import discord

from igdc.dc.markers import decode_message_marker, decode_thread_marker

log = logging.getLogger(__name__)

WEBHOOK_NAME = "igdc"
CONTENT_LIMIT = 2000
ARCHIVE_MINUTES = 10080  # 7 days — the longest Discord allows


def _footer_embed(footer: str) -> discord.Embed | None:
    """Markers ride in an embed footer: invisible enough to read past, durable
    enough to rebuild the whole mapping from.

    Returns None for an empty footer. An embed whose only field is an empty
    footer carries nothing, and Discord rejects the whole send with
    `400 Invalid Form Body` — which is how backfill (deliberately marker-less)
    silently killed every thread's history on the first live run.
    """
    if not footer:
        return None
    embed = discord.Embed()
    embed.set_footer(text=footer)
    return embed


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


def _chunks(content: str) -> list[str]:
    if len(content) <= CONTENT_LIMIT:
        return [content]
    return [content[i:i + CONTENT_LIMIT] for i in range(0, len(content), CONTENT_LIMIT)]


class DiscordThreadView:
    """What `list_threads()` hands back: a thread plus the marker footer of its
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
        self._webhook: discord.Webhook | None = None

    @property
    def _channel(self) -> discord.TextChannel:
        channel = self._client.get_channel(self._inbox_channel_id)
        if channel is None:
            raise RuntimeError(f"inbox channel {self._inbox_channel_id} not visible to the bot")
        return channel

    async def _get_webhook(self) -> discord.Webhook:
        if self._webhook is not None:
            return self._webhook
        for hook in await self._channel.webhooks():
            if hook.name == WEBHOOK_NAME:
                self._webhook = hook
                return hook
        self._webhook = await self._channel.create_webhook(name=WEBHOOK_NAME)
        return self._webhook

    async def create_thread(self, name: str, footer: str) -> int:
        """The starter message stays in the channel and is the durable record —
        its embed footer is what `rebuild_mappings()` reads back."""
        starter = await self._channel.send(embed=_footer_embed(footer))
        thread = await starter.create_thread(name=name, auto_archive_duration=ARCHIVE_MINUTES)
        return thread.id

    async def post_webhook(self, thread_id: int, username: str, avatar_url: str | None,
                           content: str, footer: str, files: Iterable[Any] | None = None) -> int:
        webhook = await self._get_webhook()
        thread = self._client.get_channel(thread_id) or discord.Object(id=thread_id)
        parts = _chunks(content or "")
        message: Any = None
        for index, part in enumerate(parts):
            is_last = index == len(parts) - 1
            message = await webhook.send(
                content=part,
                username=username,
                avatar_url=avatar_url,
                thread=thread,
                # The marker rides on the LAST chunk so cursor recovery reads
                # the newest footer, not a mid-message one.
                embed=_footer_embed(footer) if is_last else None,  # None => no embed
                files=_as_files(files) if is_last else [],
                wait=True,
            )
        return message.id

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
            footer = starter.embeds[0].footer.text if starter.embeds else ""
            views.append(DiscordThreadView(thread.id, thread.name, footer or ""))
        return views

    async def _thread(self, thread_id: int):
        thread = self._client.get_channel(thread_id)
        return thread if thread is not None else await self._client.fetch_channel(thread_id)

    async def add_reaction(self, thread_id: int, message_id: int, emoji: str) -> None:
        thread = await self._thread(thread_id)
        message = await thread.fetch_message(message_id)
        await message.add_reaction(emoji)

    async def edit_message(self, thread_id: int, message_id: int, content: str) -> None:
        """Edit, never delete — see `DiscordInbox.mark_unsent`."""
        thread = await self._thread(thread_id)
        message = await thread.fetch_message(message_id)
        await message.edit(content=content)

    async def history_footers(self, thread_id: int, limit: int = 100) -> list[tuple[int, str]]:
        """(message_id, marker footer) for the recent window — how a wiped
        database finds a message again."""
        thread = await self._thread(thread_id)
        rows: list[tuple[int, str]] = []
        async for message in thread.history(limit=limit):
            for embed in message.embeds:
                footer = embed.footer.text if embed.footer else None
                if footer:
                    rows.append((message.id, footer))
                    break
        return rows

    async def newest_message_footer(self, thread_id: int) -> str | None:
        thread = self._client.get_channel(thread_id)
        if thread is None:
            thread = await self._client.fetch_channel(thread_id)
        # 20 rather than 1: ordinary chatter (bot notices) may sit on top.
        async for message in thread.history(limit=20):
            for embed in message.embeds:
                footer = embed.footer.text if embed.footer else None
                if decode_message_marker(footer):
                    return footer
        return None


def build_client() -> discord.Client:
    intents = discord.Intents.default()
    intents.message_content = True
    return discord.Client(intents=intents)


__all__ = ["DiscordGateway", "DiscordThreadView", "build_client", "decode_thread_marker"]

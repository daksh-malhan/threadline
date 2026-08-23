from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord
from discord import app_commands

from igdc.core.models import ThreadSnapshot
from igdc.dc.outbound import SendOutcome

log = logging.getLogger(__name__)

# Shown before anything is sent. The friction is the feature — see spec §7.
CONFIRM_TEXT = ("Cold-DMing from automation is the most ban-prone action available. "
                "Send anyway?")


async def resolve_dm_target(ig: Any, username: str) -> ThreadSnapshot:
    """Username → the Instagram thread to send into. Raises KeyError if
    Instagram does not know the name."""
    handle = username.strip().lstrip("@")
    user_id = await asyncio.to_thread(ig.user_id_from_username, handle)
    return await asyncio.to_thread(ig.thread_with_users, [user_id])


async def execute_dm(ig: Any, store: Any, router: Any, send_cap: Any,
                     username: str, text: str) -> SendOutcome:
    """Send one DM, with the daily cap checked before Instagram is touched at
    all — a refusal should cost zero API calls, not two."""
    if not send_cap.allow_new_convo():
        return SendOutcome("refused", "the new-conversation cap for the day is spent")
    try:
        snap = await resolve_dm_target(ig, username)
    except Exception as exc:
        log.info("could not resolve %s: %s", username, exc)
        return SendOutcome("refused", f"instagram does not know {username}")
    try:
        item_id = await asyncio.to_thread(ig.send_text, snap.thread_id, text)
    except Exception as exc:
        return SendOutcome("failed", str(exc))
    # Before anything else: the next poll reads this back out of Instagram.
    store.mark_outbound(item_id)
    send_cap.record_new_convo()
    send_cap.record_send()
    if router is not None:
        # Give it a Discord thread now, so the reply has somewhere to land.
        await router.inbox.ensure_thread(snap)
    return SendOutcome("sent", f"dm to @{username.lstrip('@')}")


class _ConfirmDM(discord.ui.View):
    """Only the button click sends. The slash command itself never does."""

    def __init__(self, owner_user_id: int, on_send) -> None:
        super().__init__(timeout=120)
        self._owner_user_id = owner_user_id
        self._on_send = on_send

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self._owner_user_id

    @discord.ui.button(label="Send", style=discord.ButtonStyle.danger)
    async def send(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer()
        outcome = await self._on_send()
        await interaction.edit_original_response(
            content=f"**{outcome.status}** — {outcome.detail}", view=None)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.edit_message(content="Cancelled. Nothing was sent.", view=None)
        self.stop()


def setup_dm_command(tree: app_commands.CommandTree, guild_id: int, owner_user_id: int,
                     context) -> None:
    """`context()` returns (ig, store, router, send_cap) — resolved lazily so
    the command can be registered before Instagram is up."""

    @tree.command(name="dm", description="Start an Instagram DM",
                  guild=discord.Object(id=guild_id))
    @app_commands.describe(username="Instagram handle, without the @",
                           message="What to send")
    async def dm(interaction: discord.Interaction, username: str, message: str) -> None:
        if interaction.user.id != owner_user_id:
            await interaction.response.send_message("Not for you.", ephemeral=True)
            return
        parts = context()
        if parts is None:
            await interaction.response.send_message(
                "Instagram is not connected right now.", ephemeral=True)
            return
        ig, store, router, send_cap = parts

        async def on_send() -> SendOutcome:
            return await execute_dm(ig, store, router, send_cap, username, message)

        await interaction.response.send_message(
            f"{CONFIRM_TEXT}\n\n**@{username.lstrip('@')}** — {message}",
            view=_ConfirmDM(owner_user_id, on_send), ephemeral=True)


__all__ = ["CONFIRM_TEXT", "execute_dm", "resolve_dm_target", "setup_dm_command"]

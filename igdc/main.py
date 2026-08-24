from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

import discord
from discord import app_commands

from igdc.config import Config, ConfigError, load_config
from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.core.pacing import AdaptiveSchedule, Pacer, SendCap
from igdc.core.router import Router
from igdc.core.store import Store
from igdc.dc.bot import DiscordGateway, DiscordMessageView, build_client
from igdc.dc.control import handle_control_message, setup_control_commands, setup_dm_command
from igdc.dc.inbox import DiscordInbox
from igdc.dc.outbound import OutboundHandler
from igdc.ig.challenge import ChallengeManager
from igdc.ig.client import InstagrapiClient
from igdc.ig.poller import Poller
from igdc.ig.session import SessionInvalid, SessionMissing, load_session
from igdc.logging_setup import setup_logging

log = logging.getLogger(__name__)

SELFTEST_SNAPSHOT = ThreadSnapshot(
    thread_id="selftest-thread",
    title="igdc selftest",
    is_group=False,
    participants=(Participant("999", "selftest", "Selftest Person"),),
    last_activity=datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc),
)


async def _selftest(inbox: DiscordInbox) -> None:
    """Create one thread and post one message, so §6 can be verified without
    Instagram. Uses a fixture snapshot, never live data."""
    discord_thread_id, _ = await inbox.ensure_thread(SELFTEST_SNAPSHOT)
    msg = Message(
        item_id=f"selftest-{int(datetime.now(tz=timezone.utc).timestamp())}",
        thread_id=SELFTEST_SNAPSHOT.thread_id,
        sender_id="999",
        timestamp=datetime.now(tz=timezone.utc),
        text="igdc selftest message",
    )
    await inbox.post_message(discord_thread_id, msg, SELFTEST_SNAPSHOT.participants[0])
    log.info("selftest posted into discord thread %s", discord_thread_id)


async def _seed_cursors(inbox: DiscordInbox, mappings: dict[str, int]) -> int:
    """Discord is the system of record: for any thread we have no cached cursor
    for, read it back out of the newest `igm:` marker in the Discord thread."""
    seeded = 0
    for ig_thread_id, discord_thread_id in mappings.items():
        if inbox.store.get_cursor(ig_thread_id) is not None:
            continue
        recovered = await inbox.recover_cursor(discord_thread_id)
        if recovered is None:
            continue
        item_id, timestamp = recovered
        inbox.store.mark_seen(item_id)
        inbox.store.set_cursor(ig_thread_id, timestamp)
        seeded += 1
    return seeded


def _stale_threads(store: Store, mappings: dict[str, int], older_than: float = 3600.0) -> int:
    """How many mapped threads have not been polled within the hour — i.e. how
    much backlog a restart is about to walk into."""
    now = datetime.now(tz=timezone.utc)
    stale = 0
    for ig_thread_id in mappings:
        cursor = store.get_cursor(ig_thread_id)
        if cursor is None or (now - cursor).total_seconds() > older_than:
            stale += 1
    return stale


def _build_ig(cfg: Config) -> InstagrapiClient:
    pacer = Pacer(min_gap=cfg.min_call_gap_seconds)
    return InstagrapiClient(load_session(cfg.session_path, cfg.ig_username), pacer)


async def _migrate(gateway: DiscordGateway) -> None:
    log.info("rewriting old embed markers into hidden ones — this takes a while")
    rewritten, skipped = await gateway.migrate_markers()
    log.info("migration done: %d rewritten, %d already fine or not ours",
             rewritten, skipped)


def run(cfg: Config, selftest: bool = False, poll: bool = True,
        migrate: bool = False) -> None:
    setup_logging(cfg.log_level, cfg.log_dir)
    store = Store.open(cfg.db_path)
    client = build_client()
    poller_task: asyncio.Task | None = None
    outbound: OutboundHandler | None = None
    live: tuple | None = None            # (ig, store, router, send_cap), once connected
    poller: Poller | None = None

    async def notify(text: str) -> None:
        channel = client.get_channel(cfg.control_channel_id)
        if channel is None:
            log.warning("control channel %s not visible: %s", cfg.control_channel_id, text)
            return
        await channel.send(text)

    challenge = ChallengeManager(on_notify=notify)
    tree = app_commands.CommandTree(client)
    setup_dm_command(tree, cfg.guild_id, cfg.owner_user_id, lambda: live)
    setup_control_commands(tree, cfg.guild_id, cfg.owner_user_id,
                           lambda: None if live is None else (challenge, poller, store))

    @client.event
    async def on_message(message) -> None:
        view = DiscordMessageView(message)
        if message.channel.id == cfg.control_channel_id:
            await handle_control_message(view, challenge, cfg.owner_user_id)
            return
        if outbound is None:
            return
        outcome = await outbound.handle(view)
        if outcome.status != "ignored":
            log.info("outbound %s: %s", outcome.status, outcome.detail)

    @client.event
    async def on_ready() -> None:
        nonlocal poller_task, outbound, live, poller
        log.info("connected to discord as %s", client.user)
        await tree.sync(guild=discord.Object(id=cfg.guild_id))
        gateway = DiscordGateway(client, cfg.inbox_channel_id)
        inbox = DiscordInbox(gateway=gateway, store=store,
                             media_cache_dir=cfg.media_cache_dir,
                             attachment_limit_bytes=cfg.attachment_limit_bytes,
                             owner_user_id=cfg.owner_user_id,
                             sidebar_limit=cfg.sidebar_threads)
        mappings = await inbox.rebuild_mappings()
        log.info("rebuilt %d mappings from discord", len(mappings))
        # Newest cursor first, so the sidebar is right before the first poll.
        by_recency = sorted(
            mappings.items(),
            key=lambda kv: store.get_cursor(kv[0]) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True)
        joined, left = await inbox.sync_sidebar([tid for _, tid in by_recency])
        log.info("sidebar: %d conversations shown, %d hidden", joined, left)
        seeded = await _seed_cursors(inbox, mappings)
        log.info("seeded %d cursors from discord markers", seeded)
        stale = _stale_threads(store, mappings)
        if stale:
            # Log only. #ig-control is for things a human must act on — a
            # routine restart catching up its backlog is not one of them.
            log.info("catching up %d threads idle for over an hour", stale)
        if migrate:
            await _migrate(gateway)
            await client.close()
            return
        if selftest:
            await _selftest(inbox)
            return
        if not poll or poller_task is not None:
            return
        try:
            ig = _build_ig(cfg)
        except (SessionMissing, SessionInvalid) as exc:
            # No session is a setup problem, not a runtime one. Say so loudly
            # and stay up on the Discord side rather than crash-looping.
            log.error("instagram session unusable, not polling: %s", exc)
            return
        inbox.ig = ig            # media downloads go through the paced client
        try:
            me = ig.me_participant()
        except Exception as exc:
            # A missing avatar is cosmetic; do not refuse to run over it.
            log.warning("could not read own profile (%s); falling back to a name", exc)
            me = Participant(ig.me_id, cfg.ig_username, "you")
        router = Router(store=store, inbox=inbox, ig=ig, me_id=ig.me_id,
                        backfill_messages=cfg.backfill_messages, me=me,
                        catchup_cap=cfg.catchup_cap_per_thread)
        outbound = OutboundHandler(store=store, ig=ig,
                                   send_cap=SendCap(per_hour=cfg.sends_per_hour,
                                                    new_convos_per_day=cfg.new_convos_per_day),
                                   owner_user_id=cfg.owner_user_id,
                                   cache_dir=cfg.media_cache_dir)
        live = (ig, store, router, outbound.send_cap)
        poller = Poller(
            ig=ig,
            router=router,
            schedule=AdaptiveSchedule(active=cfg.poll_active, idle=cfg.poll_idle,
                                      active_window=cfg.active_window_seconds),
            on_error=challenge.on_error,
            inbox_limit=cfg.inbox_thread_limit,
            challenge=challenge,
        )
        poller_task = asyncio.create_task(poller.run(), name="ig-poller")
        log.info("poller started")

    try:
        client.run(cfg.discord_token, log_handler=None)
    finally:
        if poller_task is not None:
            poller_task.cancel()
        store.close()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    load_dotenv()
    try:
        cfg = load_config(os.environ)
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 1
    run(cfg, selftest="--selftest" in argv, poll="--no-poll" not in argv,
        migrate="--migrate-markers" in argv)
    return 0


if __name__ == "__main__":  # uv run python -m igdc.main
    raise SystemExit(main())

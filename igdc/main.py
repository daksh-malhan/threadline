from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from igdc.config import Config, ConfigError, load_config
from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.core.store import Store
from igdc.dc.bot import DiscordGateway, build_client
from igdc.dc.inbox import DiscordInbox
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
    discord_thread_id = await inbox.ensure_thread(SELFTEST_SNAPSHOT)
    msg = Message(
        item_id=f"selftest-{int(datetime.now(tz=timezone.utc).timestamp())}",
        thread_id=SELFTEST_SNAPSHOT.thread_id,
        sender_id="999",
        timestamp=datetime.now(tz=timezone.utc),
        text="igdc selftest message",
    )
    await inbox.post_message(discord_thread_id, msg, SELFTEST_SNAPSHOT.participants[0])
    log.info("selftest posted into discord thread %s", discord_thread_id)


def run(cfg: Config, selftest: bool = False) -> None:
    setup_logging(cfg.log_level, cfg.log_dir)
    store = Store.open(cfg.db_path)
    client = build_client()

    @client.event
    async def on_ready() -> None:
        log.info("connected to discord as %s", client.user)
        gateway = DiscordGateway(client, cfg.inbox_channel_id)
        inbox = DiscordInbox(gateway=gateway, store=store)
        mappings = await inbox.rebuild_mappings()
        log.info("rebuilt %d mappings from discord", len(mappings))
        if selftest:
            await _selftest(inbox)

    try:
        client.run(cfg.discord_token, log_handler=None)
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    load_dotenv()
    try:
        cfg = load_config(os.environ)
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 1
    run(cfg, selftest="--selftest" in argv)
    return 0


if __name__ == "__main__":  # uv run python -m igdc.main
    raise SystemExit(main())

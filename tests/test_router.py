from datetime import datetime, timedelta, timezone
import pytest
from igdc.core.models import Message, Participant
from igdc.core.router import Router
from igdc.core.store import Store
from igdc.ig.fake import FakeIGClient
from tests.test_inbox import FakeGateway          # reuse the §6 fake
from igdc.dc.inbox import DiscordInbox

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

@pytest.fixture
def router(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3")
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    return Router(store=store, inbox=DiscordInbox(FakeGateway(), store), ig=ig, me_id="100")

def test_unseen_message_is_forwarded(router):
    assert router.should_forward(Message("new1", "t1", "200", TS, text="hi")) is True

def test_already_seen_message_is_not_forwarded_twice(router):
    router.store.mark_seen("m1")
    assert router.should_forward(Message("m1", "t1", "200", TS, text="hi")) is False

def test_message_we_sent_from_discord_is_not_echoed_back(router):
    router.store.mark_outbound("out1")
    assert router.should_forward(Message("out1", "t1", "100", TS, text="hi", is_from_me=True)) is False

def test_message_sent_from_the_phone_is_mirrored(router):
    msg = Message("phone1", "t1", "100", TS, text="sent from my phone", is_from_me=True)
    assert router.should_forward(msg) is True

def test_message_older_than_the_cursor_is_ignored(router):
    router.store.set_cursor("t1", TS)
    assert router.should_forward(Message("old", "t1", "200", TS - timedelta(minutes=5), text="x")) is False

@pytest.mark.asyncio
async def test_handle_thread_forwards_in_chronological_order(router):
    snap = router.ig.fetch_inbox()[1]                     # t1
    # Create the thread first so this exercises the steady-state path: a thread
    # created inside handle_thread backfills its history instead (§8).
    await router.inbox.ensure_thread(snap)
    count = await router.handle_thread(snap)
    assert count == 2
    contents = [p[2] for p in router.inbox.gateway.posted]
    assert contents == ["hey are you around", "yeah whats up"]

@pytest.mark.asyncio
async def test_handle_thread_is_idempotent_across_polls(router):
    snap = router.ig.fetch_inbox()[1]
    await router.handle_thread(snap)
    assert await router.handle_thread(snap) == 0

@pytest.mark.asyncio
async def test_your_own_messages_are_labelled_as_you_not_as_unknown(tmp_path):
    """Instagram's `thread.users` excludes the logged-in account, so a snapshot
    has no participant for your own messages. Without an explicit `me`, every
    message you sent from your phone was posted to Discord as `@unknown` with a
    default avatar — which is what made two people in a 1:1 thread look like
    strangers."""
    store = Store.open(tmp_path / "t.sqlite3")
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    me = Participant("100", "owner_handle", "you", avatar_url="https://cdn/me.jpg")
    router = Router(store=store, inbox=DiscordInbox(FakeGateway(), store), ig=ig,
                    me_id="100", me=me)
    snap = ig.fetch_inbox()[1]                       # t1, where message 2 is mine
    await router.inbox.ensure_thread(snap)
    await router.handle_thread(snap)
    usernames = [p[1] for p in router.inbox.gateway.posted]
    assert usernames[-1] == me.label
    assert "unknown" not in " ".join(usernames)

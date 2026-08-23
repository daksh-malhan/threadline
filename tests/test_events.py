import pytest
from igdc.core.store import Store
from igdc.dc.inbox import DiscordInbox
from tests.test_inbox import FakeGateway

@pytest.mark.asyncio
async def test_reaction_is_applied_to_the_mapped_discord_message(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    inbox = DiscordInbox(FakeGateway(), store)
    assert await inbox.apply_reaction(500, "m1", "❤️") is True
    assert inbox.gateway.reactions == [(500, 777, "❤️")]

@pytest.mark.asyncio
async def test_reaction_on_an_unknown_message_is_reported_not_raised(tmp_path):
    inbox = DiscordInbox(FakeGateway(), Store.open(tmp_path / "t.sqlite3"))
    assert await inbox.apply_reaction(500, "unknown", "❤️") is False

@pytest.mark.asyncio
async def test_unsend_strikes_through_instead_of_deleting(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    gateway = FakeGateway(); gateway.contents[777] = "secret plan"
    inbox = DiscordInbox(gateway, store)
    assert await inbox.mark_unsent(500, "m1") is True
    assert gateway.contents[777] == "~~secret plan~~ *(unsent)*"
    assert 777 not in gateway.deleted

@pytest.mark.asyncio
async def test_unsupported_emoji_falls_back_to_a_note(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    gateway = FakeGateway(); gateway.reject_emoji = {"🫥"}
    inbox = DiscordInbox(gateway, store)
    assert await inbox.apply_reaction(500, "m1", "🫥") is True
    assert "reacted 🫥" in gateway.posted[-1][2]


# --- §10 Step 4: turning a re-fetched window into events ---

from datetime import datetime, timezone
from igdc.core.models import ReactionEvent, UnsendEvent
from igdc.core.router import Router
from igdc.dc.inbox import DiscordInbox
from igdc.ig.fake import FakeIGClient

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

FIXTURE = {
    "me_id": "100",
    "threads": [{
        "thread_id": "t1", "title": "Sarah", "is_group": False, "last_activity": 1756000000,
        "participants": [{"ig_user_id": "100", "username": "me", "display_name": "Me", "avatar_url": None},
                         {"ig_user_id": "200", "username": "sarah_k", "display_name": "Sarah", "avatar_url": None}],
        "messages": [
            {"item_id": "m1", "sender_id": "200", "timestamp": 1755999000, "text": "hey"},
            {"item_id": "m2", "sender_id": "100", "timestamp": 1756000000, "text": "hi"}],
    }],
}


def _router(tmp_path, data):
    store = Store.open(tmp_path / "t.sqlite3")
    ig = FakeIGClient(data)
    return Router(store=store, inbox=DiscordInbox(FakeGateway(), store, ig=ig), ig=ig, me_id="100")


@pytest.mark.asyncio
async def test_a_new_reaction_becomes_one_event(tmp_path):
    # Reactions only mean something on a message we actually forwarded (m2).
    import copy
    data = copy.deepcopy(FIXTURE)
    router = _router(tmp_path, data)
    snap = router.ig.fetch_inbox()[0]
    await router.handle_thread(snap)
    data["threads"][0]["messages"][1]["reactions"] = [{"emoji": "❤️", "actor_id": "200"}]
    events = router.detect_events(snap.thread_id, router.ig.fetch_events(snap.thread_id))
    assert events == [ReactionEvent("t1", "m2", "❤️", "200")]


@pytest.mark.asyncio
async def test_the_same_reaction_is_not_re_emitted_on_the_next_poll(tmp_path):
    import copy
    data = copy.deepcopy(FIXTURE)
    data["threads"][0]["messages"][1]["reactions"] = [{"emoji": "❤️", "actor_id": "200"}]
    router = _router(tmp_path, data)
    snap = router.ig.fetch_inbox()[0]
    await router.handle_thread(snap)
    assert router.detect_events(snap.thread_id, router.ig.fetch_events(snap.thread_id)) == []


@pytest.mark.asyncio
async def test_a_message_that_disappears_from_the_window_is_an_unsend(tmp_path):
    # m2 is the forwarded message; m1 was backfilled as context (§8).
    import copy
    data = copy.deepcopy(FIXTURE)
    router = _router(tmp_path, data)
    snap = router.ig.fetch_inbox()[0]
    await router.handle_thread(snap)
    data["threads"][0]["messages"] = [m for m in data["threads"][0]["messages"] if m["item_id"] != "m2"]
    events = router.detect_events(snap.thread_id, router.ig.fetch_events(snap.thread_id))
    assert events == [UnsendEvent("t1", "m2")]


@pytest.mark.asyncio
async def test_events_are_applied_to_discord(tmp_path):
    import copy
    data = copy.deepcopy(FIXTURE)
    router = _router(tmp_path, data)
    snap = router.ig.fetch_inbox()[0]
    await router.handle_thread(snap)
    data["threads"][0]["messages"][1]["reactions"] = [{"emoji": "❤️", "actor_id": "200"}]
    await router.handle_thread(snap)
    thread_id = router.store.discord_thread_for("t1")
    message_id = router.store.discord_message_for("m2")
    assert router.inbox.gateway.reactions == [(thread_id, message_id, "❤️")]

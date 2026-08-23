from datetime import datetime, timezone
from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.dc.inbox import format_backfill

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)
SNAP = ThreadSnapshot("t1", "Sarah", False,
    (Participant("100", "me", "Me"), Participant("200", "sarah_k", "Sarah Kaur")), TS)

def test_backfill_is_quoted_with_speaker_labels():
    msgs = [Message("m1", "t1", "200", TS, text="hey"),
            Message("m2", "t1", "100", TS, text="hi", is_from_me=True)]
    body = "\n".join(format_backfill(msgs, SNAP))
    assert "> **sarah_k:** hey" in body
    assert "> **you:** hi" in body

def test_backfill_marks_attachments_without_downloading_them():
    from igdc.core.models import Attachment
    msgs = [Message("m1", "t1", "200", TS, text=None,
                    attachments=(Attachment("photo", "https://cdn/x.jpg", "x.jpg"),))]
    assert "[photo]" in "\n".join(format_backfill(msgs, SNAP))

def test_backfill_splits_into_chunks_under_the_discord_limit():
    msgs = [Message(f"m{i}", "t1", "200", TS, text="x" * 300) for i in range(25)]
    chunks = format_backfill(msgs, SNAP)
    assert len(chunks) > 1
    assert all(len(c) <= 1900 for c in chunks)

def test_empty_history_produces_no_chunks():
    assert format_backfill([], SNAP) == []


# --- §8: the router's new-thread path ---

import pytest
from igdc.core.router import Router
from igdc.core.store import Store
from igdc.dc.inbox import DiscordInbox
from igdc.ig.fake import FakeIGClient
from tests.test_inbox import FakeGateway


@pytest.fixture
def router(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3")
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    return Router(store=store, inbox=DiscordInbox(FakeGateway(), store), ig=ig, me_id="100")


@pytest.mark.asyncio
async def test_new_thread_opens_with_history_then_the_live_message_once(router):
    snap = router.ig.fetch_inbox()[1]                     # t1: m1 then m2
    forwarded = await router.handle_thread(snap)
    posted = router.inbox.gateway.posted
    assert "> **sarah_k:** hey are you around" in posted[0][2]
    assert posted[0][1] == "igdc"                          # narration, not a person
    assert posted[0][3] == ""                              # no igm: marker on backfill
    assert forwarded == 1
    assert posted[-1][2] == "yeah whats up"
    assert "igm:m2@" in posted[-1][3]


@pytest.mark.asyncio
async def test_backfilled_history_is_never_reforwarded(router):
    snap = router.ig.fetch_inbox()[1]
    await router.handle_thread(snap)
    assert await router.handle_thread(snap) == 0

import pytest
from igdc.core.store import Store
from igdc.dc.outbound import OutboundHandler
from igdc.ig.fake import FakeIGClient
from igdc.core.pacing import SendCap

class Msg:
    def __init__(self, content="hi", author_id=42, thread_id=500, is_bot=False, webhook_id=None):
        self.content, self.author_id, self.thread_id = content, author_id, thread_id
        self.is_bot, self.webhook_id, self.attachments = is_bot, webhook_id, []
        self.reactions = []
        self.replies = []
    async def add_reaction(self, emoji): self.reactions.append(emoji)
    async def reply(self, text): self.replies.append(text)

@pytest.fixture
def handler(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_mapping("t1", 500)
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    return OutboundHandler(store=store, ig=ig, send_cap=SendCap(), owner_user_id=42)

@pytest.mark.asyncio
async def test_owner_message_in_a_mapped_thread_is_sent(handler):
    msg = Msg("on my way")
    assert (await handler.handle(msg)).status == "sent"
    assert handler.ig.sent == [("t1", "on my way")]
    assert msg.reactions == ["✅"]

@pytest.mark.asyncio
async def test_messages_from_anyone_else_are_ignored(handler):
    assert (await handler.handle(Msg(author_id=999))).status == "ignored"
    assert handler.ig.sent == []

@pytest.mark.asyncio
async def test_bot_and_webhook_messages_are_ignored_to_prevent_a_loop(handler):
    assert (await handler.handle(Msg(is_bot=True))).status == "ignored"
    assert (await handler.handle(Msg(webhook_id=123))).status == "ignored"
    assert handler.ig.sent == []

@pytest.mark.asyncio
async def test_messages_in_unmapped_channels_are_ignored(handler):
    assert (await handler.handle(Msg(thread_id=999))).status == "ignored"

@pytest.mark.asyncio
async def test_sent_message_is_marked_outbound_so_the_poller_does_not_echo_it(handler):
    await handler.handle(Msg("hello"))
    sent_id = handler.ig.fetch_messages("t1")[-1].item_id
    assert handler.store.is_outbound(sent_id) is True

@pytest.mark.asyncio
async def test_send_cap_refuses_loudly_rather_than_dropping(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_mapping("t1", 500)
    h = OutboundHandler(store=store, ig=FakeIGClient.from_file("tests/fixtures/inbox.json"),
                        send_cap=SendCap(per_hour=0), owner_user_id=42)
    outcome = await h.handle(Msg("hi"))
    assert outcome.status == "refused" and "cap" in outcome.detail.lower()

@pytest.mark.asyncio
async def test_failure_marks_the_message_and_reports_why(handler, monkeypatch):
    def boom(*a, **k): raise RuntimeError("instagram said no")
    monkeypatch.setattr(handler.ig, "send_text", boom)
    msg = Msg("hi")
    outcome = await handler.handle(msg)
    assert outcome.status == "failed" and "instagram said no" in outcome.detail
    assert msg.reactions == ["❌"]

import pytest
from igdc.core.pacing import SendCap
from igdc.core.store import Store
from igdc.dc.control import execute_dm
from igdc.ig.fake import FakeIGClient

@pytest.fixture
def ig(): return FakeIGClient.from_file("tests/fixtures/inbox.json")

@pytest.mark.asyncio
async def test_dm_to_a_known_user_sends(tmp_path, ig):
    outcome = await execute_dm(ig, Store.open(tmp_path / "t.sqlite3"), None,
                               SendCap(new_convos_per_day=3), "sarah_k", "hey")
    assert outcome.status == "sent"
    assert ig.sent[-1][1] == "hey"

@pytest.mark.asyncio
async def test_unknown_username_is_refused_clearly(tmp_path, ig):
    outcome = await execute_dm(ig, Store.open(tmp_path / "t.sqlite3"), None,
                               SendCap(), "does_not_exist", "hey")
    assert outcome.status == "refused" and "does_not_exist" in outcome.detail

@pytest.mark.asyncio
async def test_daily_new_conversation_cap_is_enforced(tmp_path, ig):
    cap = SendCap(new_convos_per_day=1)
    store = Store.open(tmp_path / "t.sqlite3")
    await execute_dm(ig, store, None, cap, "sarah_k", "one")
    outcome = await execute_dm(ig, store, None, cap, "raj", "two")
    assert outcome.status == "refused" and "day" in outcome.detail.lower()

@pytest.mark.asyncio
async def test_new_conversation_id_is_marked_outbound(tmp_path, ig):
    store = Store.open(tmp_path / "t.sqlite3")
    await execute_dm(ig, store, None, SendCap(), "sarah_k", "hey")
    assert store.is_outbound(ig.fetch_messages("t1")[-1].item_id) is True


class Ctrl:
    def __init__(self, content, author_id=42, is_bot=False):
        self.content, self.author_id, self.is_bot = content, author_id, is_bot
        self.reactions = []
    async def add_reaction(self, emoji): self.reactions.append(emoji)


@pytest.mark.asyncio
async def test_a_bare_six_digit_message_from_the_owner_is_a_challenge_code():
    from igdc.dc.control import handle_control_message
    from igdc.ig.challenge import ChallengeManager
    mgr = ChallengeManager()
    mgr.resolver = lambda code: code == "123456"
    from igdc.ig.client import IGChallenge
    await mgr.on_error(IGChallenge("code required"))
    msg = Ctrl("123456")
    assert await handle_control_message(msg, mgr, owner_user_id=42) is True
    assert msg.reactions == ["✅"]


@pytest.mark.asyncio
async def test_ordinary_chatter_in_the_control_channel_is_left_alone():
    from igdc.dc.control import handle_control_message
    from igdc.ig.challenge import ChallengeManager
    mgr = ChallengeManager()
    assert await handle_control_message(Ctrl("how is it going"), mgr, 42) is False
    assert await handle_control_message(Ctrl("123456", author_id=7), mgr, 42) is False


def test_status_reads_at_a_glance():
    from igdc.dc.control import format_status
    from igdc.ig.challenge import BridgeState

    class P:
        last_tick_at, ticks, errors, next_delay = None, 3, 1, 11.4

    text = format_status(BridgeState.RUNNING, P(), mappings=10)
    assert "running" in text and "10" in text and "~11s" in text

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

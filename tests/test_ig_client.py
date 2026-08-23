import json
from pathlib import Path
import pytest
from igdc.ig.fake import FakeIGClient

FIXTURE = Path(__file__).parent / "fixtures" / "inbox.json"

@pytest.fixture
def ig():
    return FakeIGClient.from_file(FIXTURE)

def test_fetch_inbox_returns_normalized_snapshots_newest_first(ig):
    threads = ig.fetch_inbox()
    assert [t.thread_id for t in threads] == ["t2", "t1"]
    assert threads[0].is_group is True
    assert threads[1].participant("200").username == "sarah_k"

def test_timestamps_are_timezone_aware_utc(ig):
    msg = ig.fetch_messages("t1")[0]
    assert msg.timestamp.tzinfo is not None
    assert msg.timestamp.utcoffset().total_seconds() == 0

def test_fetch_messages_is_chronological_and_flags_own_messages(ig):
    msgs = ig.fetch_messages("t1")
    assert [m.item_id for m in msgs] == ["m1", "m2"]
    assert msgs[0].is_from_me is False
    assert msgs[1].is_from_me is True

def test_send_text_appends_and_returns_a_new_item_id(ig):
    item_id = ig.send_text("t1", "on my way")
    assert item_id
    assert ig.fetch_messages("t1")[-1].text == "on my way"
    assert ig.fetch_messages("t1")[-1].is_from_me is True

def test_sent_calls_are_recorded_for_assertions(ig):
    ig.send_text("t1", "hello")
    assert ig.sent == [("t1", "hello")]

from igdc.ig.client import IGClient

def test_fake_satisfies_the_protocol():
    assert isinstance(FakeIGClient({"me_id": "1", "threads": []}), IGClient)

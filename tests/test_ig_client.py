import json
from pathlib import Path
import pytest
from igdc.ig.fake import FakeIGClient
from igdc.ig.client import InstagrapiClient
from igdc.core.pacing import Pacer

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


def test_no_public_method_re_enters_the_single_flight_lock():
    """`_call` holds a plain `threading.Lock`. Any method that reads another
    paced property from inside its own `_call` lambda deadlocks the worker
    thread against itself — which is exactly how `me_participant` hung the
    bridge on boot. A re-entrant acquire raises here instead of blocking, so
    the regression fails the suite rather than freezing it."""
    class NonReentrantLock:
        def __init__(self): self.held = False
        def __enter__(self):
            if self.held:
                raise AssertionError("single-flight lock acquired re-entrantly")
            self.held = True
        def __exit__(self, *exc): self.held = False

    class Stub:
        user_id = "100"
        def user_info(self, pk):
            return type("U", (), {"pk": pk, "username": "owner_handle",
                                  "full_name": "Owner Name", "profile_pic_url": "https://cdn/me"})()

    client = InstagrapiClient(Stub(), Pacer(min_gap=0.0, sleep=lambda s: None))
    client._lock = NonReentrantLock()
    assert client.me_participant().username == "owner_handle"

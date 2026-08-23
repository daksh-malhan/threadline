from datetime import datetime, timezone

import pytest

from igdc.core.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "t.sqlite3")
    yield s
    s.close()


def test_mapping_roundtrips_both_directions(store):
    store.put_mapping("ig1", 555)
    assert store.discord_thread_for("ig1") == 555
    assert store.ig_thread_for(555) == "ig1"
    assert store.all_mappings() == {"ig1": 555}


def test_mapping_is_idempotent(store):
    store.put_mapping("ig1", 555)
    store.put_mapping("ig1", 555)
    assert store.all_mappings() == {"ig1": 555}


def test_cursor_roundtrips_as_utc(store):
    ts = datetime(2026, 8, 23, 9, 30, tzinfo=timezone.utc)
    store.set_cursor("ig1", ts)
    assert store.get_cursor("ig1") == ts


def test_cursor_is_none_before_first_set(store):
    assert store.get_cursor("unknown") is None


def test_seen_ids_dedupe(store):
    assert store.has_seen("m1") is False
    store.mark_seen("m1")
    assert store.has_seen("m1") is True


def test_seen_set_is_bounded(store):
    for i in range(store.SEEN_LIMIT + 50):
        store.mark_seen(f"m{i}")
    assert store.has_seen("m0") is False  # oldest evicted
    assert store.has_seen(f"m{store.SEEN_LIMIT + 49}") is True


def test_outbound_ids_are_tracked_separately_from_seen(store):
    store.mark_outbound("o1")
    assert store.is_outbound("o1") is True
    assert store.is_outbound("m1") is False


def test_message_ref_maps_item_id_to_discord_message(store):
    store.put_message_ref("m1", 777)
    assert store.discord_message_for("m1") == 777
    assert store.discord_message_for("nope") is None


def test_store_survives_reopen(tmp_path):
    path = tmp_path / "t.sqlite3"
    s1 = Store.open(path)
    s1.put_mapping("ig1", 555)
    s1.close()
    s2 = Store.open(path)
    assert s2.discord_thread_for("ig1") == 555
    s2.close()

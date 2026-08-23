from datetime import datetime, timezone

from igdc.dc.markers import (
    decode_message_marker,
    decode_thread_marker,
    encode_message_marker,
    encode_thread_marker,
)

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)


def test_thread_marker_roundtrips():
    assert decode_thread_marker(encode_thread_marker("340282366841710")) == "340282366841710"


def test_thread_marker_survives_surrounding_text():
    footer = f"instagram · {encode_thread_marker('999')}"
    assert decode_thread_marker(footer) == "999"


def test_message_marker_roundtrips_id_and_timestamp():
    item_id, ts = decode_message_marker(encode_message_marker("abc123", TS))
    assert item_id == "abc123"
    assert ts == TS


def test_decoders_return_none_on_unmarked_text():
    assert decode_thread_marker("just a footer") is None
    assert decode_message_marker("just a footer") is None

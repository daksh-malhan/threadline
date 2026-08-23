from datetime import datetime, timezone

from igdc.dc.markers import (
    ZERO_WIDTH_ALPHABET,
    hide_marker,
    reveal_marker,
    visible_text,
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


def test_hidden_marker_is_invisible_but_recoverable():
    """The marker has to survive a Discord round-trip while adding nothing a
    human can see — that is the whole point of moving it out of an embed."""
    hidden = hide_marker(encode_message_marker("abc123", TS))
    assert hidden.strip() != ""
    assert all(ch in ZERO_WIDTH_ALPHABET for ch in hidden)
    assert reveal_marker("hello" + hidden) == encode_message_marker("abc123", TS)


def test_reveal_returns_none_when_there_is_nothing_hidden():
    assert reveal_marker("just a normal message") is None
    assert reveal_marker("") is None


def test_visible_text_strips_the_hidden_payload():
    content = "on my way" + hide_marker(encode_thread_marker("t1"))
    assert visible_text(content) == "on my way"


def test_hidden_marker_survives_unicode_and_emoji_neighbours():
    marker = encode_message_marker("11122233344455566677788899900011", TS)
    content = "holy degen lfmao 😭😭 🫧" + hide_marker(marker)
    assert reveal_marker(content) == marker
    assert visible_text(content) == "holy degen lfmao 😭😭 🫧"

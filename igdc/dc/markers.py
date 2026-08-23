from __future__ import annotations

import re
from datetime import datetime, timezone

THREAD_RE = re.compile(r"igt:(\S+)")
MESSAGE_RE = re.compile(r"igm:(\S+?)@(\d+)")


def encode_thread_marker(ig_thread_id: str) -> str:
    return f"igt:{ig_thread_id}"


def decode_thread_marker(text: str | None) -> str | None:
    if not text:
        return None
    match = THREAD_RE.search(text)
    return match.group(1) if match else None


def encode_message_marker(item_id: str, timestamp: datetime) -> str:
    return f"igm:{item_id}@{int(timestamp.timestamp())}"


def decode_message_marker(text: str | None) -> tuple[str, datetime] | None:
    if not text:
        return None
    match = MESSAGE_RE.search(text)
    if not match:
        return None
    return match.group(1), datetime.fromtimestamp(int(match.group(2)), tz=timezone.utc)


# --- hidden markers ---------------------------------------------------------
#
# Markers used to ride in an embed footer, which meant every forwarded message
# carried a grey embed block showing `igm:111222...@1787462085`. That is noise
# in a channel a human actually reads.
#
# They cannot simply be dropped: Discord is the system of record, and cursor
# recovery, reaction targeting and unsend targeting all find a message by its
# marker. Discord's `suppress_embeds` flag is not an option either — it strips
# the embed from the API payload as well as the client, so the marker would be
# gone for good.
#
# So the marker moves into the message content, encoded as zero-width
# characters: invisible to the reader, byte-exact over a Discord round-trip.

_DIGITS = "​‌⁠﻿"   # ZWSP, ZWNJ, WORD JOINER, ZWNBSP = base-4
_FENCE = "‍"                       # ZWJ delimits the payload on both sides
ZERO_WIDTH_ALPHABET = frozenset(_DIGITS + _FENCE)

_HIDDEN_RE = re.compile(f"{_FENCE}([{_DIGITS}]*){_FENCE}")


def hide_marker(marker: str) -> str:
    """Encode a marker as base-4 zero-width characters, fenced at both ends.

    Fenced rather than terminated so the payload can be located and stripped
    from anywhere in the content, and so an empty message never begins with a
    lone U+FEFF that a BOM-stripping client might eat.
    """
    out = [_FENCE]
    for byte in marker.encode("utf-8"):
        out += [_DIGITS[(byte >> shift) & 0b11] for shift in (6, 4, 2, 0)]
    out.append(_FENCE)
    return "".join(out)


def reveal_marker(content: str | None) -> str | None:
    """The inverse of `hide_marker`. Returns None when nothing is hidden."""
    if not content:
        return None
    match = _HIDDEN_RE.search(content)
    if not match or not match.group(1):
        return None
    digits = match.group(1)
    if len(digits) % 4:
        return None
    values = bytes(
        sum(_DIGITS.index(digits[i + n]) << shift for n, shift in enumerate((6, 4, 2, 0)))
        for i in range(0, len(digits), 4)
    )
    try:
        return values.decode("utf-8")
    except UnicodeDecodeError:
        return None


def visible_text(content: str | None) -> str:
    """Content with the hidden marker removed — what a human actually sees."""
    return _HIDDEN_RE.sub("", content or "")

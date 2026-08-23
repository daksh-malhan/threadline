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

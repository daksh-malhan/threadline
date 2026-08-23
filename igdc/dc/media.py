from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from igdc.core.models import Attachment

log = logging.getLogger(__name__)

EXPIRY_NOTE = "(Instagram's link will expire in a few hours)"

_VOICE_SUFFIX = ".m4a"


@dataclass(frozen=True)
class MediaResult:
    """Exactly one of these is set: a file to upload, or text to post instead."""
    path: Path | None
    fallback_text: str | None


def _cached_name(attachment: Attachment) -> str:
    name = Path(attachment.filename or "media").name
    if attachment.kind == "voice" and not name.endswith(_VOICE_SUFFIX):
        name = f"{Path(name).stem}{_VOICE_SUFFIX}"
    return name


def download_for_discord(ig: Any, attachment: Attachment, cache_dir: Path,
                         limit_bytes: int) -> MediaResult:
    """Fetch one attachment into the temp cache, or explain why we didn't.

    Shared posts are linked, never downloaded — they are somebody else's post,
    and Discord unfurls the link anyway.
    """
    if attachment.kind == "share":
        caption = f" — {attachment.caption}" if attachment.caption else ""
        return MediaResult(None, f"[shared post] {attachment.url}{caption}")
    if not attachment.url:
        return MediaResult(None, f"[{attachment.kind}] (no downloadable link)")

    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / _cached_name(attachment)
    try:
        path = Path(ig.download(attachment.url, dest))
    except Exception as exc:
        log.warning("media download failed for %s: %s", attachment.url, exc)
        return MediaResult(None, f"[{attachment.kind}] {attachment.url} {EXPIRY_NOTE}")

    if path.stat().st_size > limit_bytes:
        path.unlink(missing_ok=True)
        return MediaResult(None, f"[{attachment.kind}] too large for Discord — "
                                 f"{attachment.url} {EXPIRY_NOTE}")
    return MediaResult(path, None)

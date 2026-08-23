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
        # Just the link. Discord unfurls it, and a label in front of a bare url
        # is noise — the preview already says what it is.
        caption = f"\n{attachment.caption}" if attachment.caption else ""
        return MediaResult(None, f"{attachment.url}{caption}")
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


# --- outbound ---------------------------------------------------------------

PHOTO_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})
VIDEO_SUFFIXES = frozenset({".mp4", ".mov"})


def outbound_kind(filename: str) -> str | None:
    """`photo`, `video`, or None for anything Instagram will not take as a DM
    attachment. Refusing by name is deliberate: it happens before the download
    and before the send, so an unsupported file costs no Instagram call."""
    suffix = Path(filename).suffix.lower()
    if suffix in PHOTO_SUFFIXES:
        return "photo"
    if suffix in VIDEO_SUFFIXES:
        return "video"
    return None


async def fetch_discord_attachment(attachment: Any, cache_dir: Path | str) -> Path:
    """Stage a Discord attachment on disk so instagrapi can upload it. The
    caller owns deletion — see `OutboundHandler._send_media`."""
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / Path(attachment.filename).name
    await attachment.save(dest)
    return dest

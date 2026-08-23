from __future__ import annotations
import asyncio, logging, threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol, runtime_checkable

from igdc.core.models import Attachment, AttachmentKind, Message, Participant, ThreadSnapshot
from igdc.core.pacing import Pacer

log = logging.getLogger(__name__)


class IGError(Exception):
    """Anything Instagram refused that is not a challenge or a rate limit."""


class IGChallenge(IGError):
    """Instagram wants a human: checkpoint, challenge, or login_required."""


class IGRateLimited(IGError):
    """Instagram asked us to slow down. Back off; never retry immediately."""


def _translate(exc: Exception) -> IGError:
    """Map instagrapi exceptions by *name*, not by import path — instagrapi
    moves its exception module around between releases and §14 keys off these
    three types."""
    name = type(exc).__name__
    text = f"{name} {exc}"
    if "Challenge" in name or "LoginRequired" in name or "login_required" in text:
        return IGChallenge(text)
    if ("PleaseWait" in name or "RateLimit" in name or "Throttled" in name
            or "feedback_required" in text or "429" in text):
        return IGRateLimited(text)
    return IGError(text)


@runtime_checkable
class IGClient(Protocol):
    """The only Instagram surface the rest of the project may talk to.
    Instagram's own data shapes stop here."""

    def fetch_inbox(self, limit: int = 20) -> list[ThreadSnapshot]: ...
    def fetch_messages(self, thread_id: str, limit: int = 25) -> list[Message]: ...
    def fetch_events(self, thread_id: str, limit: int = 25) -> list[dict]: ...
    def send_text(self, thread_id: str, text: str) -> str: ...            # returns item_id
    def send_photo(self, thread_id: str, path: Path) -> str: ...
    def send_video(self, thread_id: str, path: Path) -> str: ...
    def user_id_from_username(self, username: str) -> str: ...
    def me_participant(self) -> Participant: ...
    def thread_with_users(self, user_ids: list[str]) -> ThreadSnapshot: ...
    def download(self, url: str, dest: Path) -> Path: ...
    @property
    def me_id(self) -> str: ...


def _utc(value: Any) -> datetime:
    """instagrapi hands back naive datetimes or epochs depending on the field."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    epoch = float(value)
    if epoch > 1e12:  # microseconds
        epoch /= 1e6
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


def _str(value: Any) -> str:
    return "" if value is None else str(value)


def _participant(user: Any) -> Participant:
    username = _str(getattr(user, "username", ""))
    return Participant(
        ig_user_id=_str(getattr(user, "pk", "")),
        username=username,
        display_name=_str(getattr(user, "full_name", "")) or username,
        avatar_url=_str(getattr(user, "profile_pic_url", "")) or None,
    )


# Instagram renamed shared posts to `xma_*` some time after this project was
# designed. Both spellings are live in a real inbox, so both are recognised.
_SHARE_TYPES = frozenset({
    "media_share", "clip", "story_share", "reel_share",
    "xma_media_share", "xma_clip", "xma_story_share", "xma_reel_share",
    "xma_profile", "xma_link",
})

# What each share is, for the cases where Instagram sends no link to follow.
_XMA_LABEL = {
    "xma_clip": "shared a reel", "xma_reel_share": "shared a reel",
    "xma_media_share": "shared a post", "xma_story_share": "shared a story",
    "xma_profile": "shared a profile", "xma_link": "shared a link",
    "media_share": "shared a post", "clip": "shared a reel",
    "story_share": "shared a story", "reel_share": "shared a reel",
    "raven_media": "disappearing photo or video",
}

# Instagram's own bookkeeping — "liked a message", "you called". There is
# nothing to show, so these are dropped rather than mirrored as empty rows.
SKIPPED_ITEM_TYPES = frozenset({"action_log"})


def _kind(item: Any) -> AttachmentKind:
    item_type = _str(getattr(item, "item_type", ""))
    if item_type == "media":
        media = getattr(item, "media", None)
        return "video" if getattr(media, "media_type", 1) == 2 else "photo"
    if item_type == "raven_media":
        # A disappearing photo or video. Reading it from the CDN is an ordinary
        # GET — it never sends a seen receipt.
        media = _dig(getattr(item, "visual_media", None), "media")
        return "video" if _dig(media, "media_type") == 2 else "photo"
    if item_type == "voice_media":
        return "voice"
    if item_type == "animated_media":
        return "video"
    if item_type in _SHARE_TYPES:
        return "share"
    return "other"


def _dig(obj: Any, *keys: str) -> Any:
    """Walk nested dicts or objects. instagrapi models some payloads as plain
    dicts and others as pydantic objects, sometimes for the same field."""
    for key in keys:
        if obj is None:
            return None
        obj = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)
    return obj


def _clean_share_url(url: str) -> str:
    """Strip Instagram's tracking query string off a permalink.

    A shared reel arrives as `.../reel/EXAMPLE3reel/?id=...&is_sponsored=false
    &is_ineligible_for_clips_chaining=false`, which is most of the visible line
    in Discord. Only instagram.com links are touched — a CDN url needs its
    query string to fetch at all.
    """
    if "instagram.com/" not in url or "cdninstagram" in url:
        return url
    return url.split("?", 1)[0]


def _first(seq: Any) -> Any:
    if isinstance(seq, (list, tuple)) and seq:
        return seq[0]
    return None


def _raw_xma_entry(item: Any) -> dict | None:
    """`raw_xma` is keyed by item type and holds a single entry, e.g.
    `{"xma_clip": [{...}]}`. Some shares put everything here and leave
    `xma_share` empty."""
    raw = getattr(item, "raw_xma", None)
    if not isinstance(raw, dict):
        return None
    for value in raw.values():
        entry = _first(value)
        if isinstance(entry, dict):
            return entry
    return None


# What to say for item types that carry no text and no media of their own.
_EVENT_TEXT = {
    "video_call_event": "*(video call)*",
    "xma_reel_mention": "*(mentioned you in a reel)*",
    "action_log": "",
}


def _describe(item: Any) -> str:
    """Words for a message with nothing to render.

    Instagram adds item types without warning, so the fallback names the type:
    an unhandled one shows up as a diagnosable gap rather than an anonymous
    'unsupported message'.
    """
    item_type = _str(getattr(item, "item_type", "")) or "unknown"
    if item_type in _EVENT_TEXT:
        return _EVENT_TEXT[item_type]
    entry = _raw_xma_entry(item)
    if entry is not None:
        said = (_str(entry.get("caption_body_text")) or _str(entry.get("title_text"))
                or _str(entry.get("header_title_text")))
        if said:
            return f"*{said}*"
    if item_type in _XMA_LABEL:
        return f"*({_XMA_LABEL[item_type]} — open Instagram)*"
    placeholder = getattr(item, "placeholder", None)
    if placeholder is not None:
        title = _str(_dig(placeholder, "title")) or "unavailable"
        message = _str(_dig(placeholder, "message"))
        return f"*{title}{' — ' + message if message else ''}*"
    return f"*(unsupported: {item_type} — open Instagram)*"


def _attachments(item: Any) -> tuple[Attachment, ...]:
    kind = _kind(item)
    item_id = _str(getattr(item, "id", "media"))

    share = getattr(item, "xma_share", None)
    if kind == "share" and share is not None:
        # `video_url` is the permalink, not a media file — shares are linked,
        # never downloaded, and Discord unfurls them into a preview anyway.
        url = _str(_dig(share, "video_url")) or _str(_dig(share, "preview_url"))
        if url:
            return (Attachment(kind="share", url=_clean_share_url(url),
                               filename=f"{item_id}.jpg",
                               caption=_str(_dig(share, "title")) or None),)

    if kind == "share":
        # `xma_share` is sometimes empty and everything lives in `raw_xma`.
        entry = _raw_xma_entry(item)
        url = _str((entry or {}).get("target_url"))
        if url:
            caption = _str((entry or {}).get("title_text")) or None
            return (Attachment(kind="share", url=_clean_share_url(url),
                               filename=f"{item_id}.jpg", caption=caption),)

    if kind == "voice":
        # instagrapi hangs the voice payload off `media`, not `voice_media`,
        # and exposes it as `audio_url`.
        media = getattr(item, "media", None) or getattr(item, "voice_media", None)
        url = _str(getattr(media, "audio_url", "")) or _str(_dig(media, "audio", "audio_src"))
        if not url:
            return ()
        return (Attachment(kind="voice", url=url, filename=f"{item_id}.m4a"),)

    visual = getattr(item, "visual_media", None)
    if visual is not None:
        media = _dig(visual, "media")
        url = _str(_dig(_first(_dig(media, "video_versions")), "url")) if kind == "video" else ""
        url = url or _str(_dig(_first(_dig(media, "image_versions2", "candidates")), "url"))
        if not url:
            return ()
        suffix = ".mp4" if kind == "video" else ".jpg"
        return (Attachment(kind=kind, url=url, filename=f"{item_id}{suffix}"),)

    animated = getattr(item, "animated_media", None)
    if animated is not None:
        images = _dig(animated, "images") or {}
        frame = (images.get("fixed_height") if isinstance(images, dict) else None) \
            or (next(iter(images.values()), None) if isinstance(images, dict) else None)
        url = _str(_dig(frame, "mp4")) or _str(_dig(frame, "url"))
        if not url:
            return ()
        return (Attachment(kind="video", url=url, filename=f"{item_id}.mp4"),)

    if kind == "other" and not getattr(item, "media", None):
        return ()
    media = getattr(item, "media", None) or getattr(item, "voice_media", None) or getattr(item, "clip", None)
    url = getattr(media, "video_url", None) or getattr(media, "thumbnail_url", None) or getattr(media, "audio", None)
    if url is None:
        return ()
    suffix = ".mp4" if kind in ("video", "voice") else ".jpg"
    return (Attachment(kind=kind, url=_str(url),
                       filename=f"{item_id}{suffix}",
                       caption=_str(getattr(media, "caption_text", "")) or None),)


def _message(item: Any, thread_id: str, me_id: str) -> Message:
    sender_id = _str(getattr(item, "user_id", ""))
    attachments = _attachments(item)
    text = getattr(item, "text", None) or None
    if text is None and not attachments:
        text = _describe(item) or None
    return Message(
        item_id=_str(getattr(item, "id", "")),
        thread_id=thread_id,
        sender_id=sender_id,
        timestamp=_utc(getattr(item, "timestamp", 0)),
        text=text,
        attachments=attachments,
        reply_to_item_id=_str(getattr(getattr(item, "reply", None), "id", "")) or None,
        is_from_me=sender_id == me_id,
    )


def _snapshot(thread: Any, me_id: str) -> ThreadSnapshot:
    users = list(getattr(thread, "users", []) or [])
    participants = tuple(_participant(u) for u in users)
    messages = list(getattr(thread, "messages", []) or [])
    last = messages[0].timestamp if messages else getattr(thread, "last_activity_at", 0)
    title = _str(getattr(thread, "thread_title", "")) or ", ".join(p.username for p in participants)
    return ThreadSnapshot(
        thread_id=_str(getattr(thread, "id", "")),
        title=title,
        is_group=bool(getattr(thread, "is_group", False)),
        participants=participants,
        last_activity=_utc(last),
    )


class InstagrapiClient:
    """Single-flight instagrapi wrapper.

    Every public method goes through `_call`, which holds one lock and paces
    the call. Nothing here ever marks a thread as seen.
    """

    def __init__(self, client: Any, pacer: Pacer) -> None:
        self._c = client
        self._pacer = pacer
        self._lock = threading.Lock()
        self._me_id: str | None = None

    def _call(self, fn: Callable[[], Any]) -> Any:
        """The single-flight gate. Nothing calls instagrapi except through here."""
        with self._lock:
            self._pacer.wait()
            try:
                return fn()
            except Exception as exc:
                raise _translate(exc) from exc

    async def run(self, fn: Callable[[], Any]) -> Any:
        """Async bridge — keeps the Discord event loop unblocked."""
        return await asyncio.to_thread(self._call, fn)

    @property
    def me_id(self) -> str:
        if self._me_id is None:
            self._me_id = _str(self._call(lambda: self._c.user_id))
        return self._me_id

    def me_participant(self) -> Participant:
        """Who *you* are, as a Participant.

        Instagram omits the logged-in account from `thread.users`, so without
        this every message you send from your phone mirrors into Discord as an
        unnamed stranger with a default avatar.
        """
        # Resolve the id BEFORE entering `_call`: the single-flight lock is a
        # plain, non-reentrant Lock, so reading `self.me_id` inside the lambda
        # deadlocks the worker thread against itself.
        user_id = self.me_id
        return _participant(self._call(lambda: self._c.user_info(user_id)))

    def fetch_inbox(self, limit: int = 20) -> list[ThreadSnapshot]:
        threads = self._call(lambda: self._c.direct_threads(amount=limit))
        me_id = self.me_id
        return [_snapshot(t, me_id) for t in threads]

    def fetch_messages(self, thread_id: str, limit: int = 25) -> list[Message]:
        items = self._call(lambda: self._c.direct_messages(thread_id, amount=limit))
        me_id = self.me_id
        # instagrapi returns newest-first; the project speaks chronological.
        return [_message(i, thread_id, me_id) for i in reversed(list(items))
                if _str(getattr(i, "item_type", "")) not in SKIPPED_ITEM_TYPES]

    def fetch_events(self, thread_id: str, limit: int = 25) -> list[dict]:
        """Reaction state of the recent window. instagrapi hangs reactions off
        the thread item; shapes stop here like everything else."""
        items = self._call(lambda: self._c.direct_messages(thread_id, amount=limit))
        rows: list[dict] = []
        for item in items:
            reactions = getattr(item, "reactions", None)
            likes = list(getattr(reactions, "likes", []) or []) if reactions else []
            emojis = list(getattr(reactions, "emojis", []) or []) if reactions else []
            rows.append({
                "item_id": _str(getattr(item, "id", "")),
                "reactions": [
                    {"emoji": _str(getattr(r, "emoji", "") or "\u2764\ufe0f"),
                     "actor_id": _str(getattr(r, "sender_id", getattr(r, "user_id", "")))}
                    for r in [*likes, *emojis]
                ],
            })
        return rows

    def send_text(self, thread_id: str, text: str) -> str:
        item = self._call(lambda: self._c.direct_send(text, thread_ids=[thread_id]))
        return _str(getattr(item, "id", ""))

    def send_photo(self, thread_id: str, path: Path) -> str:
        item = self._call(lambda: self._c.direct_send_photo(Path(path), thread_ids=[thread_id]))
        return _str(getattr(item, "id", ""))

    def send_video(self, thread_id: str, path: Path) -> str:
        item = self._call(lambda: self._c.direct_send_video(Path(path), thread_ids=[thread_id]))
        return _str(getattr(item, "id", ""))

    def user_id_from_username(self, username: str) -> str:
        return _str(self._call(lambda: self._c.user_id_from_username(username)))

    def thread_with_users(self, user_ids: list[str]) -> ThreadSnapshot:
        thread = self._call(lambda: self._c.direct_thread_by_participants(user_ids))
        return _snapshot(thread, self.me_id)

    def download(self, url: str, dest: Path) -> Path:
        import httpx

        def _fetch() -> Path:
            with httpx.stream("GET", url, follow_redirects=True, timeout=30) as response:
                response.raise_for_status()
                with open(dest, "wb") as fh:
                    for chunk in response.iter_bytes():
                        fh.write(chunk)
            return Path(dest)

        return self._call(_fetch)

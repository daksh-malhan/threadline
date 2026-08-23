from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

AttachmentKind = Literal["photo", "video", "voice", "share", "other"]


@dataclass(frozen=True)
class Participant:
    ig_user_id: str
    username: str
    display_name: str
    avatar_url: str | None = None

    @property
    def label(self) -> str:
        """How this person is shown as a Discord webhook username."""
        if self.display_name and self.display_name != self.username:
            return f"{self.display_name} (@{self.username})"
        return f"@{self.username}"


@dataclass(frozen=True)
class Attachment:
    kind: AttachmentKind
    url: str | None
    filename: str
    caption: str | None = None


@dataclass(frozen=True)
class Message:
    item_id: str
    thread_id: str
    sender_id: str
    timestamp: datetime  # timezone-aware UTC, always
    text: str | None = None
    attachments: tuple[Attachment, ...] = ()
    reply_to_item_id: str | None = None
    is_from_me: bool = False


@dataclass(frozen=True)
class ThreadSnapshot:
    thread_id: str
    title: str
    is_group: bool
    participants: tuple[Participant, ...]
    last_activity: datetime

    def participant(self, ig_user_id: str) -> Participant | None:
        return next((p for p in self.participants if p.ig_user_id == ig_user_id), None)


@dataclass(frozen=True)
class ReactionEvent:
    thread_id: str
    item_id: str
    emoji: str
    actor_id: str
    removed: bool = False


@dataclass(frozen=True)
class UnsendEvent:
    thread_id: str
    item_id: str

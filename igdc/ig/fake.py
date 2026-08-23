from __future__ import annotations
import itertools, json
from datetime import datetime, timezone
from pathlib import Path
from igdc.core.models import Message, Participant, ThreadSnapshot

def _utc(epoch: int) -> datetime:
    return datetime.fromtimestamp(epoch, tz=timezone.utc)

class FakeIGClient:
    """Fixture-driven IGClient. Used by every section that would otherwise
    need live Instagram traffic. Records calls so tests can assert on them."""

    def __init__(self, data: dict) -> None:
        self._data = data
        self._counter = itertools.count(1000)
        self.sent: list[tuple[str, str]] = []
        self.sent_media: list[tuple[str, str]] = []
        self.downloads: list[str] = []

    @classmethod
    def from_file(cls, path: Path) -> "FakeIGClient":
        return cls(json.loads(Path(path).read_text()))

    @property
    def me_id(self) -> str:
        return self._data["me_id"]

    def _thread(self, thread_id: str) -> dict:
        for t in self._data["threads"]:
            if t["thread_id"] == thread_id:
                return t
        raise KeyError(thread_id)

    def _snapshot(self, t: dict) -> ThreadSnapshot:
        return ThreadSnapshot(
            thread_id=t["thread_id"], title=t["title"], is_group=t["is_group"],
            participants=tuple(Participant(**p) for p in t["participants"]),
            last_activity=_utc(t["last_activity"]),
        )

    def me_participant(self) -> Participant:
        return Participant(self.me_id, self._data.get("me_username", "you"), "you")

    def fetch_inbox(self, limit: int = 20) -> list[ThreadSnapshot]:
        threads = sorted(self._data["threads"], key=lambda t: t["last_activity"], reverse=True)
        return [self._snapshot(t) for t in threads[:limit]]

    def fetch_messages(self, thread_id: str, limit: int = 25) -> list[Message]:
        t = self._thread(thread_id)
        msgs = sorted(t["messages"], key=lambda m: m["timestamp"])[-limit:]
        return [
            Message(
                item_id=m["item_id"], thread_id=thread_id, sender_id=m["sender_id"],
                timestamp=_utc(m["timestamp"]), text=m.get("text"),
                attachments=(), is_from_me=m["sender_id"] == self.me_id,
            )
            for m in msgs
        ]

    def fetch_events(self, thread_id: str, limit: int = 25) -> list[dict]:
        """Current reaction state of the window, as raw rows. Deciding what
        *changed* needs the store, so that lives in the Router."""
        t = self._thread(thread_id)
        msgs = sorted(t["messages"], key=lambda m: m["timestamp"])[-limit:]
        return [{"item_id": m["item_id"],
                 "reactions": [dict(r) for r in m.get("reactions", [])]}
                for m in msgs]

    def send_text(self, thread_id: str, text: str) -> str:
        item_id = f"sent{next(self._counter)}"
        t = self._thread(thread_id)
        ts = max(m["timestamp"] for m in t["messages"]) + 1 if t["messages"] else 1
        t["messages"].append({"item_id": item_id, "sender_id": self.me_id,
                              "timestamp": ts, "text": text})
        t["last_activity"] = ts
        self.sent.append((thread_id, text))
        return item_id

    def send_photo(self, thread_id: str, path) -> str:
        self.sent_media.append((thread_id, str(path)))
        return self.send_text(thread_id, f"[photo {Path(path).name}]")

    def send_video(self, thread_id: str, path) -> str:
        self.sent_media.append((thread_id, str(path)))
        return self.send_text(thread_id, f"[video {Path(path).name}]")

    def user_id_from_username(self, username: str) -> str:
        for t in self._data["threads"]:
            for p in t["participants"]:
                if p["username"] == username:
                    return p["ig_user_id"]
        raise KeyError(username)

    def thread_with_users(self, user_ids: list[str]) -> ThreadSnapshot:
        for t in self._data["threads"]:
            # Participants exclude the logged-in account, exactly as
            # instagrapi's `thread.users` does.
            if sorted(p["ig_user_id"] for p in t["participants"]) == sorted(user_ids):
                return self._snapshot(t)
        raise KeyError(user_ids)

    def download(self, url: str, dest: Path) -> Path:
        self.downloads.append(url)
        Path(dest).write_bytes(b"fake-media")
        return Path(dest)

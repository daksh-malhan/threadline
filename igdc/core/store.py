from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS mapping (
    ig_thread_id      TEXT PRIMARY KEY,
    discord_thread_id INTEGER NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS cursor (
    ig_thread_id TEXT PRIMARY KEY,
    epoch        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seen (
    rowid_alias INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id     TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS outbound (
    item_id TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS message_ref (
    item_id            TEXT PRIMARY KEY,
    discord_message_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reactions (
    item_id     TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL
);
"""


class Store:
    """Throwaway cache. Everything here is reconstructible from Discord.

    Deliberately stores NO message text and NO media — see the spec's
    storage constraint. If you are tempted to add a `body` column, don't.
    """

    SEEN_LIMIT = 5000

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> "Store":
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        conn.commit()
        return cls(conn)

    def close(self) -> None:
        self._conn.close()

    # --- mappings -------------------------------------------------------
    def put_mapping(self, ig_thread_id: str, discord_thread_id: int) -> None:
        self._conn.execute(
            "INSERT INTO mapping (ig_thread_id, discord_thread_id) VALUES (?, ?) "
            "ON CONFLICT(ig_thread_id) DO UPDATE SET discord_thread_id=excluded.discord_thread_id",
            (ig_thread_id, discord_thread_id),
        )
        self._conn.commit()

    def discord_thread_for(self, ig_thread_id: str) -> int | None:
        row = self._conn.execute(
            "SELECT discord_thread_id FROM mapping WHERE ig_thread_id=?", (ig_thread_id,)
        ).fetchone()
        return row[0] if row else None

    def ig_thread_for(self, discord_thread_id: int) -> str | None:
        row = self._conn.execute(
            "SELECT ig_thread_id FROM mapping WHERE discord_thread_id=?", (discord_thread_id,)
        ).fetchone()
        return row[0] if row else None

    def all_mappings(self) -> dict[str, int]:
        return dict(self._conn.execute("SELECT ig_thread_id, discord_thread_id FROM mapping"))

    # --- cursors --------------------------------------------------------
    def set_cursor(self, ig_thread_id: str, timestamp: datetime) -> None:
        self._conn.execute(
            "INSERT INTO cursor (ig_thread_id, epoch) VALUES (?, ?) "
            "ON CONFLICT(ig_thread_id) DO UPDATE SET epoch=excluded.epoch",
            (ig_thread_id, int(timestamp.timestamp())),
        )
        self._conn.commit()

    def get_cursor(self, ig_thread_id: str) -> datetime | None:
        row = self._conn.execute(
            "SELECT epoch FROM cursor WHERE ig_thread_id=?", (ig_thread_id,)
        ).fetchone()
        return datetime.fromtimestamp(row[0], tz=timezone.utc) if row else None

    # --- dedupe ---------------------------------------------------------
    def mark_seen(self, item_id: str) -> None:
        self._conn.execute("INSERT OR IGNORE INTO seen (item_id) VALUES (?)", (item_id,))
        self._conn.execute(
            "DELETE FROM seen WHERE rowid_alias <= "
            "(SELECT MAX(rowid_alias) FROM seen) - ?",
            (self.SEEN_LIMIT,),
        )
        self._conn.commit()

    def has_seen(self, item_id: str) -> bool:
        return (
            self._conn.execute("SELECT 1 FROM seen WHERE item_id=?", (item_id,)).fetchone()
            is not None
        )

    # --- echo suppression ----------------------------------------------
    def mark_outbound(self, item_id: str) -> None:
        self._conn.execute("INSERT OR IGNORE INTO outbound (item_id) VALUES (?)", (item_id,))
        self._conn.commit()

    def is_outbound(self, item_id: str) -> bool:
        return (
            self._conn.execute("SELECT 1 FROM outbound WHERE item_id=?", (item_id,)).fetchone()
            is not None
        )

    # --- item_id -> discord message (for reactions and unsends) ---------
    def put_message_ref(self, item_id: str, discord_message_id: int) -> None:
        self._conn.execute(
            "INSERT INTO message_ref (item_id, discord_message_id) VALUES (?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET discord_message_id=excluded.discord_message_id",
            (item_id, discord_message_id),
        )
        self._conn.commit()

    def discord_message_for(self, item_id: str) -> int | None:
        row = self._conn.execute(
            "SELECT discord_message_id FROM message_ref WHERE item_id=?", (item_id,)
        ).fetchone()
        return row[0] if row else None

    def reaction_fingerprint(self, item_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT fingerprint FROM reactions WHERE item_id = ?", (item_id,)).fetchone()
        return row[0] if row else None

    def set_reaction_fingerprint(self, item_id: str, fingerprint: str) -> None:
        """A fingerprint of who reacted with what — emoji and actor ids only,
        never message text."""
        self._conn.execute(
            "INSERT INTO reactions(item_id, fingerprint) VALUES (?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET fingerprint = excluded.fingerprint",
            (item_id, fingerprint))
        self._conn.commit()

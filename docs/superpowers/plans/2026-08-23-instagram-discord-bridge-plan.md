# Instagram → Discord Bridge — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Forward Instagram DMs into a private Discord server and reply to them from Discord, running locally on the user's Mac against a personal Instagram account.

**Architecture:** A single Python process. `discord.py` owns the asyncio event loop; all `instagrapi` calls are serialised onto one dedicated worker thread behind a lock. Discord is the system of record — the IG↔Discord mapping and resume cursors are encoded in Discord embeds — and SQLite is a throwaway cache rebuildable from Discord at any time.

**Tech Stack:** Python 3.11+, `discord.py` 2.x, `instagrapi`, stdlib `sqlite3`, `httpx`, `python-dotenv`, `uv`, `pytest` + `pytest-asyncio`.

**Spec:** `docs/superpowers/specs/2026-08-23-instagram-discord-bridge-design.md` — read it before starting any section.

---

## How to use this plan (READ THIS FIRST — fresh sessions start here)

This plan is divided into **sections**. Each section is one session's work: it has its own prerequisites, its own files, its own verification, and it leaves the repo in a working state. You do not need to have read any other section to build one.

**Protocol for a fresh session told "build the next section":**

1. Read `CLAUDE.md` at the repo root.
2. Read the spec (path above). Do not skip this — it holds the constraints that make this project not get the account banned.
3. Open **§ Progress Tracker** below. The next section to build is the first one whose checkbox is unticked.
4. Confirm that section's **Prereqs** are ticked. If they are not, stop and say so — sections are ordered for a reason.
5. Read only that section. Build it task by task, in order, TDD: failing test → run it → implement → run it → commit.
6. Run the section's **Verification** block. Every command in it must pass, and you must paste the real output. Do not claim a section is done without it.
7. Tick the section's checkbox in **§ Progress Tracker**, fill in the "Notes / deviations" cell, and commit that change with the section's work.
8. Report what you built, what you verified, and anything the next section's author needs to know.

**Rules that apply to every section:**

- Never mark a checkbox for work you did not verify. The tracker is the only memory across sessions; a false tick is worse than no tick.
- If reality contradicts the plan (an API differs, a signature does not fit), **do not silently improvise**. Implement the smallest thing that works, then record the deviation in the tracker's Notes cell and in `CLAUDE.md` § Deviations.
- Sections 0–6 require **no Instagram credentials and no live account traffic**. Do not log into Instagram before Section 4, and do not run the poller against a live account before Section 7.
- Commit at the end of every task, not just every section.

---

## Progress Tracker

| # | Section | Prereqs | Live IG? | Status | Notes / deviations |
|---|---------|---------|----------|--------|--------------------|
| 0 | Project scaffold, config, logging | — | no | [x] | Flat `igdc/` layout, not uv's `src/` (`module-root = ""` in pyproject). `.gitignore` pre-existed. `.env` holds **placeholder** Discord ids/token — replace before §6. pytest config in pyproject, `asyncio_mode = auto`. |
| 1 | Domain models + Discord marker codec | 0 | no | [x] | Built test-first in two commits: models (test → impl), then markers (test → impl). Plan's Step 1 wrote `models.py` before its test; reordered so the model test failed first. Code and names are exactly as specified. |
| 2 | SQLite cache store | 0, 1 | no | [x] | Implemented exactly as written; 9 tests pass. The no-text grep in the Verification block matches the `Store` docstring's own "don't add a `body` column" warning — no schema column matches. Every column is an id, an epoch, or a rowid. |
| 3 | Pacing, jitter, backoff, send caps | 0 | no | [x] | Implemented exactly as written; 8 tests pass, whole suite 27 passed in 0.38s. `--durations=5` slowest is 0.31s (§2's bounded-seen-set test) — nothing in pacing sleeps, clock/RNG/sleep are all injected. |
| 4 | IG session + login CLI | 0, 3 | **yes** | [x] | Verified live 2026-08-23. Human ran `uv run python -m igdc.ig.session login`; `session.json` written at `-rw-------` (600) and is gitignored. Reload check printed `reload OK <handle>`. Device settings are reused from the existing file on relogin, never regenerated. |
| 5 | IG client wrapper + fake client | 1, 3, 4 | read-only | [ ] | Code, 6 unit tests, and both static invariant greps pass (nothing outside `_call`, no seen receipts anywhere in `igdc/ig/`). Live Step 8 ran 2026-08-23 and printed 5 real conversations, correctly normalised (4 dm + 1 group, tz-aware UTC). **NOT ticked: the phone unread-badge confirmation is still outstanding** — the human could not check at the time. Tick only once they confirm no conversation was marked seen. |
| 6 | Discord bot, threads, rebuild-from-Discord | 0, 1, 2 | no | [x] | Verified live 2026-08-23 against a real bot and server. Selftest created thread `<thread-id>` in `#instagram` with starter footer `igt:selftest-thread`, message posted under the webhook identity `Selftest Person (@selftest)` with footer `igm:selftest-1787506863@...`. **Load-bearing gate passed:** deleted `igdc.sqlite3`, restarted, log read `rebuilt 1 mappings from discord` and the mapping table came back as `[('selftest-thread', <thread-id>)]`. `DiscordGateway.list_threads()` returns `DiscordThreadView`; `--selftest` is a permanent flag on `main.py`. |
| 7 | Inbound text pipeline (poller + router) | 2, 3, 5, 6 | **yes** | [ ] | Code + 9 unit tests done and committed (`4de98a4`); Steps 1–9 ticked. **The 7-point live milestone gate has NOT been run** — no credentials, and §5/§6 are themselves unticked. `main.py` takes `--no-poll` for Discord-only runs. `test_handle_thread_forwards_in_chronological_order` now creates the thread first, because §8 makes a *newly created* thread backfill rather than forward. |
| 8 | Backfill on thread creation | 7 | yes | [ ] | Code + 6 unit tests done and committed (`014aded`); Steps 1–6 ticked, live check NOT run. **`DiscordInbox.ensure_thread` now returns `tuple[int, bool]`** — §9–§13 must unpack it. Backfill covers every message *except the newest*: the newest is what created the thread and still forwards live below the history, exactly as §8's verification describes. |
| 9 | Inbound media | 7 | yes | [ ] | Code + 7 unit tests done and committed (`ef74556`); Steps 1–6 ticked, live check NOT run. `DiscordInbox` gained `ig`, `media_cache_dir`, `attachment_limit_bytes` ctor args. Cache deletion is in a `finally:` and is covered by a test that makes the Discord post throw. The plan's `assert IG.downloads == []` was wrong — `IG` is module-level and an earlier test downloads through it. |
| 10 | Reactions + unsends | 7 | yes | [ ] | Code + 8 unit tests done and committed (`fd78fe2`); Steps 1–5 ticked, live check NOT run. `fetch_events` returns **raw reaction rows**, not events — the seen/unsent diff needs the `Store`, so it lives in `Router.detect_events`. New `reactions(item_id, fingerprint)` table holds `actor_id:emoji` pairs only. Reactions only land on *forwarded* messages; backfilled context has no Discord message to react to. |
| 11 | Outbound text + echo suppression | 7 | **yes** | [ ] | Code + 7 unit tests committed (`1ca9e3a`). Guard order is exactly as specified. `OutboundHandler` stays transport-agnostic; `DiscordMessageView` in `bot.py` flattens a discord.py message into the shape it expects. **Live gate NOT run** — it needs a human typing in a thread. |
| 12 | Outbound media | 11 | yes | [ ] | Code + 5 unit tests committed (`cbf66fd`). All attachments are validated by extension *before* any send, so a rejected second file cannot leave the first half-sent. **Live gate NOT run.** |
| 13 | `/dm` command + caps | 11 | **yes** | [ ] | Code + 4 unit tests committed (`46b75e9`). **Deviation:** the daily cap is checked *before* resolving the username, not after as Step 3 says — a refusal now costs zero Instagram calls. Passes the plan's tests unchanged. **Live gate NOT run.** |
| 14 | Challenge handling + pause/resume | 4, 6 | yes | [ ] | Code + 7 unit tests committed (`2cff721`). **Deviation:** a challenge code cannot be submitted from Discord — this project stores no password by design, so `ChallengeManager` has no resolver and the alert routes the human to `python -m igdc.ig.session login` instead. The 6-digit listener still exists and explains itself. **Live gate NOT run.** |
| 15 | Adaptive pacing wiring, catch-up caps, launchd | 7, 14 | yes | [ ] | Code + 2 unit tests committed (`38488f1`); `ops/com.igdc.bridge.plist` passes `plutil -lint`, `README.md` written. `summarise_skipped` posts the gap note via the new `DiscordInbox.post_notice`. `poller.py` has one non-schedule sleep, `PAUSED_RECHECK_SECONDS`, used only while paused when no Instagram calls happen at all. **Live gate NOT run** — it needs a day of observation and a reboot. |

**Milestones:** after §7 the bridge is genuinely useful (read your DMs in Discord). After §11 it is complete as a product (read and reply). §12–15 are fidelity and operations.

---

## Global Constraints

Copied verbatim from the spec. Every task's requirements implicitly include these.

- **Never send a seen receipt to Instagram.** No call to `direct_send_seen` or equivalent, anywhere, ever.
- **Instagram calls are single-flight.** All `instagrapi` calls go through one worker thread behind one lock. Never call it from two places concurrently, never call it from the asyncio event loop directly.
- **Device settings are pinned.** `session.json` device settings are generated once and reused forever. Never regenerate them on relogin.
- **No blind retries into a challenge or block.** On `login_required`, `feedback_required`, `ChallengeRequired`, or `PleaseWaitFewMinutes`: pause, alert, wait for a human.
- **No message text or media is ever written to SQLite or disk permanently.** Media is cached to a temp dir and deleted after upload.
- **Polling is jittered.** No fixed interval anywhere in the poll loop.
- **Out of scope — do not build:** message requests inbox, typing indicators, read receipts, outbound emoji reactions, unsend/mark-read commands, multi-account, web UI, local message archive.
- **Python 3.11+.** Timestamps are always timezone-aware UTC `datetime`.
- Secrets live in `.env` and `session.json`, both gitignored, `session.json` chmod 600.

---

## File Structure

| Path | Responsibility | Built in |
|---|---|---|
| `pyproject.toml` | deps, pytest config | §0 |
| `.env.example` | documented config template | §0 |
| `igdc/config.py` | env parsing + validation, fail fast | §0 |
| `igdc/logging_setup.py` | rotating file + console logging | §0 |
| `igdc/core/models.py` | transport-agnostic dataclasses | §1 |
| `igdc/dc/markers.py` | encode/decode `igt:` / `igm:` markers | §1 |
| `igdc/core/store.py` | SQLite cache: mappings, cursors, seen ids | §2 |
| `igdc/core/pacing.py` | Pacer, AdaptiveSchedule, Backoff, SendCap | §3 |
| `igdc/ig/session.py` | login CLI, session.json, device pinning | §4 |
| `igdc/ig/client.py` | `IGClient` protocol + instagrapi impl + worker thread | §5 |
| `igdc/ig/fake.py` | `FakeIGClient` fixture-driven test double | §5 |
| `igdc/dc/bot.py` | discord.py client, lifecycle, startup rebuild | §6 |
| `igdc/dc/inbox.py` | thread create/lookup, rendering, webhook posting | §6, §8, §9, §10 |
| `igdc/ig/poller.py` | adaptive poll loop, thread diffing | §7, §15 |
| `igdc/core/router.py` | dedupe, echo suppression, forward decisions | §7, §11 |
| `igdc/dc/outbound.py` | Discord message → IG send | §11, §12 |
| `igdc/dc/control.py` | `/status`, `/pause`, `/resume`, `/dm`, code capture | §13, §14 |
| `igdc/ig/challenge.py` | challenge state machine | §14 |
| `igdc/main.py` | wiring + graceful shutdown | §6, grows each section |
| `tests/` | mirrors `igdc/` package layout | every section |

---

## Section 0: Project scaffold, config, logging

**Prereqs:** none. **Live IG:** no.

**Goal:** A `uv`-managed Python package that boots, validates its configuration, logs, and has a green test suite.

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `igdc/__init__.py`, `igdc/config.py`, `igdc/logging_setup.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `igdc.config.Config` (frozen dataclass), `igdc.config.load_config(env: Mapping[str, str]) -> Config`, `igdc.config.ConfigError`, `igdc.logging_setup.setup_logging(level: str, log_dir: Path) -> None`

- [x] **Step 1: Initialise the project**

```bash
uv init --package --name igdc --python 3.11
uv add "discord.py>=2.3" instagrapi httpx python-dotenv
uv add --dev pytest pytest-asyncio
```

- [x] **Step 2: Write `.gitignore`**

```gitignore
.venv/
__pycache__/
*.pyc
.env
session.json
logs/
media_cache/
*.sqlite3
.pytest_cache/
```

- [x] **Step 3: Write `.env.example`**

```dotenv
# Discord — from https://discord.com/developers/applications
# The bot MUST have the Message Content Intent enabled or replies cannot be read.
DISCORD_TOKEN=
DISCORD_GUILD_ID=
INBOX_CHANNEL_ID=        # private text channel where conversation threads are created
CONTROL_CHANNEL_ID=      # private text channel for alerts and challenge codes
OWNER_USER_ID=           # your Discord user id — the ONLY account allowed to send

# Instagram
IG_USERNAME=

# Paths
DB_PATH=./igdc.sqlite3
SESSION_PATH=./session.json
LOG_DIR=./logs
MEDIA_CACHE_DIR=./media_cache

# Tunables
POLL_ACTIVE_MIN=8
POLL_ACTIVE_MAX=12
POLL_IDLE_MIN=90
POLL_IDLE_MAX=150
ACTIVE_WINDOW_SECONDS=300
MIN_CALL_GAP_SECONDS=1.2
BACKFILL_MESSAGES=25
CATCHUP_CAP_PER_THREAD=50
DISCORD_ATTACHMENT_LIMIT_MB=8
SENDS_PER_HOUR=30
NEW_CONVOS_PER_DAY=3
LOG_LEVEL=INFO
```

- [x] **Step 4: Write the failing config test**

```python
# tests/test_config.py
import pytest
from igdc.config import load_config, ConfigError

BASE = {
    "DISCORD_TOKEN": "t", "DISCORD_GUILD_ID": "1", "INBOX_CHANNEL_ID": "2",
    "CONTROL_CHANNEL_ID": "3", "OWNER_USER_ID": "4", "IG_USERNAME": "me",
}

def test_load_config_applies_defaults():
    cfg = load_config(BASE)
    assert cfg.owner_user_id == 4
    assert cfg.backfill_messages == 25
    assert cfg.poll_active == (8.0, 12.0)

def test_missing_required_key_names_the_key():
    with pytest.raises(ConfigError) as exc:
        load_config({k: v for k, v in BASE.items() if k != "DISCORD_TOKEN"})
    assert "DISCORD_TOKEN" in str(exc.value)

def test_non_numeric_id_is_rejected():
    with pytest.raises(ConfigError) as exc:
        load_config({**BASE, "OWNER_USER_ID": "not-a-number"})
    assert "OWNER_USER_ID" in str(exc.value)
```

- [x] **Step 5: Run it and confirm it fails**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'igdc.config'`

- [x] **Step 6: Implement `igdc/config.py`**

```python
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

class ConfigError(Exception):
    """Configuration is missing or malformed. Raised at boot, never at runtime."""

@dataclass(frozen=True)
class Config:
    discord_token: str
    guild_id: int
    inbox_channel_id: int
    control_channel_id: int
    owner_user_id: int
    ig_username: str
    db_path: Path
    session_path: Path
    log_dir: Path
    media_cache_dir: Path
    poll_active: tuple[float, float]
    poll_idle: tuple[float, float]
    active_window_seconds: float
    min_call_gap_seconds: float
    backfill_messages: int
    catchup_cap_per_thread: int
    attachment_limit_bytes: int
    sends_per_hour: int
    new_convos_per_day: int
    log_level: str

def _req(env: Mapping[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise ConfigError(f"Missing required config key: {key} (see .env.example)")
    return value

def _int(env: Mapping[str, str], key: str, default: int | None = None) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        if default is None:
            raise ConfigError(f"Missing required config key: {key} (see .env.example)")
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"Config key {key} must be an integer, got {raw!r}") from exc

def _float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"Config key {key} must be a number, got {raw!r}") from exc

def load_config(env: Mapping[str, str]) -> Config:
    return Config(
        discord_token=_req(env, "DISCORD_TOKEN"),
        guild_id=_int(env, "DISCORD_GUILD_ID"),
        inbox_channel_id=_int(env, "INBOX_CHANNEL_ID"),
        control_channel_id=_int(env, "CONTROL_CHANNEL_ID"),
        owner_user_id=_int(env, "OWNER_USER_ID"),
        ig_username=_req(env, "IG_USERNAME"),
        db_path=Path(env.get("DB_PATH", "./igdc.sqlite3")),
        session_path=Path(env.get("SESSION_PATH", "./session.json")),
        log_dir=Path(env.get("LOG_DIR", "./logs")),
        media_cache_dir=Path(env.get("MEDIA_CACHE_DIR", "./media_cache")),
        poll_active=(_float(env, "POLL_ACTIVE_MIN", 8.0), _float(env, "POLL_ACTIVE_MAX", 12.0)),
        poll_idle=(_float(env, "POLL_IDLE_MIN", 90.0), _float(env, "POLL_IDLE_MAX", 150.0)),
        active_window_seconds=_float(env, "ACTIVE_WINDOW_SECONDS", 300.0),
        min_call_gap_seconds=_float(env, "MIN_CALL_GAP_SECONDS", 1.2),
        backfill_messages=_int(env, "BACKFILL_MESSAGES", 25),
        catchup_cap_per_thread=_int(env, "CATCHUP_CAP_PER_THREAD", 50),
        attachment_limit_bytes=_int(env, "DISCORD_ATTACHMENT_LIMIT_MB", 8) * 1024 * 1024,
        sends_per_hour=_int(env, "SENDS_PER_HOUR", 30),
        new_convos_per_day=_int(env, "NEW_CONVOS_PER_DAY", 3),
        log_level=env.get("LOG_LEVEL", "INFO").upper(),
    )
```

- [x] **Step 7: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_config.py -v`
Expected: 3 passed

- [x] **Step 8: Implement `igdc/logging_setup.py`**

```python
from __future__ import annotations
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

def setup_logging(level: str, log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s %(message)s")
    file_handler = RotatingFileHandler(log_dir / "igdc.log", maxBytes=5_000_000, backupCount=3)
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [file_handler, console]
    logging.getLogger("discord").setLevel(logging.WARNING)
```

- [x] **Step 9: Add a config-check entrypoint to `igdc/config.py`**

```python
if __name__ == "__main__":  # python -m igdc.config
    import os, sys
    from dotenv import load_dotenv
    load_dotenv()
    try:
        cfg = load_config(os.environ)
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print("config OK")
    for field, value in cfg.__dict__.items():
        shown = "***" if "token" in field else value
        print(f"  {field} = {shown}")
```

- [x] **Step 10: Commit**

```bash
git add -A && git commit -m "feat: project scaffold, config validation, logging"
```

**Verification (must pass before ticking §0):**

```bash
uv run pytest -v                 # all green
cp .env.example .env             # fill in Discord ids; IG_USERNAME can be your handle
uv run python -m igdc.config     # prints "config OK" and the resolved values
```

---

## Section 1: Domain models + Discord marker codec

**Prereqs:** §0. **Live IG:** no.

**Goal:** Transport-agnostic message types, and the codec that lets Discord act as the system of record. Pure functions, no I/O — this section is entirely unit-testable.

**Files:**
- Create: `igdc/core/__init__.py`, `igdc/core/models.py`, `igdc/dc/__init__.py`, `igdc/dc/markers.py`, `tests/test_models.py`, `tests/test_markers.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `Participant`, `Attachment`, `Message`, `ThreadSnapshot`, `ReactionEvent`, `UnsendEvent`; `encode_thread_marker`, `decode_thread_marker`, `encode_message_marker`, `decode_message_marker`. Every later section depends on these exact names.

- [x] **Step 1: Write `igdc/core/models.py`**

```python
from __future__ import annotations
from dataclasses import dataclass, field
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
    timestamp: datetime          # timezone-aware UTC, always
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
```

- [x] **Step 2: Write the failing marker test**

```python
# tests/test_markers.py
from datetime import datetime, timezone
from igdc.dc.markers import (
    encode_thread_marker, decode_thread_marker,
    encode_message_marker, decode_message_marker,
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
```

- [x] **Step 3: Run it and confirm it fails**

Run: `uv run pytest tests/test_markers.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'igdc.dc.markers'`

- [x] **Step 4: Implement `igdc/dc/markers.py`**

```python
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
```

- [x] **Step 5: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_markers.py -v`
Expected: 4 passed

- [x] **Step 6: Write and pass the model test**

```python
# tests/test_models.py
from datetime import datetime, timezone
from igdc.core.models import Participant, ThreadSnapshot

def test_label_prefers_display_name_with_handle():
    assert Participant("1", "sarah_k", "Sarah Kaur").label == "Sarah Kaur (@sarah_k)"

def test_label_falls_back_to_handle_alone():
    assert Participant("1", "sarah_k", "sarah_k").label == "@sarah_k"

def test_participant_lookup_by_id():
    snap = ThreadSnapshot(
        thread_id="t1", title="Sarah", is_group=False,
        participants=(Participant("1", "sarah_k", "Sarah"),),
        last_activity=datetime.now(timezone.utc),
    )
    assert snap.participant("1").username == "sarah_k"
    assert snap.participant("nope") is None
```

Run: `uv run pytest tests/test_models.py -v` → 3 passed

- [x] **Step 7: Commit**

```bash
git add -A && git commit -m "feat: domain models and Discord marker codec"
```

**Verification (must pass before ticking §1):**

```bash
uv run pytest -v    # 10 passed (3 config + 4 markers + 3 models)
```

---

## Section 2: SQLite cache store

**Prereqs:** §0, §1. **Live IG:** no.

**Goal:** The local cache. It holds mappings, cursors and id sets — **never message text**. Everything in it must be reconstructible from Discord, which §6 will implement.

**Files:**
- Create: `igdc/core/store.py`, `tests/test_store.py`

**Interfaces:**
- Consumes: nothing at runtime; mirrors ids produced by §1's models.
- Produces: `Store` with `open(path)`, `put_mapping`, `discord_thread_for`, `ig_thread_for`, `all_mappings`, `get_cursor`, `set_cursor`, `mark_seen`, `has_seen`, `mark_outbound`, `is_outbound`, `put_message_ref`, `discord_message_for`, `close`.

- [x] **Step 1: Write the failing store test**

```python
# tests/test_store.py
from datetime import datetime, timezone
import pytest
from igdc.core.store import Store

@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "t.sqlite3")
    yield s
    s.close()

def test_mapping_roundtrips_both_directions(store):
    store.put_mapping("ig1", 555)
    assert store.discord_thread_for("ig1") == 555
    assert store.ig_thread_for(555) == "ig1"
    assert store.all_mappings() == {"ig1": 555}

def test_mapping_is_idempotent(store):
    store.put_mapping("ig1", 555)
    store.put_mapping("ig1", 555)
    assert store.all_mappings() == {"ig1": 555}

def test_cursor_roundtrips_as_utc(store):
    ts = datetime(2026, 8, 23, 9, 30, tzinfo=timezone.utc)
    store.set_cursor("ig1", ts)
    assert store.get_cursor("ig1") == ts

def test_cursor_is_none_before_first_set(store):
    assert store.get_cursor("unknown") is None

def test_seen_ids_dedupe(store):
    assert store.has_seen("m1") is False
    store.mark_seen("m1")
    assert store.has_seen("m1") is True

def test_seen_set_is_bounded(store):
    for i in range(store.SEEN_LIMIT + 50):
        store.mark_seen(f"m{i}")
    assert store.has_seen("m0") is False          # oldest evicted
    assert store.has_seen(f"m{store.SEEN_LIMIT + 49}") is True

def test_outbound_ids_are_tracked_separately_from_seen(store):
    store.mark_outbound("o1")
    assert store.is_outbound("o1") is True
    assert store.is_outbound("m1") is False

def test_message_ref_maps_item_id_to_discord_message(store):
    store.put_message_ref("m1", 777)
    assert store.discord_message_for("m1") == 777
    assert store.discord_message_for("nope") is None

def test_store_survives_reopen(tmp_path):
    path = tmp_path / "t.sqlite3"
    s1 = Store.open(path); s1.put_mapping("ig1", 555); s1.close()
    s2 = Store.open(path)
    assert s2.discord_thread_for("ig1") == 555
    s2.close()
```

- [x] **Step 2: Run it and confirm it fails**

Run: `uv run pytest tests/test_store.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'igdc.core.store'`

- [x] **Step 3: Implement `igdc/core/store.py`**

```python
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
            "(SELECT MAX(rowid_alias) FROM seen) - ?", (self.SEEN_LIMIT,)
        )
        self._conn.commit()

    def has_seen(self, item_id: str) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM seen WHERE item_id=?", (item_id,)
        ).fetchone() is not None

    # --- echo suppression ----------------------------------------------
    def mark_outbound(self, item_id: str) -> None:
        self._conn.execute("INSERT OR IGNORE INTO outbound (item_id) VALUES (?)", (item_id,))
        self._conn.commit()

    def is_outbound(self, item_id: str) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM outbound WHERE item_id=?", (item_id,)
        ).fetchone() is not None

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
```

- [x] **Step 4: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_store.py -v`
Expected: 9 passed

- [x] **Step 5: Commit**

```bash
git add -A && git commit -m "feat: SQLite cache store for mappings, cursors and dedupe"
```

**Verification (must pass before ticking §2):**

```bash
uv run pytest -v
# Then confirm the no-text constraint holds — this must print nothing:
grep -nE "\b(text|body|content|caption)\b" igdc/core/store.py | grep -i "column\|TEXT NOT NULL" | grep -v item_id
```

---

## Section 3: Pacing, jitter, backoff, send caps

**Prereqs:** §0. **Live IG:** no.

**Goal:** All the timing behaviour that keeps this account alive, isolated into pure, deterministically testable classes. Clock and RNG are injected so tests never sleep.

**Files:**
- Create: `igdc/core/pacing.py`, `tests/test_pacing.py`

**Interfaces:**
- Produces: `Pacer(min_gap, jitter, rng, clock, sleep)` with `wait()`; `AdaptiveSchedule(active, idle, active_window, rng)` with `next_delay(now, last_activity)`; `Backoff(base, factor, cap)` with `next_delay()` / `reset()`; `SendCap(per_hour, new_convos_per_day, clock)` with `allow_send()`, `record_send()`, `allow_new_convo()`, `record_new_convo()`.

- [x] **Step 1: Write the failing pacing test**

```python
# tests/test_pacing.py
import random
import pytest
from igdc.core.pacing import Pacer, AdaptiveSchedule, Backoff, SendCap

class FakeClock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t
    def advance(self, seconds): self.t += seconds

def test_pacer_sleeps_the_remaining_gap():
    clock, slept = FakeClock(), []
    p = Pacer(min_gap=1.2, jitter=0.0, rng=random.Random(0), clock=clock, sleep=slept.append)
    p.wait()                      # first call never waits
    assert slept == []
    clock.advance(0.2)
    p.wait()
    assert slept and 0.9 < slept[-1] <= 1.0

def test_pacer_does_not_sleep_when_gap_already_elapsed():
    clock, slept = FakeClock(), []
    p = Pacer(min_gap=1.2, jitter=0.0, rng=random.Random(0), clock=clock, sleep=slept.append)
    p.wait()
    clock.advance(5.0)
    p.wait()
    assert slept == []

def test_adaptive_schedule_is_fast_inside_the_active_window():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(0))
    assert 8 <= s.next_delay(now=1000, last_activity=900) <= 12

def test_adaptive_schedule_is_slow_when_idle():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(0))
    assert 90 <= s.next_delay(now=2000, last_activity=900) <= 150

def test_adaptive_schedule_never_returns_the_same_value_twice():
    s = AdaptiveSchedule(active=(8, 12), idle=(90, 150), active_window=300, rng=random.Random(1))
    delays = {s.next_delay(now=1000, last_activity=990) for _ in range(20)}
    assert len(delays) > 1, "fixed-interval polling is a bot signal — must be jittered"

def test_backoff_grows_then_caps_then_resets():
    b = Backoff(base=60, factor=2, cap=300)
    assert [b.next_delay() for _ in range(5)] == [60, 120, 240, 300, 300]
    b.reset()
    assert b.next_delay() == 60

def test_send_cap_blocks_after_the_hourly_limit():
    clock = FakeClock()
    cap = SendCap(per_hour=2, new_convos_per_day=1, clock=clock)
    for _ in range(2):
        assert cap.allow_send() is True
        cap.record_send()
    assert cap.allow_send() is False
    clock.advance(3601)
    assert cap.allow_send() is True

def test_new_conversation_cap_is_daily():
    clock = FakeClock()
    cap = SendCap(per_hour=100, new_convos_per_day=1, clock=clock)
    assert cap.allow_new_convo() is True
    cap.record_new_convo()
    assert cap.allow_new_convo() is False
    clock.advance(86401)
    assert cap.allow_new_convo() is True
```

- [x] **Step 2: Run it and confirm it fails**

Run: `uv run pytest tests/test_pacing.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'igdc.core.pacing'`

- [x] **Step 3: Implement `igdc/core/pacing.py`**

```python
from __future__ import annotations
import random
import time
from collections import deque
from typing import Callable

class Pacer:
    """Enforces a minimum, jittered gap between consecutive Instagram calls.

    Instagram calls are single-flight; this is the throttle in front of them.
    """

    def __init__(self, min_gap: float = 1.2, jitter: float = 0.4,
                 rng: random.Random | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._min_gap = min_gap
        self._jitter = jitter
        self._rng = rng or random.Random()
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None

    def wait(self) -> None:
        now = self._clock()
        if self._last is not None:
            target = self._min_gap + self._rng.uniform(0, self._jitter)
            remaining = target - (now - self._last)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock() + remaining
        self._last = now

class AdaptiveSchedule:
    """Poll fast just after activity, slowly when idle — always jittered."""

    def __init__(self, active: tuple[float, float] = (8, 12),
                 idle: tuple[float, float] = (90, 150),
                 active_window: float = 300,
                 rng: random.Random | None = None) -> None:
        self._active = active
        self._idle = idle
        self._active_window = active_window
        self._rng = rng or random.Random()

    def next_delay(self, now: float, last_activity: float) -> float:
        lo, hi = self._active if (now - last_activity) <= self._active_window else self._idle
        return self._rng.uniform(lo, hi)

class Backoff:
    """Exponential backoff for rate limits. Never retries into a challenge —
    that decision belongs to the challenge state machine, not here."""

    def __init__(self, base: float = 60, factor: float = 2, cap: float = 3600) -> None:
        self._base, self._factor, self._cap = base, factor, cap
        self._attempt = 0

    def next_delay(self) -> float:
        delay = min(self._base * (self._factor ** self._attempt), self._cap)
        self._attempt += 1
        return delay

    def reset(self) -> None:
        self._attempt = 0

class SendCap:
    """Outbound rate limits. Refuses loudly; callers must surface the refusal."""

    def __init__(self, per_hour: int = 30, new_convos_per_day: int = 3,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._per_hour = per_hour
        self._per_day = new_convos_per_day
        self._clock = clock
        self._sends: deque[float] = deque()
        self._convos: deque[float] = deque()

    def _prune(self, window: deque[float], age: float) -> None:
        cutoff = self._clock() - age
        while window and window[0] < cutoff:
            window.popleft()

    def allow_send(self) -> bool:
        self._prune(self._sends, 3600)
        return len(self._sends) < self._per_hour

    def record_send(self) -> None:
        self._sends.append(self._clock())

    def allow_new_convo(self) -> bool:
        self._prune(self._convos, 86400)
        return len(self._convos) < self._per_day

    def record_new_convo(self) -> None:
        self._convos.append(self._clock())
```

- [x] **Step 4: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_pacing.py -v`
Expected: 8 passed

- [x] **Step 5: Commit**

```bash
git add -A && git commit -m "feat: pacing, adaptive polling, backoff and send caps"
```

**Verification (must pass before ticking §3):**

```bash
uv run pytest -v            # 27 passed, and the suite runs in under a second
uv run pytest --durations=5 # confirms no test actually sleeps
```

---

## Section 4: Instagram session + login CLI

**Prereqs:** §0, §3. **Live IG:** **yes — this is the first section that touches the real account.**

**Goal:** Log in once, interactively, from the user's Mac, and persist a session with pinned device settings. Nothing else in the project ever performs a password login.

**Read before starting:** spec §8. The device-pinning rule is the whole point of this section.

**Files:**
- Create: `igdc/ig/__init__.py`, `igdc/ig/session.py`, `tests/test_session.py`

**Interfaces:**
- Produces: `load_session(path, username) -> instagrapi.Client` (raises `SessionMissing` / `SessionInvalid`), `interactive_login(path, username, password, verification_code=None) -> instagrapi.Client`, `SessionMissing`, `SessionInvalid`.

- [x] **Step 1: Write the failing session test (no network — the instagrapi client is faked)**

```python
# tests/test_session.py
import json
import pytest
from igdc.ig.session import load_session, SessionMissing, SessionInvalid

class FakeClient:
    def __init__(self):
        self.settings = {}
        self.loaded = None
        self.logged_in_user = None
    def load_settings(self, path):
        self.loaded = path
        self.settings = json.loads(open(path).read())
    def get_settings(self):
        return self.settings
    def account_info(self):
        if not self.settings.get("device_settings"):
            raise Exception("login_required")
        return {"username": "me"}

def test_missing_session_file_raises_session_missing(tmp_path):
    with pytest.raises(SessionMissing):
        load_session(tmp_path / "nope.json", "me", client_factory=FakeClient)

def test_valid_session_file_is_loaded(tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"device_settings": {"model": "x"}, "uuids": {}}))
    client = load_session(path, "me", client_factory=FakeClient)
    assert client.loaded == str(path)

def test_unusable_session_raises_session_invalid(tmp_path):
    path = tmp_path / "session.json"
    path.write_text(json.dumps({"device_settings": {}}))
    with pytest.raises(SessionInvalid):
        load_session(path, "me", client_factory=FakeClient)
```

- [x] **Step 2: Run it and confirm it fails**

Run: `uv run pytest tests/test_session.py -v` → `ModuleNotFoundError`

- [x] **Step 3: Implement `igdc/ig/session.py`**

```python
from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

class SessionMissing(Exception):
    """No session file. Run: uv run python -m igdc.ig.session login"""

class SessionInvalid(Exception):
    """Session file exists but Instagram rejected it. Re-run login."""

def _default_factory():
    from instagrapi import Client
    return Client()

def load_session(path: Path, username: str, client_factory: Callable[[], object] = _default_factory):
    """Load a saved session. NEVER regenerates device settings — a changed
    device fingerprint is the fastest way to get an account challenged."""
    path = Path(path)
    if not path.exists():
        raise SessionMissing(f"No session at {path}. Run: uv run python -m igdc.ig.session login")
    client = client_factory()
    client.load_settings(str(path))
    try:
        client.account_info()
    except Exception as exc:
        raise SessionInvalid(f"Saved session rejected by Instagram: {exc}") from exc
    log.info("instagram session loaded for %s", username)
    return client

def interactive_login(path: Path, username: str, password: str, verification_code: str = ""):
    """One-time interactive login. Writes session.json with mode 600."""
    from instagrapi import Client
    client = Client()
    path = Path(path)
    if path.exists():
        # Reuse the existing device fingerprint rather than minting a new one.
        client.load_settings(str(path))
        device = client.get_settings().get("device_settings")
        uuids = client.get_settings().get("uuids")
        client.set_settings({"device_settings": device, "uuids": uuids})
    client.login(username, password, verification_code=verification_code)
    client.dump_settings(str(path))
    os.chmod(path, 0o600)
    log.info("session written to %s", path)
    return client

if __name__ == "__main__":  # uv run python -m igdc.ig.session login
    import getpass, sys
    from dotenv import load_dotenv
    from igdc.config import load_config
    load_dotenv()
    cfg = load_config(os.environ)
    if len(sys.argv) < 2 or sys.argv[1] != "login":
        print("usage: python -m igdc.ig.session login"); raise SystemExit(2)
    pw = getpass.getpass(f"Instagram password for {cfg.ig_username}: ")
    code = input("2FA code (blank if none): ").strip()
    interactive_login(cfg.session_path, cfg.ig_username, pw, code)
    print(f"OK — session saved to {cfg.session_path}")
```

- [x] **Step 4: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_session.py -v` → 3 passed

- [x] **Step 5: Perform the real login (manual, once)**

```bash
uv run python -m igdc.ig.session login
ls -l session.json      # must show -rw------- (600)
```

If Instagram issues a challenge here, complete it in the Instagram app on the phone first, wait a few minutes, then retry. **Do not retry in a loop.**

- [x] **Step 6: Commit**

```bash
git add -A && git commit -m "feat: instagram session loading and one-time interactive login"
```

**Verification (must pass before ticking §4):**

```bash
uv run pytest -v
ls -l session.json                                   # exists, mode 600
git check-ignore session.json && echo "gitignored"   # must print gitignored
uv run python -c "
from dotenv import load_dotenv; load_dotenv()
import os; from igdc.config import load_config
from igdc.ig.session import load_session
cfg = load_config(os.environ)
c = load_session(cfg.session_path, cfg.ig_username)
print('reload OK', c.account_info().username)"
```

---

## Section 5: Instagram client wrapper + fake client

**Prereqs:** §1, §3, §4. **Live IG:** read-only (one inbox fetch at the end).

**Goal:** One interface — `IGClient` — that the rest of the project talks to, an instagrapi-backed implementation that serialises every call onto a single worker thread, and a fixture-driven fake so §6–§13 can be built and tested without touching Instagram.

**Files:**
- Create: `igdc/ig/client.py`, `igdc/ig/fake.py`, `tests/fixtures/inbox.json`, `tests/test_ig_client.py`

**Interfaces:**
- Consumes: `igdc.core.models`, `igdc.core.pacing.Pacer`.
- Produces: the `IGClient` protocol below. **Every later section codes against this protocol, not against instagrapi.**

```python
class IGClient(Protocol):
    def fetch_inbox(self, limit: int = 20) -> list[ThreadSnapshot]: ...
    def fetch_messages(self, thread_id: str, limit: int = 25) -> list[Message]: ...
    def send_text(self, thread_id: str, text: str) -> str: ...            # returns item_id
    def send_photo(self, thread_id: str, path: Path) -> str: ...
    def send_video(self, thread_id: str, path: Path) -> str: ...
    def user_id_from_username(self, username: str) -> str: ...
    def thread_with_users(self, user_ids: list[str]) -> ThreadSnapshot: ...
    def download(self, url: str, dest: Path) -> Path: ...
    @property
    def me_id(self) -> str: ...
```

- [x] **Step 1: Write `tests/fixtures/inbox.json`**

Two threads — one 1:1, one group — each with a couple of messages. Shape mirrors what §5's normaliser produces, not instagrapi's raw shape.

```json
{
  "me_id": "100",
  "threads": [
    {"thread_id": "t1", "title": "Sarah Kaur", "is_group": false, "last_activity": 1756000000,
     "participants": [
       {"ig_user_id": "100", "username": "me", "display_name": "Me", "avatar_url": null},
       {"ig_user_id": "200", "username": "sarah_k", "display_name": "Sarah Kaur", "avatar_url": "https://cdn/a.jpg"}],
     "messages": [
       {"item_id": "m1", "sender_id": "200", "timestamp": 1755999000, "text": "hey are you around"},
       {"item_id": "m2", "sender_id": "100", "timestamp": 1756000000, "text": "yeah whats up"}]},
    {"thread_id": "t2", "title": "trip planning", "is_group": true, "last_activity": 1756000500,
     "participants": [
       {"ig_user_id": "100", "username": "me", "display_name": "Me", "avatar_url": null},
       {"ig_user_id": "200", "username": "sarah_k", "display_name": "Sarah Kaur", "avatar_url": null},
       {"ig_user_id": "300", "username": "raj", "display_name": "Raj", "avatar_url": null}],
     "messages": [
       {"item_id": "m3", "sender_id": "300", "timestamp": 1756000500, "text": "flights booked"}]}
  ]
}
```

- [x] **Step 2: Write the failing fake-client test**

```python
# tests/test_ig_client.py
import json
from pathlib import Path
import pytest
from igdc.ig.fake import FakeIGClient

FIXTURE = Path(__file__).parent / "fixtures" / "inbox.json"

@pytest.fixture
def ig():
    return FakeIGClient.from_file(FIXTURE)

def test_fetch_inbox_returns_normalized_snapshots_newest_first(ig):
    threads = ig.fetch_inbox()
    assert [t.thread_id for t in threads] == ["t2", "t1"]
    assert threads[0].is_group is True
    assert threads[1].participant("200").username == "sarah_k"

def test_timestamps_are_timezone_aware_utc(ig):
    msg = ig.fetch_messages("t1")[0]
    assert msg.timestamp.tzinfo is not None
    assert msg.timestamp.utcoffset().total_seconds() == 0

def test_fetch_messages_is_chronological_and_flags_own_messages(ig):
    msgs = ig.fetch_messages("t1")
    assert [m.item_id for m in msgs] == ["m1", "m2"]
    assert msgs[0].is_from_me is False
    assert msgs[1].is_from_me is True

def test_send_text_appends_and_returns_a_new_item_id(ig):
    item_id = ig.send_text("t1", "on my way")
    assert item_id
    assert ig.fetch_messages("t1")[-1].text == "on my way"
    assert ig.fetch_messages("t1")[-1].is_from_me is True

def test_sent_calls_are_recorded_for_assertions(ig):
    ig.send_text("t1", "hello")
    assert ig.sent == [("t1", "hello")]
```

- [x] **Step 3: Run it and confirm it fails**

Run: `uv run pytest tests/test_ig_client.py -v` → `ModuleNotFoundError: igdc.ig.fake`

- [x] **Step 4: Implement `igdc/ig/fake.py`**

```python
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
            if sorted(p["ig_user_id"] for p in t["participants"]) == sorted([*user_ids, self.me_id]):
                return self._snapshot(t)
        raise KeyError(user_ids)

    def download(self, url: str, dest: Path) -> Path:
        self.downloads.append(url)
        Path(dest).write_bytes(b"fake-media")
        return Path(dest)
```

- [x] **Step 5: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_ig_client.py -v` → 5 passed

- [x] **Step 6: Implement `igdc/ig/client.py` — the real one**

Key requirements, all load-bearing:

1. A `Protocol` named `IGClient` with exactly the signatures listed under **Interfaces** above.
2. `InstagrapiClient` implementing it, holding a `Pacer` and a `threading.Lock`.
3. **Every** public method body is `with self._lock: self._pacer.wait(); ...` — this is what makes calls single-flight.
4. `run(fn)` async bridge: `await asyncio.to_thread(...)` is NOT enough on its own; the lock is what serialises, `to_thread` only keeps the event loop free.
5. Normalisation from instagrapi types into `igdc.core.models` happens here and nowhere else. Instagram's shapes must not leak past this module.
6. Map instagrapi exceptions to project exceptions: `ChallengeRequired`/`LoginRequired` → `IGChallenge`; `PleaseWaitFewMinutes`/rate limits → `IGRateLimited`; everything else → `IGError`. §14 keys off these three.

```python
from __future__ import annotations
import asyncio, logging, threading
from pathlib import Path
from typing import Any, Callable, Protocol
from igdc.core.models import Attachment, Message, Participant, ThreadSnapshot
from igdc.core.pacing import Pacer

log = logging.getLogger(__name__)

class IGError(Exception): ...
class IGChallenge(IGError): ...
class IGRateLimited(IGError): ...

class InstagrapiClient:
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
```

Write `_translate(exc)` to inspect the exception class name (`"Challenge" in name` → `IGChallenge`, `"PleaseWait"`/`"RateLimit"`/`429` → `IGRateLimited`, else `IGError`) so the project does not hard-depend on instagrapi's exception module layout.

Normalisers to write in the same file: `_participant(user) -> Participant`, `_message(item, thread_id, me_id) -> Message` (mapping `item.item_type` to `AttachmentKind`: `media`→photo/video by media_type, `voice_media`→voice, `media_share`/`clip`/`story_share`→share, unknown→other), `_snapshot(thread) -> ThreadSnapshot`.

- [x] **Step 7: Write a contract test that both clients satisfy**

```python
# append to tests/test_ig_client.py
from igdc.ig.client import IGClient
from igdc.ig.fake import FakeIGClient

def test_fake_satisfies_the_protocol():
    assert isinstance(FakeIGClient({"me_id": "1", "threads": []}), IGClient)
```

Requires `IGClient` to be declared `@runtime_checkable`.

Run: `uv run pytest tests/test_ig_client.py -v` → 6 passed

- [x] **Step 8: One live read-only smoke test**

```bash
uv run python -c "
from dotenv import load_dotenv; load_dotenv()
import os, random
from igdc.config import load_config
from igdc.ig.session import load_session
from igdc.ig.client import InstagrapiClient
from igdc.core.pacing import Pacer
cfg = load_config(os.environ)
ig = InstagrapiClient(load_session(cfg.session_path, cfg.ig_username), Pacer(cfg.min_call_gap_seconds))
for t in ig.fetch_inbox(limit=5):
    print(t.thread_id, '|', t.title, '| group' if t.is_group else '| dm', '|', t.last_activity)"
```

Expected: five real conversations printed. **Nothing is marked as read by this.** Verify on the phone that unread badges are unchanged.

- [x] **Step 9: Commit**

```bash
git add -A && git commit -m "feat: single-flight instagram client, normalisation, and fake client"
```

**Verification (must pass before ticking §5):**

```bash
uv run pytest -v
# single-flight invariant: every public instagrapi call goes through _call
grep -n "self\._c\." igdc/ig/client.py | grep -v "_call" | grep -v "lambda"   # must print nothing
grep -rn "direct_send_seen\|mark_seen\|seen(" igdc/ig/ | grep -v test          # must print nothing
```
Plus the live smoke output from Step 8 pasted into the session report, and confirmation that phone unread badges did not change.

---

## Section 6: Discord bot, threads, and rebuild-from-Discord

**Prereqs:** §0, §1, §2. **Live IG:** no — this section uses `FakeIGClient` only.

**Goal:** The Discord half stands up on its own: the bot connects, creates a thread per conversation with an `igt:` marker, posts messages through a webhook with per-sender identity, and — the important part — **rebuilds its entire mapping from Discord after the database is deleted.**

**Discord setup the human must do once (put this in the session report if not already done):**
1. Create the application and bot at discord.com/developers, enable **Message Content Intent**.
2. Invite it to a private server with: Manage Webhooks, Send Messages, Create Public Threads, Send Messages in Threads, Manage Messages, Add Reactions, Read Message History.
3. Create `#instagram` (inbox) and `#ig-control`; put their ids and your user id in `.env`.

**Files:**
- Create: `igdc/dc/bot.py`, `igdc/dc/inbox.py`, `igdc/main.py`, `tests/test_inbox.py`

**Interfaces:**
- Consumes: `Store`, `markers`, `models`.
- Produces:

```python
class DiscordInbox:
    async def ensure_thread(self, snap: ThreadSnapshot) -> int
    async def post_message(self, discord_thread_id: int, msg: Message, sender: Participant) -> int
    async def rebuild_mappings(self) -> dict[str, int]
    async def recover_cursor(self, discord_thread_id: int) -> tuple[str, datetime] | None
```

- [x] **Step 1: Write the failing inbox test against a fake Discord layer**

```python
# tests/test_inbox.py
from datetime import datetime, timezone
import pytest
from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.core.store import Store
from igdc.dc.inbox import DiscordInbox
from igdc.dc.markers import decode_thread_marker

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

class FakeThread:
    def __init__(self, id, name, starter_footer=""):
        self.id, self.name = id, name
        self.starter_footer = starter_footer
        self.messages = []

class FakeGateway:
    """Stands in for everything igdc talks to on Discord's side."""
    def __init__(self):
        self.threads, self._next = {}, iter(range(500, 600))
        self.posted = []
    async def create_thread(self, name, footer):
        tid = next(self._next)
        self.threads[tid] = FakeThread(tid, name, footer)
        return tid
    async def post_webhook(self, thread_id, username, avatar_url, content, footer, files=None):
        mid = len(self.posted) + 1
        self.posted.append((thread_id, username, content, footer))
        self.threads[thread_id].messages.append((mid, footer))
        return mid
    async def list_threads(self):
        return list(self.threads.values())
    async def newest_message_footer(self, thread_id):
        msgs = self.threads[thread_id].messages
        return msgs[-1][1] if msgs else None

SNAP = ThreadSnapshot(
    thread_id="t1", title="Sarah Kaur", is_group=False,
    participants=(Participant("200", "sarah_k", "Sarah Kaur"),), last_activity=TS)

@pytest.fixture
def inbox(tmp_path):
    return DiscordInbox(gateway=FakeGateway(), store=Store.open(tmp_path / "t.sqlite3"))

@pytest.mark.asyncio
async def test_ensure_thread_creates_once_and_caches(inbox):
    first = await inbox.ensure_thread(SNAP)
    second = await inbox.ensure_thread(SNAP)
    assert first == second
    assert len(inbox.gateway.threads) == 1

@pytest.mark.asyncio
async def test_created_thread_carries_the_ig_thread_marker(inbox):
    tid = await inbox.ensure_thread(SNAP)
    assert decode_thread_marker(inbox.gateway.threads[tid].starter_footer) == "t1"

@pytest.mark.asyncio
async def test_post_message_uses_sender_identity_and_stamps_the_item_marker(inbox):
    tid = await inbox.ensure_thread(SNAP)
    msg = Message("m1", "t1", "200", TS, text="hey")
    await inbox.post_message(tid, msg, SNAP.participants[0])
    _, username, content, footer = inbox.gateway.posted[-1]
    assert username == "Sarah Kaur (@sarah_k)"
    assert content == "hey"
    assert "igm:m1@" in footer

@pytest.mark.asyncio
async def test_mapping_rebuilds_from_discord_after_the_database_is_wiped(inbox, tmp_path):
    tid = await inbox.ensure_thread(SNAP)
    await inbox.post_message(tid, Message("m1", "t1", "200", TS, text="hey"), SNAP.participants[0])
    wiped = DiscordInbox(gateway=inbox.gateway, store=Store.open(tmp_path / "fresh.sqlite3"))
    assert await wiped.rebuild_mappings() == {"t1": tid}
    assert await wiped.recover_cursor(tid) == ("m1", TS)
```

- [x] **Step 2: Run it and confirm it fails**

Run: `uv run pytest tests/test_inbox.py -v` → `ModuleNotFoundError: igdc.dc.inbox`

- [x] **Step 3: Implement `igdc/dc/inbox.py`**

`DiscordInbox` takes a `gateway` (the thin Discord API surface faked above) and a `Store`. Required behaviour:

```python
async def ensure_thread(self, snap: ThreadSnapshot) -> int:
    existing = self.store.discord_thread_for(snap.thread_id)
    if existing is not None:
        return existing
    name = snap.title[:90] or "instagram"
    footer = encode_thread_marker(snap.thread_id)
    thread_id = await self.gateway.create_thread(name, footer)
    self.store.put_mapping(snap.thread_id, thread_id)
    return thread_id

async def post_message(self, discord_thread_id, msg, sender) -> int:
    footer = encode_message_marker(msg.item_id, msg.timestamp)
    message_id = await self.gateway.post_webhook(
        thread_id=discord_thread_id,
        username=sender.label,
        avatar_url=sender.avatar_url,
        content=msg.text or "",
        footer=footer,
    )
    self.store.mark_seen(msg.item_id)
    self.store.put_message_ref(msg.item_id, message_id)
    self.store.set_cursor(msg.thread_id, msg.timestamp)
    return message_id

async def rebuild_mappings(self) -> dict[str, int]:
    """Discord is the system of record. This is what makes the DB throwaway."""
    found = {}
    for thread in await self.gateway.list_threads():
        ig_id = decode_thread_marker(thread.starter_footer)
        if ig_id:
            self.store.put_mapping(ig_id, thread.id)
            found[ig_id] = thread.id
    return found

async def recover_cursor(self, discord_thread_id) -> tuple[str, datetime] | None:
    return decode_message_marker(await self.gateway.newest_message_footer(discord_thread_id))
```

- [x] **Step 4: Run the tests and confirm they pass**

Run: `uv run pytest tests/test_inbox.py -v` → 4 passed

- [x] **Step 5: Implement the real gateway in `igdc/dc/bot.py`**

A `DiscordGateway` class with the same four methods, backed by discord.py:
- `create_thread(name, footer)`: post a message to the inbox channel containing an embed whose **footer text** is `footer`, then `await message.create_thread(name=name, auto_archive_duration=10080)`; return `thread.id`. The starter message stays in the channel and is the durable record.
- `post_webhook(...)`: fetch-or-create a single named webhook on the inbox channel (cache it), then `webhook.send(content=..., username=..., avatar_url=..., thread=thread_obj, embed=<embed with footer>, files=..., wait=True)` and return the returned message's `.id`. Content over 2000 chars is split into chunks; the marker embed rides on the **last** chunk.
- `list_threads()`: `channel.threads` plus `async for t in channel.archived_threads(limit=None)`; each thread's `starter_footer` comes from `await channel.fetch_message(thread.id)` — a thread's id equals its starter message's id — reading `message.embeds[0].footer.text`.
- `newest_message_footer(thread_id)`: `async for m in thread.history(limit=20)` returning the first footer that decodes; 20 rather than 1 because ordinary chatter (bot notices) may sit on top.

- [x] **Step 6: Wire `igdc/main.py`**

Loads config → sets up logging → opens `Store` → constructs the discord.py client with `intents.message_content = True` → on `on_ready`, runs `rebuild_mappings()` and logs how many mappings were recovered → holds the bot open. No Instagram anything yet.

- [x] **Step 7: Manual end-to-end check**

```bash
uv run python -m igdc.main
```
Then in a Python REPL against the running bot, or via a temporary `--selftest` flag on `main.py`, create a thread from a hardcoded `ThreadSnapshot` and post one message.

- [x] **Step 8: Commit**

```bash
git add -A && git commit -m "feat: discord bot, thread management, and rebuild-from-discord"
```

**Verification (must pass before ticking §6):**

```bash
uv run pytest -v
```
Then, live, and this is the section's real test:
1. Run `main.py --selftest` — a thread appears in `#instagram` named after the fixture person, with a message posted under that person's name.
2. `rm igdc.sqlite3` — **delete the database.**
3. Restart. The log must report `rebuilt N mappings from discord`, and `sqlite3 igdc.sqlite3 "select * from mapping"` must show the thread again.

Paste the log line and the sqlite output into the session report. If the rebuild does not work, the storage design has failed and §7 must not start.

---

## Section 7: Inbound text pipeline

**Prereqs:** §2, §3, §5, §6. **Live IG:** **yes.** This is the milestone section — after it, Instagram DMs appear in Discord.

**Goal:** Poll the inbox, diff it, and forward new text messages into the right Discord threads, exactly once, in order, including messages the user sent from their phone.

**Files:**
- Create: `igdc/core/router.py`, `igdc/ig/poller.py`, `tests/test_router.py`, `tests/test_poller.py`
- Modify: `igdc/main.py`

**Interfaces:**
- Consumes: `IGClient`, `DiscordInbox`, `Store`, `AdaptiveSchedule`.
- Produces: `Router(store, inbox, ig, me_id)` with `should_forward(msg) -> bool` and `async handle_thread(snap) -> int` (returns count forwarded); `Poller(ig, router, schedule, on_error)` with `async tick() -> int` and `async run()`.

- [x] **Step 1: Write the failing router test**

```python
# tests/test_router.py
from datetime import datetime, timedelta, timezone
import pytest
from igdc.core.models import Message
from igdc.core.router import Router
from igdc.core.store import Store
from igdc.ig.fake import FakeIGClient
from tests.test_inbox import FakeGateway          # reuse the §6 fake
from igdc.dc.inbox import DiscordInbox

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

@pytest.fixture
def router(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3")
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    return Router(store=store, inbox=DiscordInbox(FakeGateway(), store), ig=ig, me_id="100")

def test_unseen_message_is_forwarded(router):
    assert router.should_forward(Message("new1", "t1", "200", TS, text="hi")) is True

def test_already_seen_message_is_not_forwarded_twice(router):
    router.store.mark_seen("m1")
    assert router.should_forward(Message("m1", "t1", "200", TS, text="hi")) is False

def test_message_we_sent_from_discord_is_not_echoed_back(router):
    router.store.mark_outbound("out1")
    assert router.should_forward(Message("out1", "t1", "100", TS, text="hi", is_from_me=True)) is False

def test_message_sent_from_the_phone_is_mirrored(router):
    msg = Message("phone1", "t1", "100", TS, text="sent from my phone", is_from_me=True)
    assert router.should_forward(msg) is True

def test_message_older_than_the_cursor_is_ignored(router):
    router.store.set_cursor("t1", TS)
    assert router.should_forward(Message("old", "t1", "200", TS - timedelta(minutes=5), text="x")) is False

@pytest.mark.asyncio
async def test_handle_thread_forwards_in_chronological_order(router):
    snap = router.ig.fetch_inbox()[1]                     # t1
    count = await router.handle_thread(snap)
    assert count == 2
    contents = [p[2] for p in router.inbox.gateway.posted]
    assert contents == ["hey are you around", "yeah whats up"]

@pytest.mark.asyncio
async def test_handle_thread_is_idempotent_across_polls(router):
    snap = router.ig.fetch_inbox()[1]
    await router.handle_thread(snap)
    assert await router.handle_thread(snap) == 0
```

- [x] **Step 2: Run it and confirm it fails**

Run: `uv run pytest tests/test_router.py -v` → `ModuleNotFoundError: igdc.core.router`

- [x] **Step 3: Implement `igdc/core/router.py`**

```python
class Router:
    def __init__(self, store, inbox, ig, me_id):
        self.store, self.inbox, self.ig, self.me_id = store, inbox, ig, me_id

    def should_forward(self, msg) -> bool:
        if self.store.is_outbound(msg.item_id):   # we sent it from Discord
            return False
        if self.store.has_seen(msg.item_id):
            return False
        cursor = self.store.get_cursor(msg.thread_id)
        if cursor is not None and msg.timestamp <= cursor:
            return False
        return True

    async def handle_thread(self, snap) -> int:
        thread_id = await self.inbox.ensure_thread(snap)
        messages = await asyncio.to_thread(self.ig.fetch_messages, snap.thread_id, 25)
        forwarded = 0
        for msg in sorted(messages, key=lambda m: m.timestamp):
            if not self.should_forward(msg):
                continue
            sender = snap.participant(msg.sender_id) or Participant(msg.sender_id, "unknown", "unknown")
            await self.inbox.post_message(thread_id, msg, sender)
            forwarded += 1
        return forwarded
```

Note: `post_message` is what calls `mark_seen` and `set_cursor` — dedupe state advances only after Discord has actually accepted the message, so a crash mid-post re-forwards rather than loses.

- [x] **Step 4: Run the tests and confirm they pass** → 7 passed

- [x] **Step 5: Write the failing poller test**

```python
# tests/test_poller.py
import pytest
from igdc.ig.poller import Poller

class FakeRouter:
    def __init__(self): self.handled = []
    async def handle_thread(self, snap):
        self.handled.append(snap.thread_id); return 1

@pytest.mark.asyncio
async def test_tick_only_handles_threads_whose_activity_advanced(tmp_path):
    from igdc.ig.fake import FakeIGClient
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    router = FakeRouter()
    poller = Poller(ig=ig, router=router)
    assert await poller.tick() == 2            # first tick sees both threads
    router.handled.clear()
    assert await poller.tick() == 0            # nothing changed
    ig.send_text("t1", "new message")          # activity on t1 only
    await poller.tick()
    assert router.handled == ["t1"]

@pytest.mark.asyncio
async def test_errors_in_one_thread_do_not_abort_the_tick():
    from igdc.ig.fake import FakeIGClient
    class Boom(FakeRouter):
        async def handle_thread(self, snap):
            if snap.thread_id == "t2": raise RuntimeError("boom")
            self.handled.append(snap.thread_id); return 1
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    poller = Poller(ig=ig, router=Boom())
    await poller.tick()
    assert poller.router.handled == ["t1"]
```

- [x] **Step 6: Implement `igdc/ig/poller.py`**

`Poller` keeps `self._last_activity: dict[str, datetime]`. `tick()` fetches the inbox, compares each snapshot's `last_activity` against the remembered value, calls `router.handle_thread` for advanced threads, records the new value **after** a successful handle, catches and logs per-thread exceptions, and returns the number of threads handled. `run()` loops `tick()` with `AdaptiveSchedule` delays (wired properly in §15).

- [x] **Step 7: Run the tests and confirm they pass** → 2 passed

- [x] **Step 8: Wire it into `igdc/main.py`**

On `on_ready`: rebuild mappings from Discord, seed cursors via `recover_cursor` for any thread with no cached cursor, construct the real `InstagrapiClient`, `Router`, `Poller`, and start `poller.run()` as a background task.

- [x] **Step 9: Commit**

```bash
git add -A && git commit -m "feat: inbound text pipeline — poller, router, dedupe"
```

**Verification (must pass before ticking §7) — this is the milestone gate:**

```bash
uv run pytest -v
uv run python -m igdc.main      # leave it running
```
1. From another Instagram account, send a text DM. It appears in `#instagram` in a thread named after the sender, posted under their name and avatar, within ~15s.
2. Send a second one — it lands in the **same** thread.
3. Reply from the Instagram phone app — the reply mirrors into the thread under your own handle.
4. Send a message in a group chat — a group thread appears, per-sender names correct.
5. Stop the bot, send two more DMs, restart — both arrive, and **nothing already forwarded is duplicated.**
6. `rm igdc.sqlite3`, restart, send one more DM — it lands in the existing thread, and earlier messages are **not** re-posted.
7. Check the phone: unread badges still present. **No conversation has been marked seen.**

All seven must pass. Paste the outcome of each into the session report.

---

## Section 8: Backfill on thread creation

**Prereqs:** §7. **Live IG:** yes.

**Goal:** A newly created Discord thread opens with the last ~25 messages as compact context, so the conversation is not decapitated.

**Files:** Modify `igdc/dc/inbox.py`, `igdc/core/router.py`; create `tests/test_backfill.py`.

**Interfaces:**
- Produces: `DiscordInbox.post_backfill(discord_thread_id: int, messages: list[Message], snap: ThreadSnapshot) -> None`; `format_backfill(messages, snap) -> list[str]` (pure, in `igdc/dc/inbox.py`).

- [x] **Step 1: Write the failing formatter test**

```python
# tests/test_backfill.py
from datetime import datetime, timezone
from igdc.core.models import Message, Participant, ThreadSnapshot
from igdc.dc.inbox import format_backfill

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)
SNAP = ThreadSnapshot("t1", "Sarah", False,
    (Participant("100", "me", "Me"), Participant("200", "sarah_k", "Sarah Kaur")), TS)

def test_backfill_is_quoted_with_speaker_labels():
    msgs = [Message("m1", "t1", "200", TS, text="hey"),
            Message("m2", "t1", "100", TS, text="hi", is_from_me=True)]
    body = "\n".join(format_backfill(msgs, SNAP))
    assert "> **sarah_k:** hey" in body
    assert "> **you:** hi" in body

def test_backfill_marks_attachments_without_downloading_them():
    from igdc.core.models import Attachment
    msgs = [Message("m1", "t1", "200", TS, text=None,
                    attachments=(Attachment("photo", "https://cdn/x.jpg", "x.jpg"),))]
    assert "[photo]" in "\n".join(format_backfill(msgs, SNAP))

def test_backfill_splits_into_chunks_under_the_discord_limit():
    msgs = [Message(f"m{i}", "t1", "200", TS, text="x" * 300) for i in range(25)]
    chunks = format_backfill(msgs, SNAP)
    assert len(chunks) > 1
    assert all(len(c) <= 1900 for c in chunks)

def test_empty_history_produces_no_chunks():
    assert format_backfill([], SNAP) == []
```

- [x] **Step 2: Run it and confirm it fails** → `ImportError: cannot import name 'format_backfill'`

- [x] **Step 3: Implement `format_backfill`**

Header line `*— earlier messages —*`, then one `> **name:** text` line per message oldest-first, `you` for own messages, `[photo]`/`[video]`/`[voice note]`/`[shared post]` in place of missing text. Accumulate into chunks of ≤1900 characters.

- [x] **Step 4: Implement `post_backfill` and call it from `ensure_thread`**

`post_backfill` posts each chunk through the gateway **as the bot, not as a person's webhook identity** (context is narration, not speech), with no `igm:` marker — backfilled messages must not be treated as forwarded, or the cursor would jump past unforwarded messages.

In `Router.handle_thread`, when `ensure_thread` reports that it just created the thread, fetch `cfg.backfill_messages` messages, post the backfill, then `store.set_cursor(thread_id, newest.timestamp)` and `mark_seen` each backfilled id — so the live loop resumes cleanly from the end of the backfill without re-posting it.

Change `ensure_thread` to return `tuple[int, bool]` (`thread_id`, `created`) and update §6's callers and tests accordingly. **Record this signature change in the tracker's Notes cell — §9–§13 read this plan expecting it.**

- [x] **Step 5: Run all tests** → green

- [x] **Step 6: Commit** — `git commit -m "feat: backfill recent history when a thread is created"`

**Verification (must pass before ticking §8):**

```bash
uv run pytest -v
```
Live: have someone with an existing conversation (one you have *not* yet got a Discord thread for) send a DM. The new thread must open with quoted recent history, then the live message below it — and the live message must appear exactly once.

---

## Section 9: Inbound media

**Prereqs:** §7. **Live IG:** yes.

**Goal:** Photos, videos, voice notes and shared posts arrive as real Discord attachments or embeds.

**Files:** Create `igdc/dc/media.py`, `tests/test_media.py`; modify `igdc/dc/inbox.py`, `igdc/ig/client.py`.

**Interfaces:**
- Produces: `download_for_discord(ig, attachment, cache_dir, limit_bytes) -> MediaResult`, where `MediaResult` is a frozen dataclass `(path: Path | None, fallback_text: str | None)`. Exactly one of the two is set.

- [x] **Step 1: Write the failing media test**

```python
# tests/test_media.py
from pathlib import Path
from igdc.core.models import Attachment
from igdc.dc.media import download_for_discord
from igdc.ig.fake import FakeIGClient

IG = FakeIGClient({"me_id": "1", "threads": []})

def test_small_photo_is_downloaded_for_upload(tmp_path):
    result = download_for_discord(IG, Attachment("photo", "https://cdn/x.jpg", "x.jpg"),
                                  tmp_path, limit_bytes=1_000_000)
    assert result.path and result.path.exists()
    assert result.fallback_text is None

def test_oversized_media_falls_back_to_a_link_with_an_expiry_warning(tmp_path):
    result = download_for_discord(IG, Attachment("video", "https://cdn/big.mp4", "big.mp4"),
                                  tmp_path, limit_bytes=1)
    assert result.path is None
    assert "https://cdn/big.mp4" in result.fallback_text
    assert "expire" in result.fallback_text.lower()

def test_shared_post_is_never_downloaded_only_linked(tmp_path):
    result = download_for_discord(IG, Attachment("share", "https://instagram.com/p/abc", "post",
                                                 caption="look at this"), tmp_path, limit_bytes=10**9)
    assert result.path is None
    assert "https://instagram.com/p/abc" in result.fallback_text
    assert IG.downloads == []

def test_attachment_with_no_url_degrades_gracefully(tmp_path):
    result = download_for_discord(IG, Attachment("other", None, "unknown"), tmp_path, limit_bytes=10**9)
    assert result.path is None and result.fallback_text
```

- [x] **Step 2: Run it and confirm it fails** → `ModuleNotFoundError: igdc.dc.media`

- [x] **Step 3: Implement `igdc/dc/media.py`**

`share` and url-less attachments short-circuit to text. Otherwise download to `cache_dir`, stat it, and if it exceeds `limit_bytes`, delete the file and return the link with the wording *"(Instagram's link will expire in a few hours)"*.

- [x] **Step 4: Wire into `post_message`**

Attachments become Discord `files=` on the webhook send; fallbacks are appended to the content. **Delete every cached file in a `finally:` block** — the no-local-archive constraint is not optional. Voice notes upload as `.m4a`.

- [x] **Step 5: Implement `InstagrapiClient.download`** using `httpx` with a timeout, streaming to disk.

- [x] **Step 6: Run all tests, then commit** — `git commit -m "feat: inbound media as discord attachments"`

**Verification (must pass before ticking §9):**

```bash
uv run pytest -v
ls media_cache/     # must be EMPTY after the live test below
```
Live: receive a photo, a video, a voice note, and a shared reel. All four render correctly; the cache directory is empty afterwards.

---

## Section 10: Reactions and unsends

**Prereqs:** §7. **Live IG:** yes.

**Goal:** A reaction on Instagram becomes a real Discord reaction on the matching message; an unsent message is struck through rather than vanishing.

**Files:** Create `tests/test_events.py`; modify `igdc/ig/client.py`, `igdc/ig/poller.py`, `igdc/dc/inbox.py`.

**Interfaces:**
- Produces: `IGClient.fetch_events(thread_id, since) -> list[ReactionEvent | UnsendEvent]`; `DiscordInbox.apply_reaction(discord_thread_id, item_id, emoji) -> bool`; `DiscordInbox.mark_unsent(discord_thread_id, item_id) -> bool`. Both return `False` when the target message cannot be located.

- [x] **Step 1: Write the failing event test**

```python
# tests/test_events.py
import pytest
from igdc.core.store import Store
from igdc.dc.inbox import DiscordInbox
from tests.test_inbox import FakeGateway

@pytest.mark.asyncio
async def test_reaction_is_applied_to_the_mapped_discord_message(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    inbox = DiscordInbox(FakeGateway(), store)
    assert await inbox.apply_reaction(500, "m1", "❤️") is True
    assert inbox.gateway.reactions == [(500, 777, "❤️")]

@pytest.mark.asyncio
async def test_reaction_on_an_unknown_message_is_reported_not_raised(tmp_path):
    inbox = DiscordInbox(FakeGateway(), Store.open(tmp_path / "t.sqlite3"))
    assert await inbox.apply_reaction(500, "unknown", "❤️") is False

@pytest.mark.asyncio
async def test_unsend_strikes_through_instead_of_deleting(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    gateway = FakeGateway(); gateway.contents[777] = "secret plan"
    inbox = DiscordInbox(gateway, store)
    assert await inbox.mark_unsent(500, "m1") is True
    assert gateway.contents[777] == "~~secret plan~~ *(unsent)*"
    assert 777 not in gateway.deleted

@pytest.mark.asyncio
async def test_unsupported_emoji_falls_back_to_a_note(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_message_ref("m1", 777)
    gateway = FakeGateway(); gateway.reject_emoji = {"🫥"}
    inbox = DiscordInbox(gateway, store)
    assert await inbox.apply_reaction(500, "m1", "🫥") is True
    assert "reacted 🫥" in gateway.posted[-1][2]
```

Extend `FakeGateway` in `tests/test_inbox.py` with `reactions`, `contents`, `deleted`, `reject_emoji`, `add_reaction()`, `edit_message()`.

- [x] **Step 2: Run it and confirm it fails**

- [x] **Step 3: Implement `apply_reaction` / `mark_unsent`**

Look up `store.discord_message_for(item_id)`; if absent, scan the thread's recent history for the `igm:` marker (Discord as system of record) and cache the result; if still absent, return `False`. `apply_reaction` catches Discord's invalid-emoji error and posts an italic `*sarah_k reacted 🫥*` line instead. `mark_unsent` edits, never deletes.

- [x] **Step 4: Implement `fetch_events` and call it from the poller**

Instagram surfaces reactions in the thread item payload (`item.reactions.likes` / emoji reactions) and unsends as items disappearing from a re-fetch. Implement `fetch_events` by comparing the freshly fetched window of messages against `store` state: an `item_id` that was seen but is now missing from a window that still contains its neighbours is an unsend; a reaction present on an item whose recorded reaction set differs is a reaction event. Store the reaction fingerprint in a new `reactions(item_id, fingerprint)` table in `Store` — still no message text.

- [x] **Step 5: Run all tests, then commit** — `git commit -m "feat: mirror reactions and unsends"`

**Verification (must pass before ticking §10):**

```bash
uv run pytest -v
```
Live: have someone react ❤️ to a message — it appears as a Discord reaction on the right message. Have them unsend a message — the Discord copy is struck through and annotated, not deleted.

---

## Section 11: Outbound text + echo suppression

**Prereqs:** §7. **Live IG:** **yes.** After this section the product is complete: read *and* reply.

**Goal:** Typing in a mapped Discord thread sends that message on Instagram, exactly once, with confirmation, and without the bot feeding itself.

**Files:** Create `igdc/dc/outbound.py`, `tests/test_outbound.py`; modify `igdc/dc/bot.py`, `igdc/main.py`.

**Interfaces:**
- Consumes: `Store`, `IGClient`, `SendCap`.
- Produces: `OutboundHandler(store, ig, send_cap, owner_user_id)` with `async handle(message: DiscordMessageLike) -> SendOutcome`, where `SendOutcome` is `("ignored" | "sent" | "refused" | "failed", detail: str)`.

- [ ] **Step 1: Write the failing outbound test**

```python
# tests/test_outbound.py
import pytest
from igdc.core.store import Store
from igdc.dc.outbound import OutboundHandler
from igdc.ig.fake import FakeIGClient
from igdc.core.pacing import SendCap

class Msg:
    def __init__(self, content="hi", author_id=42, thread_id=500, is_bot=False, webhook_id=None):
        self.content, self.author_id, self.thread_id = content, author_id, thread_id
        self.is_bot, self.webhook_id, self.attachments = is_bot, webhook_id, []
        self.reactions = []
    async def add_reaction(self, emoji): self.reactions.append(emoji)

@pytest.fixture
def handler(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_mapping("t1", 500)
    ig = FakeIGClient.from_file("tests/fixtures/inbox.json")
    return OutboundHandler(store=store, ig=ig, send_cap=SendCap(), owner_user_id=42)

@pytest.mark.asyncio
async def test_owner_message_in_a_mapped_thread_is_sent(handler):
    msg = Msg("on my way")
    assert (await handler.handle(msg)).status == "sent"
    assert handler.ig.sent == [("t1", "on my way")]
    assert msg.reactions == ["✅"]

@pytest.mark.asyncio
async def test_messages_from_anyone_else_are_ignored(handler):
    assert (await handler.handle(Msg(author_id=999))).status == "ignored"
    assert handler.ig.sent == []

@pytest.mark.asyncio
async def test_bot_and_webhook_messages_are_ignored_to_prevent_a_loop(handler):
    assert (await handler.handle(Msg(is_bot=True))).status == "ignored"
    assert (await handler.handle(Msg(webhook_id=123))).status == "ignored"
    assert handler.ig.sent == []

@pytest.mark.asyncio
async def test_messages_in_unmapped_channels_are_ignored(handler):
    assert (await handler.handle(Msg(thread_id=999))).status == "ignored"

@pytest.mark.asyncio
async def test_sent_message_is_marked_outbound_so_the_poller_does_not_echo_it(handler):
    await handler.handle(Msg("hello"))
    sent_id = handler.ig.fetch_messages("t1")[-1].item_id
    assert handler.store.is_outbound(sent_id) is True

@pytest.mark.asyncio
async def test_send_cap_refuses_loudly_rather_than_dropping(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_mapping("t1", 500)
    h = OutboundHandler(store=store, ig=FakeIGClient.from_file("tests/fixtures/inbox.json"),
                        send_cap=SendCap(per_hour=0), owner_user_id=42)
    outcome = await h.handle(Msg("hi"))
    assert outcome.status == "refused" and "cap" in outcome.detail.lower()

@pytest.mark.asyncio
async def test_failure_marks_the_message_and_reports_why(handler, monkeypatch):
    def boom(*a, **k): raise RuntimeError("instagram said no")
    monkeypatch.setattr(handler.ig, "send_text", boom)
    msg = Msg("hi")
    outcome = await handler.handle(msg)
    assert outcome.status == "failed" and "instagram said no" in outcome.detail
    assert msg.reactions == ["❌"]
```

- [ ] **Step 2: Run it and confirm it fails** → `ModuleNotFoundError: igdc.dc.outbound`

- [ ] **Step 3: Implement `igdc/dc/outbound.py`**

Guard order matters and must be exactly this: bot/webhook → not owner → thread not mapped → empty content with no attachments → send cap → send. `store.mark_outbound(item_id)` runs **immediately** on the returned id, before any await that could yield to the poller. React ✅ on success, ❌ plus an in-thread reply on failure or refusal.

- [ ] **Step 4: Register the handler** on `on_message` in `bot.py`, and confirm `intents.message_content` is enabled.

- [ ] **Step 5: Run all tests, then commit** — `git commit -m "feat: reply to instagram from discord"`

**Verification (must pass before ticking §11) — the second milestone gate:**

```bash
uv run pytest -v
uv run python -m igdc.main
```
1. Type in a conversation thread → the message arrives on the other account's Instagram, and your Discord message gets ✅.
2. **It does not appear a second time in the Discord thread** when the next poll runs. Watch for 60 seconds to be sure.
3. Type in `#instagram` itself (not a thread) → nothing is sent.
4. Have someone else in the server type in a thread (or simulate by changing `OWNER_USER_ID`) → nothing is sent.
5. Reply, then reply again from the phone → both appear once each, in order.

---

## Section 12: Outbound media

**Prereqs:** §11. **Live IG:** yes.

**Goal:** Dropping an image or video in a Discord thread sends it as an Instagram DM attachment.

**Files:** Modify `igdc/dc/outbound.py`, `igdc/dc/media.py`, `igdc/ig/client.py`; create `tests/test_outbound_media.py`.

**Interfaces:**
- Produces: `fetch_discord_attachment(attachment, cache_dir) -> Path`; `OutboundHandler` gains attachment handling inside `handle`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_outbound_media.py
import pytest
from igdc.core.store import Store
from igdc.core.pacing import SendCap
from igdc.dc.outbound import OutboundHandler
from igdc.ig.fake import FakeIGClient
from tests.test_outbound import Msg

class Att:
    def __init__(self, filename, size=1000):
        self.filename, self.size = filename, size
    async def save(self, path): open(path, "wb").write(b"x" * self.size)

@pytest.fixture
def handler(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3"); store.put_mapping("t1", 500)
    return OutboundHandler(store=store, ig=FakeIGClient.from_file("tests/fixtures/inbox.json"),
                           send_cap=SendCap(), owner_user_id=42, cache_dir=tmp_path)

@pytest.mark.asyncio
async def test_image_attachment_is_sent_as_a_photo(handler):
    msg = Msg(content=""); msg.attachments = [Att("cat.jpg")]
    assert (await handler.handle(msg)).status == "sent"
    assert handler.ig.sent_media and handler.ig.sent_media[0][0] == "t1"

@pytest.mark.asyncio
async def test_video_attachment_is_sent_as_a_video(handler):
    msg = Msg(content=""); msg.attachments = [Att("clip.mp4")]
    assert (await handler.handle(msg)).status == "sent"

@pytest.mark.asyncio
async def test_caption_is_sent_as_a_separate_message_after_the_media(handler):
    msg = Msg(content="look at this"); msg.attachments = [Att("cat.jpg")]
    await handler.handle(msg)
    assert handler.ig.sent[-1] == ("t1", "look at this")

@pytest.mark.asyncio
async def test_unsupported_file_type_is_refused_with_a_reason(handler):
    msg = Msg(content=""); msg.attachments = [Att("notes.pdf")]
    outcome = await handler.handle(msg)
    assert outcome.status == "refused" and "pdf" in outcome.detail.lower()

@pytest.mark.asyncio
async def test_temp_file_is_deleted_after_sending(handler, tmp_path):
    msg = Msg(content=""); msg.attachments = [Att("cat.jpg")]
    await handler.handle(msg)
    assert list(tmp_path.glob("*.jpg")) == []
```

- [ ] **Step 2: Run it and confirm it fails**

- [ ] **Step 3: Implement.** Extension allowlist: `.jpg/.jpeg/.png` → `send_photo`, `.mp4/.mov` → `send_video`, everything else refused by name. Media first, then any text as a second message. Cleanup in `finally`. Every sent id goes through `store.mark_outbound`.

- [ ] **Step 4: Run all tests, then commit** — `git commit -m "feat: send discord attachments as instagram media"`

**Verification (must pass before ticking §12):**

```bash
uv run pytest -v
ls media_cache/    # empty
```
Live: send a photo and a photo-with-caption from Discord; both arrive on Instagram correctly. Send a PDF; Discord shows a refusal explaining why. Confirm no echo back into the thread.

---

## Section 13: `/dm` command + caps

**Prereqs:** §11. **Live IG:** **yes — highest-risk section in the plan.**

**Goal:** Start a new conversation from Discord, with deliberate friction.

**Read before starting:** spec §7. Cold-DMing from automation is the most ban-prone action available. The confirmation step and the daily cap are the feature, not decoration.

**Files:** Create `igdc/dc/control.py`, `tests/test_control.py`; modify `igdc/main.py`.

**Interfaces:**
- Produces: `async resolve_dm_target(ig, username) -> ThreadSnapshot`; `async execute_dm(ig, store, router, send_cap, username, text) -> SendOutcome`. The Discord slash-command and button wiring lives in `control.py` and is not unit-tested; the two functions above carry all the logic and are.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_control.py
import pytest
from igdc.core.pacing import SendCap
from igdc.core.store import Store
from igdc.dc.control import execute_dm
from igdc.ig.fake import FakeIGClient

@pytest.fixture
def ig(): return FakeIGClient.from_file("tests/fixtures/inbox.json")

@pytest.mark.asyncio
async def test_dm_to_a_known_user_sends(tmp_path, ig):
    outcome = await execute_dm(ig, Store.open(tmp_path / "t.sqlite3"), None,
                               SendCap(new_convos_per_day=3), "sarah_k", "hey")
    assert outcome.status == "sent"
    assert ig.sent[-1][1] == "hey"

@pytest.mark.asyncio
async def test_unknown_username_is_refused_clearly(tmp_path, ig):
    outcome = await execute_dm(ig, Store.open(tmp_path / "t.sqlite3"), None,
                               SendCap(), "does_not_exist", "hey")
    assert outcome.status == "refused" and "does_not_exist" in outcome.detail

@pytest.mark.asyncio
async def test_daily_new_conversation_cap_is_enforced(tmp_path, ig):
    cap = SendCap(new_convos_per_day=1)
    store = Store.open(tmp_path / "t.sqlite3")
    await execute_dm(ig, store, None, cap, "sarah_k", "one")
    outcome = await execute_dm(ig, store, None, cap, "raj", "two")
    assert outcome.status == "refused" and "day" in outcome.detail.lower()

@pytest.mark.asyncio
async def test_new_conversation_id_is_marked_outbound(tmp_path, ig):
    store = Store.open(tmp_path / "t.sqlite3")
    await execute_dm(ig, store, None, SendCap(), "sarah_k", "hey")
    assert store.is_outbound(ig.fetch_messages("t1")[-1].item_id) is True
```

- [ ] **Step 2: Run it and confirm it fails**

- [ ] **Step 3: Implement `execute_dm`** — resolve username → user id (refuse by name if unknown) → `thread_with_users` → check `allow_new_convo()` **before** sending → send → `mark_outbound` → `record_new_convo()`.

- [ ] **Step 4: Implement the slash command** in `control.py`: `/dm username:<str> message:<str>`, owner-only (reject other users), replying with an ephemeral confirmation containing a **Send** and **Cancel** button and the text *"Cold-DMing from automation is the most ban-prone action available. Send anyway?"* Only the button click calls `execute_dm`.

- [ ] **Step 5: Run all tests, then commit** — `git commit -m "feat: /dm command with confirmation and daily cap"`

**Verification (must pass before ticking §13):**

```bash
uv run pytest -v
```
Live: run `/dm` to an account you already talk to (never a stranger, for this test). The confirmation appears; cancelling sends nothing; confirming delivers, creates the Discord thread, and does not echo. Run it again past the daily cap and confirm the refusal.

---

## Section 14: Challenge handling, pause/resume, control channel

**Prereqs:** §4, §6. **Live IG:** yes (the pause path is testable without provoking a real challenge).

**Goal:** When Instagram objects, the bridge stops immediately, tells you in `#ig-control`, and lets you finish the challenge by pasting a code into Discord.

**Files:** Create `igdc/ig/challenge.py`, `tests/test_challenge.py`; modify `igdc/ig/poller.py`, `igdc/dc/control.py`, `igdc/main.py`.

**Interfaces:**
- Produces: `BridgeState` enum (`RUNNING`, `PAUSED_MANUAL`, `PAUSED_CHALLENGE`, `PAUSED_RATE_LIMIT`); `ChallengeManager(on_notify)` with `async on_error(exc) -> BridgeState`, `async submit_code(code) -> bool`, `pause(reason)`, `resume()`, `state` property.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_challenge.py
import pytest
from igdc.ig.challenge import ChallengeManager, BridgeState
from igdc.ig.client import IGChallenge, IGRateLimited, IGError

@pytest.fixture
def mgr():
    notices = []
    m = ChallengeManager(on_notify=lambda text: notices.append(text))
    m.notices = notices
    return m

@pytest.mark.asyncio
async def test_challenge_pauses_and_alerts(mgr):
    assert await mgr.on_error(IGChallenge("code required")) is BridgeState.PAUSED_CHALLENGE
    assert any("code" in n.lower() for n in mgr.notices)

@pytest.mark.asyncio
async def test_rate_limit_pauses_without_retrying(mgr):
    assert await mgr.on_error(IGRateLimited("please wait")) is BridgeState.PAUSED_RATE_LIMIT

@pytest.mark.asyncio
async def test_ordinary_errors_do_not_pause_the_bridge(mgr):
    assert await mgr.on_error(IGError("transient")) is BridgeState.RUNNING

@pytest.mark.asyncio
async def test_code_is_only_accepted_while_a_challenge_is_open(mgr):
    assert await mgr.submit_code("123456") is False
    await mgr.on_error(IGChallenge("code required"))
    mgr.resolver = lambda code: True
    assert await mgr.submit_code("123456") is True
    assert mgr.state is BridgeState.RUNNING

@pytest.mark.asyncio
async def test_manual_pause_survives_a_resolved_challenge(mgr):
    mgr.pause("manual")
    await mgr.on_error(IGChallenge("x"))
    mgr.resolver = lambda code: True
    await mgr.submit_code("1")
    assert mgr.state is BridgeState.PAUSED_MANUAL
```

- [ ] **Step 2: Run it and confirm it fails**

- [ ] **Step 3: Implement `ChallengeManager`** — no timers, no auto-retry; state transitions only. A 10-minute challenge timeout leaves the state paused pending `/resume`.

- [ ] **Step 4: Wire it in**
- `Poller.tick()` wraps each Instagram call; on `IGChallenge`/`IGRateLimited` it calls `challenge.on_error(exc)` and **stops polling** while state is not `RUNNING`.
- `control.py` gains `/status` (state, last poll, next poll, mappings count, error counts), `/pause`, `/resume`, and an `on_message` listener on `#ig-control` that treats a bare 6-digit message from the owner as a challenge code.
- All state transitions post to `#ig-control`.

- [ ] **Step 5: Run all tests, then commit** — `git commit -m "feat: challenge handling, pause/resume, control channel"`

**Verification (must pass before ticking §14):**

```bash
uv run pytest -v
```
Live: `/pause` → `#ig-control` reports paused and no polling happens (confirm in the log); send yourself a DM and check nothing forwards; `/resume` → the backlog arrives. `/status` returns a coherent report. Simulate a challenge by temporarily raising `IGChallenge` in `tick()` and confirm the alert and the halt.

---

## Section 15: Adaptive pacing, catch-up caps, and running it for real

**Prereqs:** §7, §14. **Live IG:** yes.

**Goal:** The poll loop actually uses the adaptive schedule, restarts do not flood, and the bridge runs unattended on the Mac.

**Files:** Modify `igdc/ig/poller.py`, `igdc/core/router.py`, `igdc/main.py`; create `ops/com.igdc.bridge.plist`, `tests/test_catchup.py`, `README.md`.

- [ ] **Step 1: Write the failing catch-up test**

```python
# tests/test_catchup.py
from datetime import datetime, timedelta, timezone
import pytest
from igdc.core.router import summarise_skipped

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

def test_under_the_cap_nothing_is_skipped():
    msgs = list(range(10))
    keep, note = summarise_skipped(msgs, cap=50)
    assert keep == msgs and note is None

def test_over_the_cap_keeps_the_newest_and_explains_the_gap():
    msgs = list(range(120))
    keep, note = summarise_skipped(msgs, cap=50)
    assert keep == msgs[-50:]
    assert "70 older messages skipped" in note
    assert "instagram" in note.lower()
```

- [ ] **Step 2: Implement `summarise_skipped`** in `router.py` and apply it in `handle_thread` before forwarding.

- [ ] **Step 3: Wire `AdaptiveSchedule` into `Poller.run()`**

```python
async def run(self):
    while True:
        if self.state is not BridgeState.RUNNING:
            await asyncio.sleep(5); continue
        handled = await self.tick()
        if handled:
            self._last_activity = time.monotonic()
        await asyncio.sleep(self._schedule.next_delay(time.monotonic(), self._last_activity))
```

- [ ] **Step 4: Add a startup catch-up note.** On boot, if any thread's cursor is more than an hour old, log it and post one line to `#ig-control` naming how many threads are being caught up.

- [ ] **Step 5: Write `ops/com.igdc.bridge.plist`** — a launchd agent with `RunAtLoad`, `KeepAlive` with `SuccessfulExit=false`, `WorkingDirectory` set to the repo, `ProgramArguments` of `uv run python -m igdc.main`, and stdout/stderr into `logs/`. Install with `launchctl load -w ~/Library/LaunchAgents/com.igdc.bridge.plist`.

- [ ] **Step 6: Write `README.md`** — one-time setup (Discord app, intents, invite scopes, channels, `.env`, `uv run python -m igdc.ig.session login`), how to run, how to read `/status`, what to do when challenged, and how to stop it (`launchctl unload`, or `/pause` for a soft stop).

- [ ] **Step 7: Run all tests, then commit** — `git commit -m "feat: adaptive polling, catch-up caps, launchd agent, docs"`

**Verification (must pass before ticking §15):**

```bash
uv run pytest -v
grep -n "sleep(" igdc/ig/poller.py     # every sleep is schedule-derived; no bare constants
```
Live, over a full day:
1. Watch the log during a conversation — intervals sit in the 8–12s band and vary.
2. Leave it idle 20 minutes — intervals move into the 90–150s band and still vary.
3. Stop the bridge for an hour, receive several messages, restart — everything arrives, nothing duplicates, and any over-cap thread shows the skip note.
4. `launchctl load` it, reboot the Mac, and confirm it comes back up on its own.

---

## Plan self-review

Checked against the spec on 2026-08-23:

- **Spec coverage.** Every spec section maps to a section here: §2 constraints → Global Constraints; §4 architecture → File Structure and §0–§6; §5 Discord-as-record → §6; §6 inbound → §7–§10; §7 outbound → §11–§13; §8 auth/challenge → §4, §14; §9 pacing → §3, §15; §10 config → §0; §11 observability → §14; §12 testing → the fakes in §5 and §6, used by every later section.
- **Out-of-scope items** from the spec appear in no task, deliberately.
- **Type consistency.** `IGClient` (§5) is the only Instagram surface used by §7–§13. `DiscordInbox.ensure_thread` changes signature in §8 from `int` to `tuple[int, bool]`; this is called out in §8's Step 4 with an instruction to record it in the tracker, because §9–§13 read the plan expecting the change.
- **Known ordering hazard.** `FakeGateway` is defined in `tests/test_inbox.py` (§6) and imported by §7 and §10. If §6's tests are restructured, that import must be preserved or the fake moved to `tests/fakes.py` — record the move in the tracker if it happens.

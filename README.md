# threadline

[![license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)
[![tests](https://img.shields.io/badge/tests-145%20passing-brightgreen)](tests/)
[![platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey)](#requirements)
[![privacy gate](https://img.shields.io/badge/privacy%20gate-passing-brightgreen)](ops/audit-privacy.sh)
[![Instagram ToS](https://img.shields.io/badge/Instagram%20ToS-violates-red)](#%EF%B8%8F-read-this-before-you-start)

**Read your Instagram DMs in Discord, and reply from there.**

threadline runs on your own machine, logs into *your* Instagram account, and
mirrors every direct message into a private Discord server — one Discord thread
per Instagram conversation. Type a reply in the thread and it goes out as an
Instagram DM.

```
┌──────────────┐        poll (jittered)        ┌───────────────┐
│  Instagram   │ ────────────────────────────► │               │
│   DM inbox   │ ◄──────────────────────────── │   threadline  │
└──────────────┘         send reply            │  (one python  │
                                               │   process)    │
┌──────────────┐        webhook post           │               │
│   Discord    │ ◄──────────────────────────── │               │
│ #instagram   │ ────────────────────────────► │               │
└──────────────┘      you type a reply         └───────────────┘
```

It is deliberately conservative. Instagram's private API is not a supported
integration, and the fastest way to lose an account is to look like a bot. Every
delay is jittered, every Instagram call is serialised behind a single lock, and
**nothing is ever marked as seen** — your phone's unread badges keep working, so
you can still reply from Instagram itself.

---

## ⚠️ Read this before you start

| | |
|---|---|
| **This violates Instagram's Terms of Use.** | It drives Instagram's private mobile API through [`instagrapi`](https://github.com/subzeroid/instagrapi). Meta can disable your account for it. There is no appeal process you can rely on. |
| **Use a personal account you can afford to lose.** | Never a business account, never one tied to income, never someone else's. |
| **You are mirroring other people's private messages.** | Your Discord server holds conversations the other party never agreed to put there. Keep the server private, keep it to yourself, and think about whether you should be doing this at all. |
| **Local only.** | It is built to run on one machine you control. Do not host it, do not run it for anyone but yourself, do not add a web UI. |
| **No warranty.** | MIT licensed. If your account gets restricted, that is the risk you took. |

If any of that is a problem, stop here.

---

## Contents

1. [What it does](#what-it-does)
2. [Requirements](#requirements)
3. [Setup](#setup) — the full walkthrough, ~20 minutes
4. [Running it](#running-it)
5. [Using it day to day](#using-it-day-to-day)
6. [Configuration](#configuration)
7. [How it works](#how-it-works)
8. [Turning it off](#turning-it-off)
9. [When Instagram objects](#when-instagram-objects)
10. [Troubleshooting](#troubleshooting)
11. [Development](#development)
12. [Project status](#project-status)

---

## What it does

**Reading.** Each Instagram conversation becomes a Discord thread in
`#instagram`. The most recently active conversations show in your sidebar,
newest first, and the list re-sorts itself on every poll. Quieter threads are
*archived*, not deleted — they still receive messages, and a new message pulls
one back into the sidebar automatically. A brand-new thread opens with recent
history as quoted context, so you never start mid-conversation.

**Replying.** Type in the thread. ✅ means Instagram accepted it; ❌ comes with
the reason. Drag in a `.jpg`, `.png`, `.mp4` or `.mov` to send media.

**What renders, and how:**

| Instagram sends | You see in Discord |
|---|---|
| Text | the text |
| Photo / video | the file, uploaded to Discord |
| Voice note | the audio file, uploaded to Discord |
| GIF / sticker | uploaded as video |
| Shared reel or post | the clean permalink (Discord unfurls it) |
| Disappearing photo / video | the media |
| Reaction | the same emoji added to the mirrored message |
| Unsend | the message struck through, never deleted |
| Video call, reel mention, unavailable post | a one-line note saying what happened |
| Instagram's own bookkeeping (`action_log`) | dropped |
| A type Instagram invented last week | `*(unsupported: <type> — open Instagram)*` |

That last row is deliberate. A *named* gap is something you can report and fix;
an anonymous "unsupported message" tells nobody anything.

**Slash commands**, all owner-only, all replying privately:

| Command | What it does |
|---|---|
| `/status` | state, last poll, next poll, threads mapped, error count |
| `/pause` | stop all Instagram traffic; the process stays up |
| `/resume` | start again, and deliver the backlog |
| `/dm username:<handle> message:<text>` | open a brand-new conversation, behind a confirmation button and a daily cap |

---

## Requirements

- **macOS** — the code is portable, but the supplied autostart integration is
  launchd. On Linux, write a systemd unit; see [Running it](#running-it).
- **Python 3.11+**
- **[uv](https://docs.astral.sh/uv/)** — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- **An Instagram account** you are willing to risk, with 2FA details to hand.
- **A Discord account**, and permission to create a server (everyone has this).
- A machine that stays awake. The bridge polls; asleep means no mirroring.

---

## Setup

Roughly 20 minutes end to end. Do the steps in order — step 5 will refuse to run
if step 4 hasn't happened.

### 1. Clone and install

```bash
git clone https://github.com/<you>/threadline.git
cd threadline
uv sync
uv run pytest -q      # 145 tests, all should pass before you go further
```

If the tests fail here, stop and fix that first. Nothing downstream will work.

### 2. Create the Discord application

1. Go to <https://discord.com/developers/applications> → **New Application**.
   Name it whatever you like.
2. **Bot** in the sidebar → **Reset Token** → copy it. This is the value for
   `DISCORD_TOKEN`. **Treat it as a password** — anyone holding it controls the
   bot. If it ever leaks, come back here and reset it.
3. Still on **Bot**, scroll to *Privileged Gateway Intents* and enable
   **Message Content Intent**.

   > Without this the bot cannot read what you type, so your replies will
   > silently never send. This is the single most common setup mistake.

4. **OAuth2 → URL Generator**:
   - **Scopes:** `bot`, `applications.commands`
   - **Bot permissions:** Manage Webhooks · Send Messages · Create Public
     Threads · Send Messages in Threads · Read Message History · Add Reactions ·
     Manage Messages
5. Copy the generated URL, open it, and add the bot to your server.

### 3. Create the Discord server and channels

Make a **new, private server** — not one with other people in it. Inside it,
create two text channels:

| Channel | Purpose |
|---|---|
| `#instagram` | one thread per conversation — this is your inbox |
| `#ig-control` | status, pauses, alerts, challenge prompts |

Then turn on **Settings → Advanced → Developer Mode**. That gives you
right-click → **Copy ID**. You need four ids:

| Right-click on | Gives you |
|---|---|
| the server name | `DISCORD_GUILD_ID` |
| `#instagram` | `INBOX_CHANNEL_ID` |
| `#ig-control` | `CONTROL_CHANNEL_ID` |
| your own name in the member list | `OWNER_USER_ID` |

`OWNER_USER_ID` is a security control, not a convenience — it is the only
Discord account the bridge will accept messages from.

### 4. Fill in `.env`

```bash
cp .env.example .env
$EDITOR .env
```

At minimum set `DISCORD_TOKEN`, the four ids above, and `IG_USERNAME` (your
Instagram handle, no `@`). Everything else has a working default. Then check it
parses:

```bash
uv run python -m igdc.config
```

`.env` is gitignored. Keep it that way.

### 5. Log into Instagram

```bash
uv run python -m igdc.ig.session login
```

Type your password **at that prompt and nowhere else** — it is never written to
disk, never stored in `.env`, and the running bridge never sees it. If Instagram
asks for a 2FA or email code, answer it here.

This writes `session.json` (mode `600`, gitignored). Inside it is a **pinned
device fingerprint**, and it must never be regenerated: a brand-new device
fingerprint appearing on an established account looks exactly like a stolen
session, which is precisely the signal that gets accounts locked. Never delete
`session.json` to "start clean".

### 6. Smoke-test Discord, without touching Instagram

```bash
uv run python -m igdc.main --selftest
```

This creates one fixture thread with one fixture message in `#instagram` and
exits. It makes **zero** Instagram calls. If a thread appears, your token,
intents, permissions and channel ids are all correct.

Delete the test thread when you're satisfied.

### 7. First real run, in the foreground

```bash
uv run python -m igdc.main
```

Watch it. Your conversations should appear as threads. Send yourself a DM from
another account and confirm it arrives. Then — and this is the part people
skip — **check your phone**: the conversation must still show as unread. If
Instagram is marking things read, stop the bridge immediately; that is the one
constraint the whole design exists to protect.

`Ctrl-C` to stop.

### 8. Install the autostart agent (optional)

```bash
./ops/install-agent.sh
```

The script finds your `uv`, renders `ops/com.igdc.bridge.plist.template` with
this checkout's absolute path, writes it to `~/Library/LaunchAgents/`, and loads
it. From then on the bridge starts at login, respawns on crash, and keeps
running when you close your terminal.

Re-run the script if you move the project directory.

---

## Running it

### Under launchd (the normal way)

```bash
# Is it alive?
launchctl print gui/$(id -u)/com.igdc.bridge | grep -E 'state = |pid = '

# Watch what it's doing
tail -f logs/launchd.err.log

# Restart after a code change (launchd runs whatever is on disk)
launchctl kickstart -k gui/$(id -u)/com.igdc.bridge
```

> **Never run `uv run python -m igdc.main` by hand while the agent is loaded.**
> Two bridges polling the same account double-post every message *and* double
> the request rate Instagram sees — which is exactly the pattern that gets an
> account flagged. `launchctl bootout …` first, do your thing, install/bootstrap
> after.

### In the foreground

```bash
uv run python -m igdc.main                     # normal run
uv run python -m igdc.main --selftest          # post one fixture thread, no Instagram calls
uv run python -m igdc.main --migrate-markers   # rewrite old messages to the current marker format
```

### On Linux

Everything except `ops/` is portable. Replace the launchd agent with a systemd
user unit along these lines, then `systemctl --user enable --now threadline`:

```ini
[Unit]
Description=threadline Instagram-Discord bridge

[Service]
WorkingDirectory=%h/threadline
ExecStart=%h/.local/bin/uv run python -m igdc.main
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
```

`RestartSec=60` matters — do not let it respawn in a tight loop against
Instagram.

---

## Using it day to day

- **Read and reply in the thread.** Nothing else to learn.
- Text typed in `#instagram` itself, outside a thread, is ignored.
- Messages from anyone who isn't `OWNER_USER_ID` are ignored.
- Unsupported file types are refused **by name, before any API call is made**.
- `/pause` is the only off switch you can reach from your phone. Use it for
  "I don't want this reading my DMs for the next hour."
- `/dm` shows a **Send / Cancel** confirmation and is capped per day. Cold-DMing
  from automation is the most ban-prone thing this bridge can do; the friction is
  the feature, not an annoyance to route around.

---

## Configuration

Everything lives in `.env`. Restart after changing it
(`launchctl kickstart -k gui/$(id -u)/com.igdc.bridge`).

### Required

| Key | What it is |
|---|---|
| `DISCORD_TOKEN` | bot token — treat as a password |
| `DISCORD_GUILD_ID` | your server's id |
| `INBOX_CHANNEL_ID` | `#instagram` |
| `CONTROL_CHANNEL_ID` | `#ig-control` |
| `OWNER_USER_ID` | you — the only account allowed to send |
| `IG_USERNAME` | your Instagram handle, no `@` |

### Pacing — the knobs that protect your account

| Key | Default | What it does |
|---|---|---|
| `POLL_ACTIVE_MIN` / `_MAX` | 8 / 12 | seconds between polls while a conversation is busy |
| `POLL_IDLE_MIN` / `_MAX` | 90 / 150 | seconds between polls while quiet |
| `ACTIVE_WINDOW_SECONDS` | 300 | how long "busy" lasts after the last change |
| `MIN_CALL_GAP_SECONDS` | 1.2 | hard floor between any two Instagram calls |
| `SENDS_PER_HOUR` | 30 | outbound message cap |
| `NEW_CONVOS_PER_DAY` | 3 | `/dm` cap |

Every interval is jittered inside its range. **If Instagram ever gets unhappy,
raising `POLL_ACTIVE_MIN` and `POLL_IDLE_MIN` is the single best lever you have.**

### Behaviour

| Key | Default | What it does |
|---|---|---|
| `INBOX_THREAD_LIMIT` | 10 | how many conversations to mirror at all |
| `SIDEBAR_THREADS` | 5 | how many stay unarchived in the Discord sidebar |
| `BACKFILL_MESSAGES` | 25 | history posted when a thread is first created |
| `CATCHUP_CAP_PER_THREAD` | 50 | max messages forwarded per thread after downtime |
| `DISCORD_ATTACHMENT_LIMIT_MB` | 8 | above this, post a link instead of the file |
| `LOG_LEVEL` | `INFO` | |

### Paths

| Key | Default |
|---|---|
| `DB_PATH` | `./igdc.sqlite3` |
| `SESSION_PATH` | `./session.json` |
| `LOG_DIR` | `./logs` |
| `MEDIA_CACHE_DIR` | `./media_cache` |

---

## How it works

### One process, two worlds

`discord.py` owns the asyncio event loop. Every `instagrapi` call is pushed onto
a **single worker thread behind one lock**, so Instagram never sees two
concurrent requests from you. Nothing calls Instagram from the event loop, ever.

```
igdc/core/    transport-agnostic: models, store, router, pacing
igdc/ig/      Instagram side: session, client, poller, challenge (+ a fake client)
igdc/dc/      Discord side: bot, inbox, outbound, control, markers, media
tests/        mirrors the package
```

Instagram's data shapes stop at `igdc/ig/client.py`. Everything past that point
speaks the project's own models — which is why the Discord side has no idea
Instagram exists, and why the whole test suite runs against a fake client with
no network at all.

### Discord is the system of record

This is the load-bearing idea, and the one to understand before changing
anything.

`igdc.sqlite3` is a **throwaway cache**. It holds ids, timestamps and mappings —
never message text, never media. Delete it whenever you like:

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
rm igdc.sqlite3
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

On boot the entire cache rebuilds itself from Discord. It does that by reading
**markers** — `igt:` for a thread, `igm:` for a message — encoded as zero-width
characters hidden inside every message's own content. You can't see them, and
they survive a Discord round-trip byte-exact.

They used to ride in an embed footer, which put a grey `igm:111222…` block under
every single message. Discord's `suppress_embeds` flag looks like the fix and is
a trap: it strips the embed from the API payload too, so every marker would be
destroyed silently. If you have messages from before that change:

```bash
uv run python -m igdc.main --migrate-markers   # idempotent, safe to re-run
```

**Any change that would break "SQLite is reconstructible from Discord" is the
wrong change.**

### One webhook per person

Discord keys profile popouts by **webhook id**, not by the per-message username
override. With a single shared webhook, clicking anyone's avatar showed whichever
identity Discord had cached most recently. So each participant gets their own
webhook — up to 12 of Discord's 15-per-channel limit, with a shared fallback past
that.

Your own messages are labelled from your real profile, fetched once at boot,
because Instagram omits you from its own participant list.

> Discord accepts a username and avatar only when a message is **sent**, never on
> an edit. Messages posted before this existed are permanently stuck showing
> `@unknown`; relabelling them would mean delete-and-repost, which destroys
> chronology.

### Loop guards

Three checks stop the bridge from answering its own mirrored messages and feeding
itself forever:

1. ignore messages from bots,
2. ignore messages from webhooks,
3. ignore anyone who isn't `OWNER_USER_ID`.

All three are load-bearing. Anything sent from Discord is also recorded as
outbound the instant Instagram returns its id, so the next poll doesn't mirror it
straight back.

### What is never stored

- **No message text.** Not in SQLite, not on disk, anywhere.
- **No media archive.** Downloads go to a temp cache and are deleted in a
  `finally:` block.
- **No password.** Only the `session.json` token, mode `600`.
- **Shared posts are linked, never downloaded** — they're someone else's content
  and Discord previews the link anyway.

### What it will never do

**`direct_send_seen` is never called.** Not on a code path, not behind a flag.
Your unread badges are how you notice messages on your phone, and silently
clearing them is both the most user-hostile and the most detectable thing this
bridge could do.

---

## Turning it off

Four levels, mildest first.

**1 — Pause (seconds, reversible from your phone).** Type `/pause` in
`#ig-control`. The process stays up but stops talking to Instagram entirely.
`/resume` brings it back, with the backlog.

**2 — Stop the process (until your next login).**

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
```

Nothing is lost — on restart it rebuilds from Discord. It **will** start itself
again at your next login. To bring it back now:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

**3 — Stop it for good (survives reboots).**

```bash
launchctl disable gui/$(id -u)/com.igdc.bridge
launchctl bootout  gui/$(id -u)/com.igdc.bridge
```

`disable` is the part that sticks. To undo, you need **both** lines, in order:

```bash
launchctl enable    gui/$(id -u)/com.igdc.bridge
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

> launchd remembers `disable` state separately from the plist file. If you
> `bootstrap` and nothing happens, you almost certainly disabled it earlier. This
> is the single most confusing thing about launchd.

**4 — Remove it completely.**

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
rm ~/Library/LaunchAgents/com.igdc.bridge.plist
```

Your repo, Discord server and `session.json` are untouched. Reinstall any time
with `./ops/install-agent.sh`.

### Actually disconnecting from Instagram

Stopping the bridge stops the traffic, but your login stays on disk:

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
rm session.json
```

Then, on your phone: **Instagram → Settings → Accounts Centre → Password and
security → Where you're logged in**, and remove the session. That is the only
step that revokes access at Instagram's end.

Note that deleting `session.json` also deletes the pinned device fingerprint.
Only do this if you genuinely want to disconnect.

### Confirming it's off

```bash
pgrep -fl igdc.main || echo "not running"
launchctl print gui/$(id -u)/com.igdc.bridge 2>/dev/null || echo "not loaded"
```

---

## When Instagram objects

The bridge stops at the first sign of trouble and **never retries into it**. You
get a message in `#ig-control`.

| Alert | What to do |
|---|---|
| `paused (instagram challenge)` | Run `uv run python -m igdc.ig.session login` in a terminal and answer the challenge there, then `/resume`. The bridge holds no password, so it cannot answer for you. |
| `paused (rate limited)` | Leave it alone for a few hours, then `/resume`. **Do not restart it in a loop** — that is how a rate limit becomes a block. |
| `paused (blocked)` | Stop. Do not resume. Log in from the Instagram app on your phone, behave normally for a few days, and consider whether to keep running this at all. |

If challenges keep happening, poll less often.

---

## Troubleshooting

**Messages appear twice.** Almost certainly two bridges running. `pgrep -fl
igdc.main` should show exactly two lines — the `uv` wrapper and the python
process. More than that means a hand-started copy is fighting the launchd one.

**Nothing arrives.** `/status` first. If paused, `/resume`. If it says running
but the last poll is old, `tail -50 logs/launchd.err.log`.

**Replies never send.** Message Content Intent is off. Discord Developer Portal →
your app → **Bot** → **Message Content Intent**. Restart the bridge after.

**Slash commands don't appear.** They're registered per-guild at boot. Restart
the bridge, then reload Discord (`Cmd-R`).

**A conversation vanished from the sidebar.** It was archived because it isn't in
the most recent `SIDEBAR_THREADS`. It's still in `#instagram`, still receiving,
and a new message brings it back.

**A message renders as `(unsupported: …)`.** Instagram added a type this doesn't
handle yet. The type name is in the message — that's what to look up in
`_describe()` in `igdc/ig/client.py`.

**Everything is broken after an edit.** `launchctl kickstart -k
gui/$(id -u)/com.igdc.bridge`.

**Start fresh, safely.** Delete `igdc.sqlite3` and restart. It rebuilds from
Discord. This is safe by design — if it ever isn't, that's a bug worth reporting.

```bash
uv run pytest -q                 # 145 tests
uv run python -m igdc.config     # check .env parses
```

---

## Development

Test-driven, no network in the suite. `FakeIGClient` and `FakeGateway` stand in
for Instagram and Discord, so all 145 tests run offline in under a second.

```bash
uv run pytest -q            # everything
uv run pytest -q -k media   # one area
./ops/audit-privacy.sh      # privacy gate — run before every push
```

`ops/audit-privacy.sh` walks every blob in every commit and every commit
message looking for credentials, absolute home paths, personal emails and
account-linkable Instagram or Discord ids, then proves `.gitignore` really does
block `.env`, `session.json`, the database, logs, the media cache and the
knowledge graph. It exits non-zero on any finding. If you fork this, add your
own handle and ids to `ops/audit-private-patterns.txt` — one regex per line,
gitignored, picked up automatically.

The rules that matter if you're changing anything:

- **Never call `direct_send_seen`.** Not ever, not behind a flag.
- **Instagram calls are single-flight** — one worker thread, one lock, a jittered
  gap between calls. Never from the event loop, never concurrently.
- **Device settings in `session.json` are pinned forever.** Never regenerate.
- **Never retry into a challenge, block or rate limit.** Pause, alert, wait for a
  human.
- **No fixed polling interval.** Every delay is jittered.
- **No message text or media is persisted.** SQLite holds ids, mappings and
  cursors; media lives in a temp dir and dies in a `finally:` block.
- **Discord is the system of record.** Anything in SQLite must be reconstructible
  from the `igt:`/`igm:` markers.
- **All three loop guards stay.** Bot, webhook, and `OWNER_USER_ID`.
- **Read markers through `marker_of()`**, never `embeds[0].footer` — old messages
  and new ones store them differently.

The design document and the sectioned implementation plan (with its
verification gates) are in [`docs/superpowers/`](docs/superpowers/), and
`CLAUDE.md` is the working agreement for AI-assisted changes to this repo.

---

## Project status

Honest, because the failure modes cost you an Instagram account.

**Verified live:** reading, threading, backfill, media rendering across every
Instagram message type observed in a real inbox, reaction and unsend handling,
the marker migration, and — importantly — deleting `igdc.sqlite3` and watching
the whole mapping rebuild itself from Discord.

**Not verified:**

- **Sending to Instagram from Discord has never been exercised end to end.** The
  loop guards are written and unit-tested, but the first real reply is the first
  time they run for real. Send one, confirm the ✅ and that it arrives, then
  **watch that thread for a minute**. If your own message comes back as an
  incoming message, the echo guard is broken and the bridge will feed itself —
  `/pause` immediately.
- **Nobody has confirmed the unread badges stay untouched.** That is the
  constraint the entire design exists to protect. Check it once, on day one.
- **`/dm` has never been run.** It's the most ban-prone path here. First use it
  on someone you already talk to.

### Out of scope, on purpose

Message requests inbox · typing indicators · read receipts · outbound reactions ·
unsend and mark-read commands · multiple accounts · a web UI · a local message
archive.

If one of these starts looking necessary, an assumption changed somewhere. Say
so rather than building it.

---

## License

[MIT](LICENSE). No warranty, expressed or implied — including against Meta
deciding it doesn't like what you're doing.

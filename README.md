# igdc — Instagram → Discord bridge

Forwards your Instagram DMs into a private Discord server and sends replies
back out. Runs locally on your own Mac, against your own personal Instagram
account.

It is deliberately conservative. Instagram's private API is not a supported
integration, and the fastest way to lose an account is to look like a bot. Every
delay is jittered, every Instagram call is serialised behind one lock, and
**nothing is ever marked as seen** — your phone's unread badges keep working, so
you can still reply from Instagram itself.

---

## Contents

- [Day to day](#day-to-day) — the commands you'll actually use
- [Turning it off](#turning-it-off) — four levels, from a pause to a full uninstall
- [Using it](#using-it) — reading, replying, `/dm`, `/status`
- [How it all works](#how-it-all-works) — the design, in plain terms
- [Settings](#settings) — every knob in `.env`
- [When Instagram objects](#when-instagram-objects)
- [Troubleshooting](#troubleshooting)
- [One-time setup](#one-time-setup) — only needed again on a new machine
- [Still unverified](#still-unverified) — read this once

---

## Day to day

The bridge runs itself under launchd as `com.igdc.bridge`. It starts at login,
respawns if it crashes, and **keeps running when you close your terminal, close
Claude, or log out**. You do not need to start it.

```bash
# Is it alive?
launchctl print gui/$(id -u)/com.igdc.bridge | grep -E 'state = |pid = '

# Watch what it's doing
tail -f logs/launchd.err.log

# Stop it entirely
launchctl bootout gui/$(id -u)/com.igdc.bridge

# Start it again
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

> **Never run `uv run python -m igdc.main` by hand while the agent is loaded.**
> Two bridges polling the same account double-post every message *and* double
> the request rate Instagram sees, which is exactly the pattern that gets an
> account flagged. `bootout` first, do your thing, `bootstrap` after.

### After changing the code

launchd is running whatever is on disk, so a code change needs a restart:

```bash
launchctl kickstart -k gui/$(id -u)/com.igdc.bridge
```

---

## Turning it off

Four levels, mildest first. Pick the one that matches how long you want it off.

### 1. Pause it (seconds, reversible from Discord)

Type in `#ig-control`:

```
/pause
```

The process stays up but stops talking to Instagram entirely — nothing is
polled, nothing is forwarded, nothing is sent. `#ig-control` confirms the new
state. Start again with `/resume`, and the backlog arrives.

**Use this** for "I don't want it reading my DMs for the next hour." It is the
only off switch you can reach from your phone.

### 2. Stop the process (until your next login)

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
```

Kills it now. Nothing is polled and nothing is lost — on restart it rebuilds
from Discord and picks up where it left off. **It will start itself again next
time you log in**, because the agent is still enabled.

Bring it back without logging out:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

### 3. Stop it for good (survives reboots)

```bash
launchctl disable gui/$(id -u)/com.igdc.bridge
launchctl bootout  gui/$(id -u)/com.igdc.bridge
```

`disable` is the part that sticks — it tells launchd never to start this agent
again, including at login and after a reboot. `bootout` stops the copy that's
running right now.

To undo, you need **both** lines, in this order:

```bash
launchctl enable    gui/$(id -u)/com.igdc.bridge
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

> `disable` state is remembered by launchd separately from the plist file. If
> you ever `bootstrap` and nothing happens, you almost certainly disabled it
> earlier and need `enable` first. This is the single most confusing thing about
> launchd.

### 4. Remove it completely

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
rm ~/Library/LaunchAgents/com.igdc.bridge.plist
```

The bridge is gone from launchd. The repo, your Discord server and its threads,
and `session.json` are all untouched — you can reinstall any time by copying the
plist back (see [One-time setup](#5-install-the-agent)).

### Fully disconnecting from Instagram

Stopping the bridge stops the traffic, but your login stays on disk. To revoke it
properly:

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge   # stop it first
rm session.json                                   # forget the Instagram login
```

Then, on your phone: **Instagram → Settings → Accounts Centre → Password and
security → Where you're logged in**, and remove the session. That is the only
step that actually revokes access at Instagram's end.

If you later want it back, `uv run python -m igdc.ig.session login` — but note
that deleting `session.json` also deletes the pinned device fingerprint, and a
fresh fingerprint on an existing account looks like a stolen session. Only do
this if you genuinely want to disconnect.

### Checking it's really off

```bash
pgrep -fl igdc.main || echo "not running"
launchctl print gui/$(id -u)/com.igdc.bridge 2>/dev/null || echo "not loaded"
```

---

## Using it

### Reading

Each Instagram conversation becomes a thread in `#instagram`. The **5 most
recently active** show in your sidebar, newest at the top, and that list updates
itself every poll — when someone messages you, their conversation moves to the
top automatically.

Quieter conversations are *archived*, not deleted. They're still in `#instagram`
and still receive messages; a new message unarchives the thread and pulls it back
into the sidebar on its own. Change how many you see with `SIDEBAR_THREADS`.

A brand-new thread opens with recent history as quoted context, so you're never
reading a decapitated conversation.

### Replying

Type in the thread. That's it.

- ✅ means Instagram accepted it.
- ❌ comes with a reason, posted in the thread.
- Drag in a `.jpg`, `.png`, `.mp4` or `.mov` to send media. Anything else is
  refused **by name, before any API call is made**.
- Text typed in `#instagram` itself (not inside a thread) is ignored.
- Messages from anyone who isn't you are ignored.

### Starting a new conversation

```
/dm username:<handle> message:<text>
```

It shows a confirmation with **Send** and **Cancel** before anything happens, and
it's capped per day (`NEW_CONVOS_PER_DAY`). Cold-DMing from automation is the
single most ban-prone thing this bridge can do — the friction is the feature, not
an annoyance to route around.

### Checking on it

| Command | What it does |
|---|---|
| `/status` | state, last poll, next poll, threads mapped, error count |
| `/pause` | stop talking to Instagram; the process stays up |
| `/resume` | start again |

All are owner-only and reply privately.

---

## How it all works

### The shape of it

One Python process. `discord.py` owns the event loop; every `instagrapi` call is
pushed onto a single worker thread behind one lock, so Instagram never sees two
concurrent requests from you.

```
igdc/core/    transport-agnostic: models, store, router, pacing
igdc/ig/      Instagram side: session, client, poller, challenge (+ a fake client)
igdc/dc/      Discord side: bot, inbox, outbound, control, markers, media
tests/        mirrors the package
```

Instagram's data shapes stop at `igdc/ig/client.py`. Everything past that point
speaks the project's own models, which is why the Discord side has no idea
Instagram exists.

### How often it checks Instagram

| Situation | Interval |
|---|---|
| Active — something changed in the last 5 minutes | every **8–12 s** |
| Idle | every **90–150 s** |
| Minimum gap between any two API calls | **1.2 s** |

Every one of those is jittered inside its range. There is no fixed interval
anywhere in the poll loop, on purpose: a perfectly regular heartbeat is the
easiest possible bot signal to detect.

### Discord is the system of record

This is the load-bearing idea. `igdc.sqlite3` is a **throwaway cache** — it holds
ids, timestamps and mappings, and never message text or media. Delete it whenever
you like:

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
rm igdc.sqlite3
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

On boot the whole cache rebuilds itself from Discord. It does that by reading
markers — `igt:` for a thread, `igm:` for a message — that are hidden inside every
message as **zero-width characters**. You can't see them, you can't copy them by
accident in any meaningful way, and they survive a Discord round-trip byte-exact.

They used to ride in an embed footer, which put a grey `igm:3297...` block under
every single message. Discord's `suppress_embeds` flag looks like the fix and is
a trap: it strips the embed from the API payload too, so the markers would be
gone for good.

If you ever need to bring old messages up to the current format:

```bash
launchctl bootout gui/$(id -u)/com.igdc.bridge
uv run python -m igdc.main --migrate-markers
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

It's idempotent — safe to run twice, and it picks up later format changes too.

### Why each person has their own webhook

Discord keys profile popouts by **webhook id**, not by the per-message name
override. With one shared webhook, clicking anyone's avatar showed whichever
identity Discord had cached last. Each participant now gets a dedicated webhook
(up to 12 of Discord's 15 per channel; past that they share a fallback and the
popout goes back to being approximate, while the message itself stays correctly
labelled).

Your own messages are labelled from your real profile, fetched once at boot.
Instagram omits you from its own participant list, which is why they used to show
as `@unknown`.

> Messages posted **before** that fix still say `@unknown`. Discord accepts a
> username and avatar only when a message is *sent*, never on an edit, so there
> is no way to relabel them without deleting and reposting — which would dump
> your history at the bottom, out of order. New messages are correct.

### What arrives, and how it renders

| Instagram sends | You see |
|---|---|
| Text | the text |
| Photo / video | the file, uploaded to Discord |
| Voice note | the audio file, uploaded to Discord |
| GIF / sticker | uploaded as video |
| Shared reel or post | the clean permalink (Discord unfurls it) |
| Disappearing photo/video | the media |
| Reaction | the same emoji on the mirrored message |
| Unsend | the message struck through, never deleted |
| Video call, reel mention, unavailable post | a short line saying what happened |
| Instagram's own bookkeeping (`action_log`) | dropped |

Shared posts are **linked, never downloaded** — they're someone else's post and
Discord previews the link anyway. Downloaded media is written to a temp cache and
deleted in a `finally:` block; nothing is archived locally, ever.

If Instagram invents a new message type, it renders as
`*(unsupported: <type> — open Instagram)*`. That's deliberate: a named gap is
something you can report and I can fix, whereas an anonymous "unsupported
message" tells nobody anything.

### Loop guards

Three checks stop the bridge answering its own mirrored messages and feeding
itself forever: ignore bot messages, ignore webhook messages, ignore anyone who
isn't `OWNER_USER_ID`. Anything sent from Discord is also marked outbound the
instant Instagram returns its id, so the next poll doesn't mirror it back.

---

## Settings

Everything lives in `.env`. Restart after changing it
(`launchctl kickstart -k gui/$(id -u)/com.igdc.bridge`).

| Key | Default | What it does |
|---|---|---|
| `DISCORD_TOKEN` | — | bot token; treat as a password |
| `DISCORD_GUILD_ID` | — | your server |
| `INBOX_CHANNEL_ID` | — | `#instagram` |
| `CONTROL_CHANNEL_ID` | — | `#ig-control` |
| `OWNER_USER_ID` | — | you; the only person who can send |
| `IG_USERNAME` | — | your handle, no `@` |
| `INBOX_THREAD_LIMIT` | 20 | how many conversations to mirror at all |
| `SIDEBAR_THREADS` | 5 | how many show in the Discord sidebar |
| `POLL_ACTIVE_MIN` / `_MAX` | 8 / 12 | seconds between polls while busy |
| `POLL_IDLE_MIN` / `_MAX` | 90 / 150 | seconds between polls while quiet |
| `ACTIVE_WINDOW_SECONDS` | 300 | how long "busy" lasts after a change |
| `MIN_CALL_GAP_SECONDS` | 1.2 | floor between any two Instagram calls |
| `BACKFILL_MESSAGES` | 25 | history posted when a thread is created |
| `CATCHUP_CAP_PER_THREAD` | 50 | max messages forwarded after downtime |
| `DISCORD_ATTACHMENT_LIMIT_MB` | 8 | above this, post a link instead |
| `SENDS_PER_HOUR` | 30 | outbound cap |
| `NEW_CONVOS_PER_DAY` | 3 | `/dm` cap |
| `LOG_LEVEL` | INFO | |

Polling less often is the single best lever if Instagram ever gets unhappy:
raise `POLL_ACTIVE_MIN` and `POLL_IDLE_MIN`.

---

## When Instagram objects

The bridge stops at the first sign of trouble and **never retries into it**. You
get a message in `#ig-control`.

| Alert | What to do |
|---|---|
| `paused (instagram challenge)` | Run `uv run python -m igdc.ig.session login` in the terminal and answer the challenge there, then `/resume`. The bridge holds no password, so it cannot answer for you. |
| `paused (rate limited)` | Leave it alone for a few hours, then `/resume`. Do not restart it in a loop. |

If it keeps happening, poll less often (see above).

---

## Troubleshooting

**Messages appear twice.** Almost certainly two bridges running. Check with
`pgrep -fl igdc.main` — you should see exactly two lines (the `uv` wrapper and
the python process). More than that means a hand-started copy is fighting the
launchd one.

**Nothing arrives.** `/status` first. If the state is paused, `/resume`. If it
says running but the last poll is old, check `tail -50 logs/launchd.err.log`.

**Replies don't send.** Message Content Intent is probably off — Discord
Developer Portal → your app → Bot → **Message Content Intent**.

**A conversation vanished from the sidebar.** It was archived because it isn't in
the most recent `SIDEBAR_THREADS`. It's still in `#instagram` and a new message
brings it back.

**Everything looks broken after an edit.** Restart:
`launchctl kickstart -k gui/$(id -u)/com.igdc.bridge`.

**Start completely fresh (safe).** Delete `igdc.sqlite3` and restart; it rebuilds
from Discord.

```bash
uv run pytest -q          # 145 tests
uv run python -m igdc.config   # check .env parses
```

---

## One-time setup

Only needed on a new machine — this one is already done.

### 1. Discord application

1. <https://discord.com/developers/applications> → **New Application**.
2. **Bot** → **Reset Token**, copy into `DISCORD_TOKEN`. Treat it as a password.
3. Still on **Bot**, enable **Message Content Intent**. Without it the bot cannot
   read what you type and replies will never send.
4. **OAuth2 → URL Generator**: scopes `bot` and `applications.commands`;
   permissions **Manage Webhooks**, **Send Messages**, **Create Public Threads**,
   **Send Messages in Threads**, **Read Message History**, **Add Reactions**,
   **Manage Messages**. Open the URL and add the bot to your server.

### 2. Discord server

A private server with two channels:

| Channel | Purpose |
|---|---|
| `#instagram` | one thread per conversation — the inbox |
| `#ig-control` | status, pauses, alerts |

Turn on Developer Mode (**Settings → Advanced**), then right-click → **Copy ID**
for the server, both channels, and yourself.

### 3. `.env`

Copy `.env.example` to `.env`, fill it in, then check it:

```bash
uv run python -m igdc.config
```

### 4. Instagram login

```bash
uv run python -m igdc.ig.session login
```

Type your password at that prompt and nowhere else — it is never stored. This
writes `session.json` (mode `600`, gitignored). The device fingerprint inside it
is **pinned forever**: a new fingerprint on an existing account looks exactly
like a stolen session, so never delete it to "start clean".

### 5. Install the agent

```bash
cp ops/com.igdc.bridge.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

---

## Still unverified

Honest status, worth reading once.

- **Sending to Instagram from Discord has never actually been done.** The loop
  guards are written and unit-tested, but your first reply is the first time
  they run for real. Send one, confirm the ✅ and that it arrives on the other
  phone, then **watch that thread for a minute** — if it comes back as an
  incoming message, the echo guard is broken and the bridge will feed itself.
  `/pause` immediately if that happens.
- **Nobody has confirmed your phone's unread badges are untouched.** That is the
  constraint the entire design exists to protect. Check once; if Instagram is
  marking conversations read, stop the bridge.
- **`/dm` has never been run.** It's the most ban-prone path here. First use on
  someone you already talk to.

---

## Out of scope, on purpose

Message requests, typing indicators, read receipts, outbound reactions, unsend
and mark-read commands, multiple accounts, a web UI, a local message archive.

If one of these starts looking necessary, an assumption changed somewhere — say
so rather than building it.

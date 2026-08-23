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

## One-time setup

### 1. Discord application

1. <https://discord.com/developers/applications> → **New Application**.
2. **Bot** → **Reset Token**, copy it into `DISCORD_TOKEN` in `.env`. Treat it
   like a password.
3. Still on **Bot**, enable **Message Content Intent**. Without it the bot
   cannot read what you type, and replies will never send.
4. **OAuth2 → URL Generator**: scopes `bot` and `applications.commands`;
   permissions **Manage Webhooks**, **Send Messages**, **Create Public
   Threads**, **Send Messages in Threads**, **Read Message History**, **Add
   Reactions**, **Manage Messages**. Open the generated URL and add the bot to
   your server.

### 2. Discord server

Create a private server with two channels:

| Channel | Purpose |
|---|---|
| `#instagram` | one thread per conversation — this is the inbox |
| `#ig-control` | status, pauses, alerts when Instagram objects |

Turn on Developer Mode (**Settings → Advanced**) and right-click → **Copy ID**
for the server, both channels, and yourself.

### 3. `.env`

Copy `.env.example` to `.env` and fill in:

```
DISCORD_TOKEN=...
DISCORD_GUILD_ID=...
INBOX_CHANNEL_ID=...        # #instagram
CONTROL_CHANNEL_ID=...      # #ig-control
OWNER_USER_ID=...           # you
IG_USERNAME=...             # your instagram handle, no @
INBOX_THREAD_LIMIT=10       # how many conversations to mirror
```

Check it before going further:

```bash
uv run python -m igdc.config
```

### 4. Instagram login

```bash
uv run python -m igdc.ig.session login
```

Type your password at that prompt and nowhere else. It writes `session.json`
(mode `600`, gitignored) and is never stored. The device fingerprint inside that
file is **pinned forever** — a new fingerprint on an existing account looks
exactly like a stolen session, so never delete it to "start clean".

---

## Running it

```bash
uv run python -m igdc.main
```

Leave it running. To run it unattended:

```bash
cp ops/com.igdc.bridge.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.igdc.bridge.plist
```

It starts at login and respawns if it crashes. Logs land in `logs/launchd.err.log`.

Check on it, or stop it:

```bash
launchctl print gui/$(id -u)/com.igdc.bridge | grep -E 'state|pid'
launchctl bootout gui/$(id -u)/com.igdc.bridge          # stop it entirely
```

**Do not run `uv run python -m igdc.main` by hand while the agent is loaded.**
Two bridges polling the same account double-post every message and double the
request rate Instagram sees. Stop the agent first.

---

## Using it

- **Read** — each conversation becomes a thread in `#instagram`. A new thread
  opens with recent history so you are not reading a decapitated conversation.
- **Reply** — type in the thread. ✅ means Instagram accepted it; ❌ comes with a
  reason. Drag in a `.jpg`, `.png`, `.mp4` or `.mov` to send media; anything else
  is refused by name before an API call is made.
- **Start a new conversation** — `/dm username:<handle> message:<text>`. It asks
  you to confirm first, and it is capped per day. Cold-DMing from automation is
  the single most ban-prone thing this bridge can do; the friction is the point.
- **Check on it** — `/status` shows state, last poll, next poll, threads mapped
  and error count.
- **Stop it** — `/pause` for a soft stop (the process stays up, polling stops),
  `/resume` to start again. To stop it entirely:
  `launchctl unload -w ~/Library/LaunchAgents/com.igdc.bridge.plist`.

---

## When Instagram objects

The bridge stops on the first sign of trouble and **never retries into it**. You
will get a message in `#ig-control`.

| Alert | What to do |
|---|---|
| `paused (instagram challenge)` | Run `uv run python -m igdc.ig.session login` in the terminal and answer the challenge there, then `/resume`. The bridge holds no password, so it cannot answer for you. |
| `paused (rate limited)` | Leave it alone for a few hours. `/resume` when you are ready. Do not restart in a loop. |

If this happens repeatedly, poll less often: raise `POLL_ACTIVE_MIN` /
`POLL_IDLE_MIN` in `.env`.

---

## What it does not do

Message requests, typing indicators, read receipts, outbound reactions, unsend
and mark-read commands, multiple accounts, a web UI, or a local message archive.
These are out of scope on purpose — see the spec.

## Where things are

```
igdc/core/    transport-agnostic: models, store, router, pacing
igdc/ig/      Instagram side: session, client, poller, challenge (+ a fake client)
igdc/dc/      Discord side: bot, inbox, outbound, control, markers, media
tests/        mirrors the package
```

SQLite holds ids, timestamps and mappings — never message text, never media.
Delete `igdc.sqlite3` any time you like: Discord is the system of record, and the
whole cache rebuilds itself from markers hidden in the Discord messages.

```bash
uv run pytest -v
```

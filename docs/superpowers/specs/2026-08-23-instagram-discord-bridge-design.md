# Instagram → Discord Bridge — Design

**Date:** 2026-08-23
**Status:** Approved (design). Implementation plan: `docs/superpowers/plans/2026-08-23-instagram-discord-bridge-plan.md`

## 1. Problem

Forward Instagram DMs to a private Discord server and reply to them from Discord, so Discord becomes the working surface for Instagram messaging.

## 2. Hard constraints (decided, not up for re-litigation)

| Constraint | Decision | Why |
|---|---|---|
| Instagram account type | **Personal, stays personal** | User requirement. Rules out Meta's official Instagram Messaging API entirely (it requires a Professional/Business account). |
| Instagram transport | **`instagrapi` private API** | Only mature option for a personal account. Mobile-API client: DM read + send + media, session reuse. No webhooks — polling only. |
| Hosting | **Locally on the user's Mac** | Runs from the same residential IP Instagram already associates with this account. This is the single largest ban-risk reducer. Consequence: forwarding only happens while the Mac is awake and online; downtime is caught up on next start. |
| Discord layout | **One private channel, one Discord thread per IG conversation** | Unambiguous reply routing, scales to hundreds of chats, individually mutable, archives instead of deleting. |
| Storage | **Discord is the system of record. SQLite is a throwaway cache.** | User requirement. Deleting the DB must cost nothing but a rebuild scan. |
| Architecture | **Single Python process** | One user, one Mac. Resilience of a multi-process split is bought instead by making the IG adapter pausable. |

### Accepted risk

Every approach available to a personal account violates Instagram's Terms of Service and carries real (not theoretical) risk of rate-limiting, checkpoint challenges, or account ban. The user has accepted this. The design's job is to minimise the signal, not to pretend it is absent. Every pacing, jitter, and single-flight rule in this document exists for that reason and must not be "optimised away" for latency.

## 3. Scope

### In scope
- 1:1 DMs (text) — inbound and outbound
- Group DMs, with per-sender identity
- Media inbound: photos, video, voice notes, shared posts/reels/profiles
- Media outbound: Discord attachment → IG DM
- Reactions and unsends (inbound only)
- Mirroring of messages the user sends from the real Instagram app
- Backfill of ~25 recent messages when a Discord thread is first created
- `/dm <username>` to start a new conversation, behind a confirmation
- Challenge/2FA resolution from within Discord
- Adaptive, jittered polling

### Explicitly out of scope (YAGNI — do not build)
- Message requests / pending inbox (spam surface; user declined)
- Typing indicators and read receipts (would require an MQTT realtime socket — separate subsystem, flakier, louder bot signal)
- Outbound emoji reactions
- Unsend / mark-read commands
- Multi-account support
- Any web UI
- A local archive of message text or media

### Never
- **Never send a seen receipt.** Polling reads without acknowledging. The user has read receipts off and relies on IG unread badges to reply from their phone. Marking seen would break both.

## 4. Architecture

Single Python process. Three thin seams so the Instagram side can be paused, swapped, or faked without touching anything else.

```
igdc/
  main.py            bootstrap, config load, lifecycle, graceful shutdown
  config.py          env parsing + validation, fail fast on missing keys
  ig/
    client.py        instagrapi wrapper: login, session, single-flight, pacing
    session.py       login CLI, session.json, pinned device settings
    poller.py        adaptive loop; diffs inbox; emits normalized events
    challenge.py     checkpoint/2FA state machine
  core/
    models.py        normalized Message / ThreadRef / Event (transport-agnostic)
    router.py        IG thread <-> Discord thread mapping, dedupe, echo suppression, ordering
    store.py         SQLite cache (ids + cursors only), rebuild-from-Discord
    pacing.py        jitter, backoff ladders, send caps
  dc/
    bot.py           discord.py client, intents, startup rebuild
    inbox.py         thread create/lookup, message rendering, media upload
    outbound.py      user's Discord messages -> IG
    control.py       /dm, /status, /pause, /resume, challenge-code capture
    markers.py       encode/decode of igt:/igm: markers in embeds
```

**Stack:** Python 3.11+, `discord.py` 2.x, `instagrapi`, stdlib `sqlite3`, `httpx`, `python-dotenv`, `uv` for dependency management, `pytest` for tests.

### Concurrency rule (load-bearing)

`instagrapi` is synchronous and **must never run concurrently with itself** — parallel calls from one session are a strong automation signal. Every Instagram call is dispatched to a **single dedicated worker thread behind a lock**, bridged to the asyncio side. The Discord bot must never block on Instagram; the Instagram poller must never block Discord command handling.

## 5. Discord as the system of record

Local state is a cache. The durable mapping lives in Discord:

- **Thread starter message** carries an embed whose footer contains `igt:<ig_thread_id>`, plus participant handles and the IG display name.
- **Every forwarded message** carries an embed footer containing `igm:<ig_item_id>` and the IG timestamp.

**Cold start with an empty database:**
1. List the inbox channel's threads (active *and* archived).
2. Parse `igt:` from each starter embed → mapping rebuilt.
3. Read the newest message in each thread, parse `igm:` + timestamp → per-thread resume cursor recovered.
4. Seed the dedupe set from recent `igm:` ids.

SQLite therefore stores only: thread mapping, per-thread cursor, a bounded set of seen `item_id`s, and outbound `item_id`s pending echo suppression. **No message text, no media, ever.** A deleted or corrupted DB is a non-event.

## 6. Inbound flow

```
poll inbox
  -> threads whose last_activity advanced
  -> fetch messages after cursor
  -> normalize to core.models.Message
  -> resolve Discord thread (create + backfill if new)
  -> dedupe by item_id
  -> render + post
  -> advance cursor
```

### Rendering
Posted through a **channel webhook** with `thread_id` set, `username` = display name + `@handle`, `avatar_url` = IG profile picture. Each conversation then reads like the person is actually talking, and group chats get per-sender identity for free. Avatar URLs are cached per user to avoid refetching.

- **New thread:** named after the person (or group), starter embed with the `igt:` marker, then one compact context block quoting the last ~25 messages, then live messages below.
- **Own messages sent from the phone:** mirrored under the user's own handle. Without this, threads show replies to invisible messages.
- **Media:** downloaded and re-uploaded as a real Discord attachment when under the configured size cap. Oversized video falls back to a link, annotated that Instagram's CDN URL expires within hours. Shared posts/reels/profiles render as an embed with link and caption.
- **Voice notes:** attached as `.m4a`.
- **Reactions:** applied as a real Discord reaction on the corresponding message (the bot, not the webhook, adds it). Emoji Discord rejects fall back to a small italic line.
- **Unsends:** the Discord message is *edited* to struck-through text plus *(unsent)*. Never deleted — the record is the point.

## 7. Outbound flow

Any message typed in a mapped Discord thread is sent to Instagram. No prefix, no command.

**Loop guards (load-bearing):** ignore messages whose author is not the configured owner user ID; ignore all bot and webhook messages. Without both, the bridge feeds itself.

- Attachments are fetched from Discord's CDN and sent as IG photo/video DMs.
- Success is acknowledged with a ✅ reaction on the user's own message; failure gets ❌ plus the reason posted in-thread.
- The returned `item_id` is recorded **before** the next poll so outbound never echoes back as an inbound message.
- `/dm <username>` resolves the user and requires a confirmation click. Cold-DMing from automation is the most ban-prone action available; the friction is deliberate.

## 8. Auth and challenges

**One-time login:** a CLI command prompts for username, password, and 2FA code if enabled, producing `session.json` with **device settings that are pinned and never regenerated**. Reusing one device fingerprint forever is most of what keeps a session trusted. `session.json` is chmod 600 and gitignored.

**Runtime challenge:** the IG adapter pauses all Instagram traffic immediately and posts to `#ig-control` — e.g. *"Instagram wants a code (sent to e···@example.com)."* The user replies in that channel with the code; it is fed to the challenge resolver and traffic resumes. A 10-minute timeout leaves the bridge paused pending `/resume`.

**Hard block** (`login_required`, `feedback_required`, `PleaseWaitFewMinutes`): pause, alert, **no blind retries**. Retrying into a checkpoint is how a temporary block becomes a permanent one.

## 9. Pacing and safety rails

- Single-flight Instagram calls with a ~1.2s ± jitter floor between them.
- Adaptive poll: **8–12s** for five minutes after any activity, decaying to **90–150s** when idle. Always jittered — never a metronome.
- 1–3s human-ish delay before sends.
- Hourly send cap and a daily new-conversation cap, both configurable, both refusing loudly rather than silently dropping.
- Exponential backoff ladder on 429 / rate-limit responses.
- **Restart catch-up is capped** at ~50 messages per thread; the remainder posts as *"N older messages skipped — open Instagram"* rather than flooding.

## 10. Configuration

`.env` (gitignored): `DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `INBOX_CHANNEL_ID`, `CONTROL_CHANNEL_ID`, `OWNER_USER_ID`, `IG_USERNAME`, plus tunables for poll intervals, size caps, and send caps. Config parsing validates on boot and fails fast with a readable message.

Discord bot requires the **Message Content Intent** enabled in the developer portal — outbound replies are unreadable without it.

## 11. Error handling and observability

- Structured logging to a rotating file, plus state-change notices (paused / resumed / challenge / rate-limited) to `#ig-control`.
- `/status` reports: last poll, next poll, session age, pause state, error counts, cache size.
- Unhandled exceptions in the poller must pause rather than crash-loop; a crash-loop against Instagram is a ban vector.

## 12. Testing strategy

- **Fake IG adapter** driven by recorded fixtures covers the parts most likely to break subtly: dedupe, echo suppression, backfill, cold-start rebuild-from-Discord, unsend and reaction handling, cursor advancement. No live account involved.
- **Fake Discord adapter** covers the outbound path and loop guards.
- Contract tests at both adapter seams.
- Live smoke test comes last, manually, against real traffic.
- TDD throughout: failing test first, then implementation.

## 13. Open assumptions

- The Discord server is private and single-user; no permission model beyond "owner only" is built.
- Discord attachment size cap is treated as configurable (8MB default, 25MB+ if the server is boosted).
- Instagram CDN media URLs are treated as short-lived; nothing depends on them remaining valid.

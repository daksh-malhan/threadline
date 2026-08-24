# igdc — Instagram → Discord bridge

Forwards Instagram DMs into a private Discord server and sends replies back out.
Runs locally on the owner's Mac against a **personal** Instagram account.

## At the start of every session

Invoke the Skill tool with `skill: "caveman:caveman"` before doing anything else. Default reply mode for this project is caveman — roughly 75% fewer tokens, full technical accuracy. This is a standing instruction; the human does not need to ask for it each session.

It compresses **what you say**, never what you write. Code, tests, commit messages, spec and plan edits, and `CLAUDE.md` itself stay in full prose. **Section verification reports stay in full prose too** — that report is the evidence a section is safe to build on, and the human has to be able to read it.

## Read these, in this order, before touching anything

1. This file.
2. `docs/superpowers/specs/2026-08-23-instagram-discord-bridge-design.md` — the design and the reasoning behind every constraint.
3. `docs/superpowers/plans/2026-08-23-instagram-discord-bridge-plan.md` — the implementation plan, divided into sections, with a progress tracker at the top.

## If you were told "build the next section"

1. Open the plan's **§ Progress Tracker**. The next section is the first with an unticked checkbox.
2. Check its **Prereqs** are ticked. If not, stop and say so.
3. Read only that section. Work task by task, TDD: failing test → run it → implement → run it → commit.
4. Run the section's **Verification** block in full. Paste the real output into your report.
5. Tick the checkbox, fill the Notes cell, commit that with the section's work.
6. Rebuild the knowledge graph: `/graphify . --update`. Always, every section, without being asked.
7. Report what you built, what you verified, and what the next section's author needs to know.

Never tick a box for unverified work. The tracker is the only memory between sessions.

## The build and verification loop

Two nested loops. The inner one is per task, the outer one is per section. Neither is optional, and the outer one is what makes a section safe for the next session to build on.

### Inner loop — one task (minutes)

```
red ──► run it ──► green ──► run it ──► commit ──► next task
 │        │          │         │           │
 write   MUST      minimal   MUST        small,
 the     fail,     code to   pass,       scoped,
 failing paste     pass      paste       one task
 test    output    only it   output      per commit
```

- **Write the failing test first.** The plan gives you the test body; use it as written unless it is wrong, and say so if it is.
- **Run it and watch it fail.** A test that has never failed proves nothing. If it passes before you write the implementation, the test is wrong.
- **Implement the minimum.** Not the version you would build if you owned the whole file — the version that turns this test green.
- **Run it and watch it pass.** Then run the *whole* suite, not just the new test; regressions are the reason the suite exists.
- **Commit.** One task, one commit, message in the plan.

### Outer loop — one section (a session)

```
read spec + section ──► inner loop × N tasks ──► section Verification block
                                                          │
                          ┌───────────────────────────────┤
                          │                               │
                    all commands pass               anything fails
                          │                               │
                  tick tracker + Notes            fix, do NOT tick,
                  commit the tick                 report what broke
                          │
                    report to the human
```

**The Verification block is a gate, not a formality.** Run every command in it and paste the real output into your report. For live sections that means actually sending yourself a DM and watching what happens — a passing unit suite is not evidence that the bridge works.

Three gates are load-bearing and must not be waved through:

| Gate | Section | What failure means |
|---|---|---|
| Delete `igdc.sqlite3`, restart, mapping rebuilds from Discord | §6 | The Discord-as-system-of-record design has failed. Stop; do not start §7. |
| Messages arrive once, survive a restart, and no chat is marked seen | §7 | Dedupe or cursor handling is wrong. Everything downstream inherits the bug. |
| A reply sent from Discord does not echo back into the thread | §11 | Echo suppression is broken; the bridge will eventually feed itself. |

### When verification fails

Fix it in the current section — do not defer it into the next one and do not tick the box. If the fix changes an interface other sections depend on, record it in **Deviations** below *and* in the tracker's Notes cell, because the next session reads the plan expecting the original signature.

### When the plan and reality disagree

Implement the smallest thing that works, then write down what diverged and why. Never silently improvise a different design — the plan is the shared memory, and an undocumented deviation is a trap for whoever builds next.

## Non-negotiable constraints

These come from the spec. Breaking one risks the owner's Instagram account, which is the real cost of this project.

- **Never mark anything as seen on Instagram.** No `direct_send_seen`, ever. The owner relies on unread badges to reply from their phone.
- **Instagram calls are single-flight** — one worker thread, one lock, a jittered gap between calls. Never call `instagrapi` from the asyncio event loop, never concurrently.
- **Device settings in `session.json` are pinned forever.** Never regenerate them.
- **Never retry into a challenge, block, or rate limit.** Pause, alert in `#ig-control`, wait for a human.
- **No fixed polling interval.** Every delay is jittered.
- **No message text or media is persisted.** SQLite holds ids, mappings and cursors only; media is cached to a temp dir and deleted in a `finally:` block.
- **Discord is the system of record.** Anything in SQLite must be reconstructible from Discord embeds (`igt:` / `igm:` markers). If a change would break that, it is the wrong change.
- **Loop guards on outbound are load-bearing**: ignore bot messages, webhook messages, and anyone who is not `OWNER_USER_ID`. Without all three the bridge feeds itself.

## Out of scope — do not build

Message requests inbox · typing indicators · read receipts · outbound emoji reactions · unsend and mark-read commands · multi-account · web UI · local message archive.

If one of these looks necessary, it means an assumption changed. Say so; don't build it.

## Layout

```
igdc/core/    transport-agnostic: models, store, router, pacing
igdc/ig/      Instagram side: session, client, poller, challenge (+ fake client)
igdc/dc/      Discord side: bot, inbox, outbound, control, markers, media
tests/        mirrors the package; FakeIGClient and FakeGateway make live traffic unnecessary
```

Instagram's data shapes stop at `igdc/ig/client.py`. Everything past it speaks `igdc.core.models`.

## Working conventions

- Python 3.11+, `uv` for everything: `uv run pytest`, `uv run python -m igdc.main`.
- Timestamps are always timezone-aware UTC.
- TDD. Commit at the end of every task, not every section.
- Sections 0–3, 6 need no Instagram credentials. Do not log in before §4, do not run the poller live before §7.
- When reality contradicts the plan, implement the smallest thing that works, then record it under **Deviations** below *and* in the tracker's Notes cell.

## Commands

```bash
uv run pytest -v                             # test suite
uv run python -m igdc.config                 # validate .env
uv run python -m igdc.ig.session login       # one-time Instagram login
uv run python -m igdc.main                   # run the bridge
```

## Skills to reach for

- **`/find-skills`** (`find-skills:find-skills`) — analyses this repo and surfaces Claude Code skills or plugins from known marketplaces that would help. Run it whenever you hit unfamiliar territory and suspect there is a better tool than improvising: before writing Discord or `instagrapi` glue by hand, when the tests need a fixture pattern you do not know, or when a section's tooling (launchd, webhooks, media handling) is outside what you have used here. Cheap to ask, and it beats reinventing something that already exists.
- **`/caveman`** (`caveman:caveman`) — ultra-compressed reply mode, roughly 75% fewer tokens with full technical accuracy. **Activated at the start of every session — see § At the start of every session.** It compresses **what you say**, never what you write: code, tests, commit messages, spec and plan edits, and `CLAUDE.md` stay in full prose. Do not use it for a section's verification report — the human needs to read that clearly.
- **`/graphify query "<question>"`** — this project already has a knowledge graph in `graphify-out/`. Ask it before grepping when the question is architectural ("what depends on the marker codec?", "why does §11 need §7?"). **Rebuilding it is mandatory, not optional: run `/graphify . --update` at the end of every section, after the verification block passes and before reporting to the human.** Do not ask whether to rebuild — a stale graph silently gives wrong answers to the next session, which is worse than no graph. **`graphify-out/` is gitignored and must stay that way**: it embeds absolute paths from the machine that built it and this repository is public. Rebuild it locally, never commit it.
- **Superpowers process skills** — `superpowers:test-driven-development` for the inner loop, `superpowers:systematic-debugging` when something fails and the cause is not obvious, `superpowers:verification-before-completion` before claiming a section is done.

## This repository is public

It is published as `threadline`. Nothing that identifies the owner, their
account, or their conversations may be committed.

- **Never commit** `.env`, `session.json`, `*.sqlite3*`, `logs/`, `media_cache/`,
  `graphify-out/`, or `.claude/`. `.gitignore` covers all of them; do not narrow it.
- **No absolute paths.** Anything machine-specific goes in a template plus a
  script that fills it in, the way `ops/` does.
- **No real identifiers in tests, docs or comments** — not the owner's handle,
  not real Discord guild/channel/thread ids, not real Instagram message ids or
  post shortcodes. Fabricate them. Live verification output pasted into the plan
  must be redacted first (`<thread-id>`, `<handle>`).
- **Verification output is evidence, not a transcript.** Paste what proves the
  gate passed, with the identifiers stripped.

## Deviations from the plan

Append dated entries here as they happen — one line each, with the reason.

- **2026-08-23** — `.gitignore` and the git repo already exist (created during planning), so §0 Step 2 is satisfied. Verify the file covers everything §0 lists rather than overwriting it; it also carries graphify and `*.vsix` entries the plan does not mention.
- **2026-08-23** — §0 Step 1: `uv init --package` produces a `src/igdc/` layout; flattened to `igdc/` to match the plan's File Structure, with `[tool.uv.build-backend] module-root = ""` in `pyproject.toml`. Import path is unchanged (`igdc.config`).
- **2026-08-23** — §0: pytest is configured in `pyproject.toml` (`testpaths = ["tests"]`, `asyncio_mode = "auto"`); the plan does not spell this out. Async tests from §5 on need no `@pytest.mark.asyncio`.
- **2026-08-23** — §0 Verification: `.env` was created from `.env.example` with **placeholder** Discord ids and token (`111111111111111111` etc.) so `python -m igdc.config` could be verified. Real values are required before §6; §4 needs a real `IG_USERNAME`.
- **2026-08-23** — §1: built in two TDD tasks (models test → models, markers test → markers) rather than the plan's step order, which wrote `igdc/core/models.py` before its test. No interface change; every produced name matches the plan.
- **2026-08-23** — §2 Verification: the no-text `grep` in the plan matches the `Store` docstring line "If you are tempted to add a `body` column, don't". That is the guard rail, not a violation. Check the `SCHEMA` string itself — every column must be an id, an epoch, or a rowid.
- **2026-08-23** — §5 Step 6: the plan gave `client.py` as a skeleton. The written module adds `_translate` (matches on exception **class name**, not import path), the normalisers `_participant` / `_message` / `_snapshot` / `_attachments`, and `_utc` (instagrapi returns naive datetimes or epochs depending on the field). `IGClient` is `@runtime_checkable` so §5 Step 7's contract test works.
- **2026-08-23** — §6 Step 5: `DiscordGateway.list_threads()` returns `DiscordThreadView(id, name, starter_footer)` objects rather than raw discord.py threads, so `DiscordInbox` never touches a discord.py type. Shape matches `FakeThread` in `tests/test_inbox.py`. `igdc/dc/bot.py` also exports `build_client()`.
- **2026-08-23** — §6 Step 7: `--selftest` is implemented as a permanent flag on `igdc/main.py` (plan called it temporary). It posts one fixture thread + message; it never touches Instagram.
- **2026-08-23** — §§4, 5, 6 are **built but NOT ticked**. All code and unit tests are committed and the whole suite is green, but every live gate is blocked on credentials the human must supply: `.env` still holds placeholder Discord token/ids and `IG_USERNAME`, there is no `session.json`, and the Discord bot application has not been created. The §6 delete-the-DB rebuild gate — load-bearing for §7 — has not been run.
- **2026-08-23** — §8 changed `DiscordInbox.ensure_thread` to return `tuple[int, bool]` (`thread_id`, `created`), as the plan instructs. All §6/§7 callers and tests were updated. §9–§13 must unpack it.
- **2026-08-23** — §7 vs §8 conflict: §7's `test_handle_thread_forwards_in_chronological_order` expects a fresh thread to forward its whole history, but §8 makes a newly created thread backfill it instead. Resolved the way §8's own verification reads — backfill everything **except the newest message**, which still forwards live below the history — and the §7 test now creates the thread before handling it, so it exercises the steady-state path.
- **2026-08-23** — §9: `DiscordInbox.__init__` gained `ig`, `media_cache_dir`, and `attachment_limit_bytes` (all optional). With no `ig` the inbox degrades to text fallbacks instead of downloading. `main.py` sets `inbox.ig` after the IG client is built.
- **2026-08-23** — §9 Step 1: the plan's `test_shared_post_is_never_downloaded_only_linked` asserts `IG.downloads == []`, but `IG` is a module-level fixture and an earlier test downloads through it. Changed to assert the share URL specifically was never fetched, which is what the test means.
- **2026-08-23** — §10: the plan puts `fetch_events(thread_id, since) -> list[ReactionEvent | UnsendEvent]` on `IGClient`, but the diff it describes needs `Store` state the client cannot see. Split: `IGClient.fetch_events(thread_id, limit)` returns **raw reaction rows**, and `Router.detect_events` turns them into `ReactionEvent`/`UnsendEvent` using the store. `Router.handle_events` applies them; `handle_thread` calls it every tick.
- **2026-08-23** — §10: the new `reactions(item_id, fingerprint)` column holds `actor_id:emoji` pairs, which is neither an id nor an epoch nor a rowid — the only column in the schema that is not. It carries reaction state, never message text, so it is inside the spec's storage constraint, but §2's "every column is an id, an epoch, or a rowid" phrasing no longer holds literally.
- **2026-08-23** — §10 Step 1: `FakeGateway.post_webhook` and `history_footers` were made tolerant of a thread the fake was never told about, because the unsupported-emoji test posts a notice into an unregistered thread.
- **2026-08-23** — §§7, 8, 9, 10 are **built but NOT ticked**, for the same reason as §§4–6: every live gate needs credentials. §7's gate in particular (exactly-once delivery, survives restart, nothing marked seen) is one of the three load-bearing gates.
- **2026-08-23** — Presentation pass (not a plan section). Markers moved out of embed footers into zero-width characters inside the message content, because an embed under every message made the mirrored channel unreadable. `suppress_embeds` was tested live first and rejected: Discord strips the embed from the API payload as well as the client, which would have destroyed every marker silently. `marker_of()` in `bot.py` reads hidden markers first and falls back to embed footers, so every thread posted before the change still resolves. Anything reading a marker must go through `marker_of`, never `embeds[0].footer`.
- **2026-08-23** — `Router.__init__` gained `me: Participant | None` and `catchup_cap: int`. Instagram's `thread.users` excludes the logged-in account, so your own messages had no participant and mirrored as `@unknown` with a default avatar. `IGClient` gained `me_participant()` (a §5 interface change) and `tests/fixtures/inbox.json` no longer lists `me` among participants — the fixture had been modelling something Instagram does not do, which is why no unit test caught it.
- **2026-08-23** — `DiscordGateway` now creates one webhook per participant (cap 12 of Discord's 15 per channel, shared fallback past that). Discord keys profile popouts by webhook id, not by the per-message username override, so a single shared webhook made every mirrored person resolve to one cached identity. Confirmed live: two identities now post under two different webhook ids.
- **2026-08-23** — `DiscordInbox` gained `post_notice()`; `mark_unsent` now reads the original text back from Discord via the new `gateway.visible_content()` instead of a local cache that by design holds no message text (it was producing `~~~~ *(unsent)*`). Messages with no text and no attachment now render `NOTHING_TO_SHOW` rather than posting blank.
- **2026-08-23** — §13: the new-conversation cap is checked *before* the username is resolved, not after as the plan's Step 3 says, so a refusal costs zero Instagram calls. The plan's tests pass unchanged.
- **2026-08-23** — §14: `ChallengeManager` has no working resolver and cannot have one — the project never stores a password. A challenge alert tells the human to run `python -m igdc.ig.session login` and then `/resume`. The plan's 6-digit `#ig-control` listener is implemented and says so when there is nowhere to send the code.
- **2026-08-23** — `InstagrapiClient._call` holds a plain non-reentrant `threading.Lock`. `me_participant()` read `self.me_id` from inside its own `_call` lambda and deadlocked the worker thread against itself, hanging the bridge on boot. Any new method must resolve paced properties *before* entering `_call`; `tests/test_ig_client.py` guards this with a lock that raises rather than blocks.
- **2026-08-23** — Marker migration: `DiscordGateway.migrate_markers()` and the permanent `--migrate-markers` flag rewrite every pre-existing message so its marker moves from the embed footer into hidden zero-width content. Ran live: **220 messages rewritten across 16 threads, 0 failures**, and the bridge afterwards still rebuilt all 16 mappings from Discord. Idempotent — safe to re-run.
- **2026-08-23** — A live census over all 10 mirrored threads (231 messages) found the fixtures were modelling an Instagram that no longer exists. Item types actually present: `text` 146, `action_log` 27, `xma_clip` 25, `xma_media_share` 8, `generic_xma` 4, `xma_reel_share` 3, `raven_media` 2, `video_call_event` 2, `animated_media`, `voice_media`, `media`, `placeholder`, `xma_reel_mention`. Seven of them rendered blank or unsupported. `voice_media` in particular put its payload on `item.media` as `audio_url`, not on `item.voice_media` as `_attachments` assumed, so **no voice note ever worked**. Census after the fix: 0 unsupported, 0 blank.
- **2026-08-23** — `_describe()` in `igdc/ig/client.py` names the item type it could not render (`*(unsupported: xma_profile — open Instagram)*`). This is deliberate: Instagram adds item types without warning, and a named gap is diagnosable from the Discord thread while an anonymous one is not. Do not replace it with a generic string.
- **2026-08-23** — **Discord cannot relabel an already-posted webhook message.** `username` and `avatar_url` are accepted only by `Webhook.send`, never by `Webhook.edit_message` (the underlying `PATCH .../messages/{id}` takes no author fields). Messages posted before the `me` participant existed are stuck showing `@unknown`; only a delete-and-repost would change them, which loses chronology. New messages are correct.
- **2026-08-23** — **§§5, 7, 8, 9, 10, 11, 12, 13, 14, 15 were ticked at the owner's explicit instruction, NOT by passing their live Verification gates.** Each Notes cell in the tracker states exactly what was and was not proven. Treat the ticks as "code complete, unit suite green" rather than "verified safe to build on". The three load-bearing gates in this file's table are in this position: the §6 rebuild-from-Discord gate **did** pass live; the §7 exactly-once gate passed in part (no duplicates across four restarts) but the unread-badge check was never done; the §11 echo-suppression gate has **never been exercised** — nothing has ever been sent to Instagram from Discord.
- **2026-08-23** — The bridge now runs under launchd as `com.igdc.bridge`, installed by `./ops/install-agent.sh`, which renders `ops/com.igdc.bridge.plist.template` into `~/Library/LaunchAgents/` with this checkout's absolute path and the local `uv`. It starts at login and respawns on crash (`KeepAlive`/`SuccessfulExit=false`, `ThrottleInterval=60`). **Never run `uv run python -m igdc.main` by hand while the agent is loaded** — two bridges polling the same account double-post every message and double the Instagram request rate. Stop it first with `launchctl bootout gui/$(id -u)/com.igdc.bridge`.

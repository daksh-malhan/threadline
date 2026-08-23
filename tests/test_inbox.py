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
        self.reactions = []          # (thread_id, message_id, emoji)
        self.contents = {}           # message_id -> current content
        self.deleted = set()
        self.reject_emoji = set()
        self.members = set()
        self.archived = set()
    async def create_thread(self, name, footer):
        tid = next(self._next)
        self.threads[tid] = FakeThread(tid, name, footer)
        return tid
    async def post_webhook(self, thread_id, username, avatar_url, content, footer, files=None):
        mid = len(self.posted) + 1
        self.posted.append((thread_id, username, content, footer))
        self.threads.setdefault(thread_id, FakeThread(thread_id, "", ""))
        self.threads[thread_id].messages.append((mid, footer))
        self.contents[mid] = content
        return mid
    async def add_reaction(self, thread_id, message_id, emoji):
        if emoji in self.reject_emoji:
            raise ValueError(f"Unknown emoji: {emoji}")
        self.reactions.append((thread_id, message_id, emoji))
    async def edit_message(self, thread_id, message_id, content):
        self.contents[message_id] = content
    async def visible_content(self, thread_id, message_id):
        return self.contents.get(message_id, "")
    async def add_member(self, thread_id, user_id):
        self.members.add((thread_id, user_id))
    async def remove_member(self, thread_id, user_id):
        raise PermissionError("Missing Access")     # what real Discord does without Manage Threads
    async def set_archived(self, thread_id, archived):
        (self.archived.add if archived else self.archived.discard)(thread_id)
    async def history_footers(self, thread_id, limit=100):
        thread = self.threads.get(thread_id)
        return list(thread.messages) if thread else []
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
    first, created_first = await inbox.ensure_thread(SNAP)
    second, created_second = await inbox.ensure_thread(SNAP)
    assert first == second
    assert (created_first, created_second) == (True, False)
    assert len(inbox.gateway.threads) == 1

@pytest.mark.asyncio
async def test_created_thread_carries_the_ig_thread_marker(inbox):
    tid, _ = await inbox.ensure_thread(SNAP)
    assert decode_thread_marker(inbox.gateway.threads[tid].starter_footer) == "t1"

@pytest.mark.asyncio
async def test_post_message_uses_sender_identity_and_stamps_the_item_marker(inbox):
    tid, _ = await inbox.ensure_thread(SNAP)
    msg = Message("m1", "t1", "200", TS, text="hey")
    await inbox.post_message(tid, msg, SNAP.participants[0])
    _, username, content, footer = inbox.gateway.posted[-1]
    assert username == "Sarah Kaur (@sarah_k)"
    assert content == "hey"
    assert "igm:m1@" in footer

@pytest.mark.asyncio
async def test_mapping_rebuilds_from_discord_after_the_database_is_wiped(inbox, tmp_path):
    tid, _ = await inbox.ensure_thread(SNAP)
    await inbox.post_message(tid, Message("m1", "t1", "200", TS, text="hey"), SNAP.participants[0])
    wiped = DiscordInbox(gateway=inbox.gateway, store=Store.open(tmp_path / "fresh.sqlite3"))
    assert await wiped.rebuild_mappings() == {"t1": tid}
    assert await wiped.recover_cursor(tid) == ("m1", TS)

@pytest.mark.asyncio
async def test_a_message_with_nothing_to_show_still_says_something(inbox):
    """Instagram item types we do not render (link shares, polls, profile
    cards) carry no text and no attachment. Posting them raw produced blank
    Discord messages — visible in the live threads as empty rows."""
    tid, _ = await inbox.ensure_thread(SNAP)
    await inbox.post_message(tid, Message("m9", "t1", "200", TS), SNAP.participants[0])
    assert inbox.gateway.posted[-1][2].strip() != ""

@pytest.mark.asyncio
async def test_unsend_strikes_through_the_text_that_was_there(inbox):
    """`mark_unsent` has to read the message back from Discord. Reading it from
    a local cache produced `~~~~ *(unsent)*` — a strikethrough around nothing."""
    tid, _ = await inbox.ensure_thread(SNAP)
    await inbox.post_message(tid, Message("m1", "t1", "200", TS, text="oops"),
                             SNAP.participants[0])
    assert await inbox.mark_unsent(tid, "m1") is True
    assert inbox.gateway.contents[inbox.store.discord_message_for("m1")] == "~~oops~~ *(unsent)*"

@pytest.mark.asyncio
async def test_the_owner_is_added_to_every_thread_so_it_shows_in_the_sidebar(tmp_path):
    """Discord only lists a thread in the channel sidebar for people who are
    members of it. Without this every conversation is invisible until you open
    #instagram and go looking."""
    store = Store.open(tmp_path / "t.sqlite3")
    inbox = DiscordInbox(FakeGateway(), store, owner_user_id=42)
    tid, created = await inbox.ensure_thread(SNAP)
    assert created and (tid, 42) in inbox.gateway.members

@pytest.mark.asyncio
async def test_boot_puts_the_recent_conversations_in_the_sidebar(tmp_path):
    """Threads created before this existed, and threads the owner has left,
    both need picking up on boot."""
    store = Store.open(tmp_path / "t.sqlite3")
    inbox = DiscordInbox(FakeGateway(), store, owner_user_id=42)
    tid, _ = await inbox.ensure_thread(SNAP)
    inbox.gateway.members.clear()
    inbox._in_sidebar.clear()
    assert await inbox.sync_sidebar([tid]) == (1, 0)
    assert (tid, 42) in inbox.gateway.members

@pytest.mark.asyncio
async def test_only_the_most_recent_conversations_stay_in_the_sidebar(tmp_path):
    """Sixteen threads in the sidebar is a wall. The owner stays a member of
    only the most recently active few; Discord orders those by recency itself."""
    store = Store.open(tmp_path / "t.sqlite3")
    inbox = DiscordInbox(FakeGateway(), store, owner_user_id=42, sidebar_limit=3)
    ordered = [100, 200, 300, 400, 500]
    await inbox.sync_sidebar(ordered)
    assert inbox.gateway.archived == {400, 500}

@pytest.mark.asyncio
async def test_the_sidebar_follows_activity_as_it_changes(tmp_path):
    store = Store.open(tmp_path / "t.sqlite3")
    inbox = DiscordInbox(FakeGateway(), store, owner_user_id=42, sidebar_limit=2)
    await inbox.sync_sidebar([100, 200, 300])
    assert inbox.gateway.archived == {300}
    # 300 gets a message and becomes the most recent
    await inbox.sync_sidebar([300, 100, 200])
    assert inbox.gateway.archived == {200}

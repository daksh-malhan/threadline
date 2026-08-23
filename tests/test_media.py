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
    # The plan wrote `IG.downloads == []`, but IG is module-level and an earlier
    # test downloads through it. What matters is that the share was not fetched.
    assert "https://instagram.com/p/abc" not in IG.downloads

def test_attachment_with_no_url_degrades_gracefully(tmp_path):
    result = download_for_discord(IG, Attachment("other", None, "unknown"), tmp_path, limit_bytes=10**9)
    assert result.path is None and result.fallback_text


# --- §9 Step 4: the cache is a staging area, never storage ---

import pytest
from datetime import datetime, timezone
from igdc.core.models import Message, Participant
from igdc.core.store import Store
from igdc.dc.inbox import DiscordInbox
from tests.test_inbox import FakeGateway

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)
SENDER = Participant("200", "sarah_k", "Sarah Kaur")


@pytest.mark.asyncio
async def test_posted_media_is_uploaded_then_deleted_from_the_cache(tmp_path):
    ig = FakeIGClient({"me_id": "1", "threads": []})
    inbox = DiscordInbox(FakeGateway(), Store.open(tmp_path / "t.sqlite3"),
                         ig=ig, media_cache_dir=tmp_path / "cache",
                         attachment_limit_bytes=10 ** 9)
    tid = await inbox.gateway.create_thread("Sarah", "igt:t1")
    msg = Message("m1", "t1", "200", TS, text="look",
                  attachments=(Attachment("photo", "https://cdn/x.jpg", "x.jpg"),))
    await inbox.post_message(tid, msg, SENDER)
    assert list((tmp_path / "cache").iterdir()) == []


@pytest.mark.asyncio
async def test_cache_is_emptied_even_when_the_discord_post_fails(tmp_path):
    class Failing(FakeGateway):
        async def post_webhook(self, *a, **kw):
            raise RuntimeError("discord is down")

    ig = FakeIGClient({"me_id": "1", "threads": []})
    inbox = DiscordInbox(Failing(), Store.open(tmp_path / "t.sqlite3"),
                         ig=ig, media_cache_dir=tmp_path / "cache",
                         attachment_limit_bytes=10 ** 9)
    msg = Message("m1", "t1", "200", TS, attachments=(Attachment("photo", "https://cdn/x.jpg", "x.jpg"),))
    with pytest.raises(RuntimeError):
        await inbox.post_message(500, msg, SENDER)
    assert list((tmp_path / "cache").iterdir()) == []


@pytest.mark.asyncio
async def test_oversized_media_posts_a_link_instead_of_a_file(tmp_path):
    ig = FakeIGClient({"me_id": "1", "threads": []})
    gateway = FakeGateway()
    inbox = DiscordInbox(gateway, Store.open(tmp_path / "t.sqlite3"),
                         ig=ig, media_cache_dir=tmp_path / "cache", attachment_limit_bytes=1)
    tid = await gateway.create_thread("Sarah", "igt:t1")
    msg = Message("m1", "t1", "200", TS, text="big one",
                  attachments=(Attachment("video", "https://cdn/big.mp4", "big.mp4"),))
    await inbox.post_message(tid, msg, SENDER)
    content = gateway.posted[-1][2]
    assert "big one" in content and "https://cdn/big.mp4" in content

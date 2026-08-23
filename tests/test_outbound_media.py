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

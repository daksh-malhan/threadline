import json
from pathlib import Path
import pytest
from igdc.ig.fake import FakeIGClient
from igdc.ig.client import InstagrapiClient
from igdc.core.pacing import Pacer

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

from igdc.ig.client import IGClient

def test_fake_satisfies_the_protocol():
    assert isinstance(FakeIGClient({"me_id": "1", "threads": []}), IGClient)


def test_no_public_method_re_enters_the_single_flight_lock():
    """`_call` holds a plain `threading.Lock`. Any method that reads another
    paced property from inside its own `_call` lambda deadlocks the worker
    thread against itself — which is exactly how `me_participant` hung the
    bridge on boot. A re-entrant acquire raises here instead of blocking, so
    the regression fails the suite rather than freezing it."""
    class NonReentrantLock:
        def __init__(self): self.held = False
        def __enter__(self):
            if self.held:
                raise AssertionError("single-flight lock acquired re-entrantly")
            self.held = True
        def __exit__(self, *exc): self.held = False

    class Stub:
        user_id = "100"
        def user_info(self, pk):
            return type("U", (), {"pk": pk, "username": "owner_handle",
                                  "full_name": "Owner Name", "profile_pic_url": "https://cdn/me"})()

    client = InstagrapiClient(Stub(), Pacer(min_gap=0.0, sleep=lambda s: None))
    client._lock = NonReentrantLock()
    assert client.me_participant().username == "owner_handle"


class _Stub:
    """Shapes instagrapi actually returns for the non-text item types that make
    up roughly a third of a real inbox."""

    def __init__(self, **kw):
        self.id, self.user_id, self.text = "9", "200", None
        self.timestamp, self.media, self.voice_media, self.clip = 1787462085, None, None, None
        self.xma_share, self.animated_media, self.reply = None, None, None
        self.__dict__.update(kw)


def test_shared_reels_are_recognised_and_linked_not_dropped():
    """Instagram renamed shared posts to `xma_*` item types. `_kind` only knew
    the old names, so every shared reel arrived with no attachment and no text
    and rendered as an unsupported message."""
    from igdc.ig.client import _attachments
    share = type("X", (), {"video_url": "https://www.instagram.com/reel/EXAMPLE1reel/",
                           "title": "watch this", "preview_url": "https://cdn/p.jpg"})()
    for item_type in ("xma_clip", "xma_media_share", "xma_story_share"):
        got = _attachments(_Stub(item_type=item_type, xma_share=share))
        assert len(got) == 1, item_type
        assert got[0].kind == "share"
        assert got[0].url == "https://www.instagram.com/reel/EXAMPLE1reel/"
        assert got[0].caption == "watch this"


def test_gifs_arrive_as_a_downloadable_video():
    from igdc.ig.client import _attachments
    item = _Stub(item_type="animated_media",
                 animated_media={"id": "g1", "images": {"fixed_height": {"mp4": "https://cdn/g.mp4"}}})
    got = _attachments(item)
    assert len(got) == 1 and got[0].kind == "video" and got[0].url == "https://cdn/g.mp4"


def test_system_action_log_entries_are_never_mirrored():
    """`action_log` is Instagram's own bookkeeping — "liked a message", "you
    called". Mirroring it posts a row with nothing in it."""
    class Stub:
        user_id = "100"
        def direct_messages(self, thread_id, amount=25):
            return [_Stub(item_type="action_log", id="a1"),
                    _Stub(item_type="text", id="t1", text="hello")]
    client = InstagrapiClient(Stub(), Pacer(min_gap=0.0, sleep=lambda s: None))
    msgs = client.fetch_messages("t1")
    assert [m.item_id for m in msgs] == ["t1"]


def test_voice_notes_resolve_to_a_downloadable_audio_file():
    """`_attachments` looked for `item.voice_media`, but instagrapi puts the
    payload on `item.media` and exposes the url as `audio_url` — so every voice
    note arrived with no attachment at all."""
    from igdc.ig.client import _attachments
    media = type("M", (), {"media_type": 11, "audio_url": "https://cdn/v.m4a",
                           "video_url": None, "thumbnail_url": None})()
    got = _attachments(_Stub(item_type="voice_media", media=media))
    assert len(got) == 1 and got[0].kind == "voice" and got[0].url == "https://cdn/v.m4a"


def test_disappearing_photos_resolve_through_visual_media():
    from igdc.ig.client import _attachments
    item = _Stub(item_type="raven_media", visual_media={"media": {
        "media_type": 1,
        "image_versions2": {"candidates": [{"url": "https://cdn/raven.jpg"}]}}})
    got = _attachments(item)
    assert len(got) == 1 and got[0].kind == "photo" and got[0].url == "https://cdn/raven.jpg"


def test_disappearing_videos_prefer_the_video_url():
    from igdc.ig.client import _attachments
    item = _Stub(item_type="raven_media", visual_media={"media": {
        "media_type": 2,
        "video_versions": [{"url": "https://cdn/raven.mp4"}],
        "image_versions2": {"candidates": [{"url": "https://cdn/thumb.jpg"}]}}})
    got = _attachments(item)
    assert got[0].kind == "video" and got[0].url == "https://cdn/raven.mp4"


def test_payload_free_events_are_described_in_words():
    """`video_call_event` and friends carry no text and no media at all. There
    is nothing to render, so say what happened instead of posting a blank row."""
    from igdc.ig.client import _message
    for item_type, expected in [("video_call_event", "video call"),
                                ("xma_reel_mention", "reel")]:
        msg = _message(_Stub(item_type=item_type), "t1", "100")
        assert expected in msg.text.lower(), item_type


def test_unavailable_posts_say_why():
    from igdc.ig.client import _message
    item = _Stub(item_type="placeholder",
                 placeholder={"title": "Post unavailable", "message": "This post is unavailable."})
    assert "unavailable" in _message(item, "t1", "100").text.lower()


def test_an_unknown_future_item_type_names_itself():
    """Instagram adds item types without warning. An unhandled one must name
    itself so the gap is diagnosable from the Discord thread, rather than
    rendering as an anonymous 'unsupported message'."""
    from igdc.ig.client import _message
    assert "brand_new_type" in _message(_Stub(item_type="brand_new_type"), "t1", "100").text


def test_shares_fall_back_to_raw_xma_when_the_share_object_is_missing():
    """Some shares arrive with `xma_share` empty and everything in `raw_xma`,
    which is keyed by item type and holds a single entry."""
    from igdc.ig.client import _attachments
    item = _Stub(item_type="xma_clip", raw_xma={"xma_clip": [{
        "target_url": "https://www.instagram.com/reel/ABC/", "title_text": "a reel"}]})
    got = _attachments(item)
    assert len(got) == 1 and got[0].kind == "share"
    assert got[0].url == "https://www.instagram.com/reel/ABC/" and got[0].caption == "a reel"


def test_an_expired_share_says_what_instagram_says():
    from igdc.ig.client import _message
    item = _Stub(item_type="xma_story_share", raw_xma={"xma_story_share": [{
        "target_url": None, "preview_url": None, "caption_body_text": "Story unavailable"}]})
    assert "Story unavailable" in _message(item, "t1", "100").text


def test_a_share_with_no_link_at_all_is_named_by_kind():
    from igdc.ig.client import _message
    assert "profile" in _message(_Stub(item_type="xma_profile"), "t1", "100").text.lower()


def test_an_expired_disappearing_photo_says_so():
    from igdc.ig.client import _message
    text = _message(_Stub(item_type="raven_media", visual_media={}), "t1", "100").text
    assert "disappearing" in text.lower()


def test_share_links_are_stripped_of_tracking_query_strings():
    """Instagram's permalinks arrive with `?id=...&is_sponsored=false&...`
    trailing them, which is most of the visible line in Discord."""
    from igdc.ig.client import _attachments
    share = type("X", (), {
        "video_url": "https://www.instagram.com/reel/EXAMPLE2reel/?id=12345&is_sponsored=false",
        "title": None, "preview_url": None})()
    got = _attachments(_Stub(item_type="xma_clip", xma_share=share))
    assert got[0].url == "https://www.instagram.com/reel/EXAMPLE2reel/"


def test_non_instagram_links_are_left_exactly_as_they_are():
    """Only instagram.com permalinks are cleaned — a CDN url needs its query
    string to fetch at all."""
    from igdc.core.models import clean_share_url as _clean_share_url
    cdn = "https://scontent.cdninstagram.com/v/t51.jpg?stp=dst&oh=00_AQE&oe=6A91"
    assert _clean_share_url(cdn) == cdn

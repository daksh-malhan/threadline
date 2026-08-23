"""Gateway-level tests for the pieces FakeGateway cannot model.

The fake records a marker string and accepts any content; Discord enforces the
2000-character limit and decides what a human actually sees.
"""
from igdc.dc.bot import _chunks, _webhook_name, marker_of
from igdc.dc.markers import hide_marker


class Msg:
    """The two shapes `marker_of` has to read: a modern hidden marker, and a
    legacy embed footer from before markers moved into the content."""

    def __init__(self, content="", footer=None):
        self.content = content
        self.embeds = [_Embed(footer)] if footer is not None else []


class _Embed:
    def __init__(self, footer):
        self.footer = type("F", (), {"text": footer})()


def test_content_under_the_limit_is_one_chunk():
    assert _chunks("hello") == ["hello"]


def test_long_content_is_split_under_the_discord_limit():
    chunks = _chunks("x" * 4500)
    assert len(chunks) == 3
    assert all(len(c) <= 2000 for c in chunks)


def test_reserved_marker_room_keeps_the_final_chunk_sendable():
    """The hidden marker is appended to the last chunk. Without reserving room
    for it, a full-length message plus its marker exceeds 2000 characters and
    Discord rejects the whole send."""
    hidden = hide_marker("<message-marker>@1787462085")
    chunks = _chunks("x" * 4500, reserve=len(hidden))
    assert all(len(c) <= 2000 - len(hidden) for c in chunks)
    assert len(chunks[-1] + hidden) <= 2000


def test_marker_is_read_from_hidden_content():
    assert marker_of(Msg(content="hey" + hide_marker("igm:m1@123"))) == "igm:m1@123"


def test_marker_falls_back_to_a_legacy_embed_footer():
    """Every message posted before this change carries its marker in an embed.
    Discord is the system of record for those too, so they must still resolve."""
    assert marker_of(Msg(content="hey", footer="igm:old@1")) == "igm:old@1"


def test_unmarked_messages_report_no_marker():
    assert marker_of(Msg(content="just chatting")) == ""


def test_webhook_names_are_legal_for_discord():
    """Discord rejects any webhook name containing `clyde` or `discord`."""
    assert "discord" not in _webhook_name("discordfan").lower()
    assert "clyde" not in _webhook_name("Clyde (@clyde)").lower()
    assert len(_webhook_name("x" * 200)) <= 80


def test_paths_are_wrapped_as_discord_files(tmp_path):
    """`_collect_media` hands back Paths; discord.py needs File objects, or the
    send dies with `'PosixPath' object has no attribute 'to_dict'`."""
    from igdc.dc.bot import _as_files
    photo = tmp_path / "x.jpg"
    photo.write_bytes(b"jpeg-bytes")
    files = _as_files([photo])
    assert len(files) == 1
    assert files[0].filename == "x.jpg"


def test_no_media_means_no_files(tmp_path):
    from igdc.dc.bot import _as_files
    assert _as_files(None) == []
    assert _as_files([]) == []


def test_the_bridges_own_notices_do_not_burn_an_identity_slot():
    """Backfill and notices post as `igdc`. Giving them a dedicated webhook
    would spend one of the twelve slots meant for real people."""
    assert _webhook_name("sarah_k") != "igdc"

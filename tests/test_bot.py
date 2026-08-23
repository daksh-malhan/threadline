"""Gateway-level tests for the pieces FakeGateway cannot model.

The fake records a footer string; Discord validates the actual embed. A
backfill posts with no marker, and an embed whose only field is an empty
footer is rejected with `400 Invalid Form Body`.
"""
from igdc.dc.bot import _footer_embed, _chunks


def test_no_embed_is_built_for_an_empty_footer():
    assert _footer_embed("") is None


def test_a_marker_footer_still_produces_an_embed():
    embed = _footer_embed("igm:m1@123")
    assert embed is not None
    assert embed.footer.text == "igm:m1@123"


def test_content_under_the_limit_is_one_chunk():
    assert _chunks("hello") == ["hello"]


def test_long_content_is_split_under_the_discord_limit():
    chunks = _chunks("x" * 4500)
    assert len(chunks) == 3
    assert all(len(c) <= 2000 for c in chunks)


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

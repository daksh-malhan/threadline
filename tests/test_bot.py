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


def test_rewriting_an_old_message_moves_the_marker_out_of_sight():
    from igdc.dc.bot import rewritten_content
    from igdc.dc.markers import reveal_marker, visible_text
    out = rewritten_content("holy degen lfmao 😭", "igm:111222@1787462085")
    assert reveal_marker(out) == "igm:111222@1787462085"
    assert visible_text(out) == "holy degen lfmao 😭"


def test_rewriting_is_idempotent_so_a_rerun_is_harmless():
    """The migration walks every message in every thread. It must be safe to
    run twice — a message that already carries a hidden marker is left alone."""
    from igdc.dc.bot import rewritten_content
    from igdc.dc.markers import hide_marker
    already = "hey" + hide_marker("igm:m1@1")
    assert rewritten_content(already, "igm:m1@1") is None


def test_a_message_with_no_visible_text_gets_a_placeholder():
    """Editing a message to contain only zero-width characters leaves a row
    that looks blank and may be rejected outright."""
    from igdc.dc.bot import rewritten_content
    from igdc.dc.inbox import NOTHING_TO_SHOW
    from igdc.dc.markers import visible_text
    assert visible_text(rewritten_content("", "igm:m1@1")) == NOTHING_TO_SHOW
    # ...unless the message carries a file, which is content enough.
    assert visible_text(rewritten_content("", "igm:m1@1", has_attachments=True)) == ""


def test_unmarked_messages_are_never_touched():
    from igdc.dc.bot import rewritten_content
    assert rewritten_content("just chatting", "") is None


def test_migration_also_tidies_old_style_share_lines():
    """Shares used to post as `[shared post] <url>?id=...&is_sponsored=false`.
    Re-running the migration brings them up to the current bare-link format."""
    from igdc.dc.bot import rewritten_content
    from igdc.dc.markers import hide_marker, visible_text
    old = "[shared post] https://www.instagram.com/reel/ABC/?id=1&is_sponsored=false" \
        + hide_marker("igm:m1@1")
    assert visible_text(rewritten_content(old, "igm:m1@1")) == "https://www.instagram.com/reel/ABC/"


def test_an_old_share_caption_moves_to_its_own_line():
    from igdc.dc.bot import tidy_visible
    assert tidy_visible("[shared post] https://www.instagram.com/p/A/?x=1 — look at this") \
        == "https://www.instagram.com/p/A/\nlook at this"


def test_a_message_already_in_the_current_format_is_left_alone():
    from igdc.dc.bot import rewritten_content
    from igdc.dc.markers import hide_marker
    current = "https://www.instagram.com/reel/ABC/" + hide_marker("igm:m1@1")
    assert rewritten_content(current, "igm:m1@1") is None

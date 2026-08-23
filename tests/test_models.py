from datetime import datetime, timezone

from igdc.core.models import Participant, ThreadSnapshot


def test_label_prefers_display_name_with_handle():
    assert Participant("1", "sarah_k", "Sarah Kaur").label == "Sarah Kaur (@sarah_k)"


def test_label_falls_back_to_handle_alone():
    assert Participant("1", "sarah_k", "sarah_k").label == "@sarah_k"


def test_participant_lookup_by_id():
    snap = ThreadSnapshot(
        thread_id="t1",
        title="Sarah",
        is_group=False,
        participants=(Participant("1", "sarah_k", "Sarah"),),
        last_activity=datetime.now(timezone.utc),
    )
    assert snap.participant("1").username == "sarah_k"
    assert snap.participant("nope") is None

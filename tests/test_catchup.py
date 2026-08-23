from datetime import datetime, timedelta, timezone
import pytest
from igdc.core.router import summarise_skipped

TS = datetime(2026, 8, 23, 12, 0, tzinfo=timezone.utc)

def test_under_the_cap_nothing_is_skipped():
    msgs = list(range(10))
    keep, note = summarise_skipped(msgs, cap=50)
    assert keep == msgs and note is None

def test_over_the_cap_keeps_the_newest_and_explains_the_gap():
    msgs = list(range(120))
    keep, note = summarise_skipped(msgs, cap=50)
    assert keep == msgs[-50:]
    assert "70 older messages skipped" in note
    assert "instagram" in note.lower()

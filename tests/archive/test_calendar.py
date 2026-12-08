from datetime import UTC, datetime

from idea_markets.stance.calendar import forward_dates


def test_countdown_range_and_calendar_months():
    posted = datetime(2025, 6, 25, 0, 11, tzinfo=UTC)
    note = forward_dates("Between 137 and 857 hours left until GPT-5 drops.", posted)
    assert "2025-06-30T17:11+00:00 to 2025-07-30T17:11+00:00" in note
    jan = datetime(2024, 1, 31, tzinfo=UTC)
    assert "2024-02-29" in forward_dates("We get the model in one month.", jan)


def test_duration_requires_a_forward_reference():
    posted = datetime(2025, 7, 9, tzinfo=UTC)
    for text in ("I got access in one day", "in three hours it rose", "soon", "only weeks away"):
        assert forward_dates(text, posted) == ""

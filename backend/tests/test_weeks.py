"""Monday-to-Sunday weeks (Tech Lead decision 2026-12-10, docs/data-model.md "Weeks").

Weeks are calculated from the date, so there is no calendar table to keep up to date.
"""

from datetime import date, timedelta

import pytest

from app.core.weeks import Week, days_in_range, week_of, weeks_between


def test_week_of_a_wednesday() -> None:
    week = week_of(date(2026, 12, 9))
    assert (week.start, week.end) == (date(2026, 12, 7), date(2026, 12, 13))


def test_monday_starts_its_own_week() -> None:
    assert week_of(date(2026, 12, 7)).start == date(2026, 12, 7)


def test_sunday_belongs_to_the_week_it_ends() -> None:
    assert week_of(date(2026, 12, 13)).start == date(2026, 12, 7)


def test_week_crossing_a_year() -> None:
    week = week_of(date(2027, 1, 1))
    assert (week.start, week.end) == (date(2026, 12, 28), date(2027, 1, 3))
    assert week.label == "28 Dec 2026 – 3 Jan 2027"


def test_labels() -> None:
    assert week_of(date(2026, 12, 9)).label == "7–13 Dec 2026"
    assert week_of(date(2026, 12, 1)).label == "30 Nov – 6 Dec 2026"


def test_next_and_previous() -> None:
    week = week_of(date(2026, 12, 7))
    assert week.next().start == date(2026, 12, 14)
    assert week.previous().start == date(2026, 11, 30)


def test_weeks_between_returns_overlapping_weeks() -> None:
    weeks = weeks_between(date(2026, 11, 10), date(2026, 11, 20))
    assert [w.start for w in weeks] == [date(2026, 11, 9), date(2026, 11, 16)]


def test_weeks_between_single_day() -> None:
    assert weeks_between(date(2026, 12, 9), date(2026, 12, 9)) == [week_of(date(2026, 12, 9))]


def test_weeks_between_rejects_reversed_range() -> None:
    with pytest.raises(ValueError):
        weeks_between(date(2026, 12, 9), date(2026, 12, 1))


def test_any_year_works() -> None:
    day = date(2030, 1, 1)
    while day.year == 2030:
        week = week_of(day)
        assert week.start.weekday() == 0, day
        assert week.start <= day <= week.end
        assert all(week_of(week.start + timedelta(days=i)) == week for i in range(7))
        day += timedelta(days=1)


def test_week_start_must_be_a_monday() -> None:
    """A `Week` built by hand from a non-Monday is a bug, not a week."""
    with pytest.raises(ValueError):
        Week(date(2026, 12, 9))


# --- days_in_range: how much of a period falls in a range (MVP step 4) -------------


def test_days_in_range_counts_the_overlap() -> None:
    week = (date(2026, 12, 28), date(2027, 1, 3))  # Mon 28 Dec – Sun 3 Jan

    assert days_in_range(*week, date(2026, 12, 1), date(2027, 1, 31)) == 7
    assert days_in_range(*week, date(2026, 12, 1), date(2026, 12, 31)) == 4
    assert days_in_range(*week, date(2027, 1, 1), date(2027, 1, 31)) == 3
    assert days_in_range(*week, date(2027, 2, 1), date(2027, 2, 28)) == 0

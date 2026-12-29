"""The goal-vs-actual formulas (`app/core/gva.py`), on small hand-made numbers.

No database: these are the old national sheet's formulas (GvA = A ÷ G, GAP = A − G,
score = average GvA where the goal isn't 0) plus our rules for splitting weeks and months
by days (docs/data-page.md). 2026-11-02 and 2026-11-30 are Mondays.
"""

from datetime import date, datetime, timedelta

import pytest

from app.core.gva import (
    Recorded,
    Row,
    combine_actual,
    conversions,
    gap,
    gva,
    productivity_score,
    prorate_goal,
)
from app.models.attribute import MetricAggregation

SUM = MetricAggregation.SUM
AVERAGE = MetricAggregation.AVERAGE
LATEST = MetricAggregation.LATEST
NOV = (date(2026, 11, 1), date(2026, 11, 30))


def rec(value: float, monday: str, record_id: int = 1) -> Recorded:
    """A number recorded for one Monday-to-Sunday week."""
    start = date.fromisoformat(monday)
    return Recorded(
        value=value,
        start=start,
        end=start + timedelta(days=6),
        recorded_at=datetime(2026, 12, 1),
        id=record_id,
    )


def test_sum_splits_weeks_crossing_the_range_by_days() -> None:
    records = [rec(14, "2026-10-26"), rec(10, "2026-11-02"), rec(7, "2026-11-30")]
    assert combine_actual(records, SUM, *NOV) == 13  # 14×1/7 + 10 + 7×1/7


def test_average_is_weighted_by_days_inside() -> None:
    records = [rec(50, "2026-10-26"), rec(80, "2026-11-02")]
    assert combine_actual(records, AVERAGE, *NOV) == 76.25  # (50×1 + 80×7) ÷ 8


def test_latest_takes_the_latest_period_end() -> None:
    records = [rec(120, "2026-11-09", 1), rec(100, "2026-11-02", 2)]
    assert combine_actual(records, LATEST, *NOV) == 120


def test_latest_ties_go_to_the_latest_recorded_then_highest_id() -> None:
    first = rec(100, "2026-11-02", 1)
    second = rec(110, "2026-11-02", 2)
    assert combine_actual([second, first], LATEST, *NOV) == 110


def test_records_outside_the_range_are_ignored() -> None:
    assert combine_actual([rec(9, "2026-10-19")], SUM, *NOV) == 0
    assert combine_actual([rec(9, "2026-10-19")], AVERAGE, *NOV) is None


def test_no_records_is_zero_for_sums_and_none_otherwise() -> None:
    assert combine_actual([], SUM, *NOV) == 0
    assert combine_actual([], AVERAGE, *NOV) is None
    assert combine_actual([], LATEST, *NOV) is None


def test_sum_goal_prorates_by_days_of_each_month() -> None:
    goals = {date(2026, 11, 1): 30.0, date(2026, 12, 1): 62.0}
    assert prorate_goal(goals, SUM, date(2026, 11, 16), date(2026, 12, 15)) == 45


def test_average_goal_is_day_weighted() -> None:
    goals = {date(2026, 11, 1): 40.0, date(2026, 12, 1): 70.0}
    assert prorate_goal(goals, AVERAGE, date(2026, 11, 21), date(2026, 12, 15)) == 58


def test_latest_goal_is_the_last_month_with_one() -> None:
    goals = {date(2026, 11, 1): 100.0}
    assert prorate_goal(goals, LATEST, date(2026, 11, 16), date(2026, 12, 15)) == 100
    goals[date(2026, 12, 1)] = 120.0
    assert prorate_goal(goals, LATEST, date(2026, 11, 16), date(2026, 12, 15)) == 120


def test_months_outside_the_range_are_ignored() -> None:
    goals = {date(2026, 10, 1): 99.0, date(2026, 11, 1): 30.0}
    assert prorate_goal(goals, SUM, *NOV) == 30


def test_no_goal_months_means_no_goal() -> None:
    assert prorate_goal({}, SUM, *NOV) is None
    assert prorate_goal({}, AVERAGE, *NOV) is None
    assert prorate_goal({}, LATEST, *NOV) is None


def test_on_pace_partial_week_is_100_percent() -> None:
    """7 a week against 30 a month: Monday to Wednesday is 3 of each."""
    start, end = date(2026, 11, 2), date(2026, 11, 4)
    goal = prorate_goal({date(2026, 11, 1): 30.0}, SUM, start, end)
    actual = combine_actual([rec(7, "2026-11-02")], SUM, start, end)
    assert actual == 3
    assert goal == 3
    assert gva(goal, actual) == 1


def test_gva_and_gap() -> None:
    assert gva(10, 13) == 1.3
    assert gap(10, 13) == 3


def test_no_division_by_zero_or_a_negative_goal() -> None:
    assert gva(0, 5) is None
    assert gva(-10, 5) is None
    assert gap(-10, 5) == 15


def test_missing_values_give_none() -> None:
    assert gva(None, 5) is None
    assert gva(10, None) is None
    assert gap(None, 5) is None
    assert gap(10, None) is None


def test_productivity_score_averages_gva_where_goal_above_zero() -> None:
    rows = [
        Row("a", 10, 13, False),
        Row("b", 10, 5, False),
        Row("c", 0, 4, False),
        Row("d", None, 3, False),
        Row("pt", 10, 12, True),  # lower is better: left out
    ]
    assert productivity_score(rows) == 0.9
    assert productivity_score([Row("d", None, 3, False)]) is None
    assert productivity_score([]) is None


def test_conversions() -> None:
    rates = conversions(
        {
            "expa_ogv_open": 20,
            "expa_ogv_applied": 10,
            "expa_ogv_accepted": 5,
            "expa_ogv_approved": 0,
            "expa_ogv_realised": 0,
        }
    )
    assert [(c.product, c.from_stage, c.to_stage, c.rate) for c in rates] == [
        ("ogv", "open", "applied", 0.5),
        ("ogv", "applied", "accepted", 0.5),
        ("ogv", "accepted", "approved", 0.0),
        ("ogv", "approved", "realised", None),
    ]


def test_conversions_skip_products_with_no_numbers_and_opens_for_gt() -> None:
    rates = conversions({"expa_ogv_open": 20, "expa_ogta_applied": 4, "expa_ogta_accepted": 2})
    assert [(c.product, c.from_stage, c.to_stage, c.rate) for c in rates] == [
        ("ogta", "applied", "accepted", 0.5),
        ("ogta", "accepted", "approved", None),
        ("ogta", "approved", "realised", None),
    ]


def test_goal_and_actual_keep_full_precision_until_display() -> None:
    """Rounding a small prorated goal before dividing skews GvA (final review):
    1 a month for one day is 1/30, not 0.03, and 1/30 against 1/30 is exactly 100%."""
    day = (date(2026, 11, 2), date(2026, 11, 2))
    goal = prorate_goal({date(2026, 11, 1): 1.0}, SUM, *day)
    assert goal == pytest.approx(1 / 30)
    assert gva(goal, 1 / 30) == 1.0

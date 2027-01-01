"""Goal vs actual (GvA): the formulas behind the Data page (docs/data-page.md).

Pure functions on plain numbers, with no database, so each rule can be checked on a
small hand-made example (`tests/test_gva_maths.py`). The repository
(`app/repositories/analytics.py`) fetches records and goals and hands them to these.

The old national sheet's formulas, kept as they were:
- **GvA** = Actual ÷ Goal (1.3 means 130% of the goal).
- **GAP** = Actual − Goal.
- **Productivity Score** = the average GvA over the metrics that have a goal.

What we add, because our weeks run Monday to Sunday and a range can start or end on any
day:
- A week (or month) that crosses the range's edge counts **by its days inside the
  range**, for actuals and goals alike. So a member exactly on pace shows 100% even
  when the range ends mid-week.
- Values combine by the metric's `aggregation`: counts add up, scores are averaged,
  balances take the latest value.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core.weeks import days_in_range
from app.models.attribute import MetricAggregation


@dataclass(frozen=True)
class Recorded:
    """One stored number (a `kpi_record`) covering `[start, end]`."""

    value: float
    start: date
    end: date
    recorded_at: datetime
    id: int


@dataclass(frozen=True)
class Row:
    """One metric's goal and actual, for the Productivity Score."""

    key: str
    goal: float | None
    actual: float | None
    lower_is_better: bool


@dataclass(frozen=True)
class Conversion:
    """How many of one stage reached the next, e.g. applied → accepted = 0.5."""

    product: str
    from_stage: str
    to_stage: str
    rate: float | None


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def for_display(value: float | None) -> float | None:
    """A goal or actual rounded to 2 decimals, for showing only.

    Goals and actuals stay exact while GvA and GAP are worked out from them: rounding a
    small prorated goal first (1/30 to 0.03) would move its GvA by up to 10%.
    """
    return _round(value)


def combine_actual(
    records: Sequence[Recorded], aggregation: MetricAggregation, start: date, end: date
) -> float | None:
    """The actual for `[start, end]` from the records that overlap it.

    - `sum`: each record counts by the share of its days inside the range (a week with
      1 day inside counts 1/7 of its value).
    - `average`: the mean, each record weighted by its days inside the range.
    - `latest`: the record with the latest end; ties go to the one recorded last, then
      the highest id (the same rule as `app/repositories/kpi.py::aggregate_values`).

    With nothing recorded, a sum is 0 (the sheet's empty cells add up to 0), and an
    average or latest value is None ("no data"): there is no score to show.
    """
    inside = [(r, days_in_range(r.start, r.end, start, end)) for r in records]
    inside = [(r, days) for r, days in inside if days > 0]

    if aggregation == MetricAggregation.SUM:
        total = 0.0
        for record, days in inside:
            record_days = (record.end - record.start).days + 1
            total += record.value * days / record_days
        return total

    if not inside:
        return None

    if aggregation == MetricAggregation.AVERAGE:
        weighted = sum(record.value * days for record, days in inside)
        all_days = sum(days for _, days in inside)
        return weighted / all_days

    newest = max(inside, key=lambda pair: (pair[0].end, pair[0].recorded_at, pair[0].id))
    return newest[0].value


def prorate_goal(
    monthly: Mapping[date, float], aggregation: MetricAggregation, start: date, end: date
) -> float | None:
    """The goal for `[start, end]` from monthly goals (keyed by the 1st of the month).

    Only months that touch the range count, by their days inside it:
    - `sum`: each month's goal × its days inside ÷ its days (16–30 November is half of
      November's goal);
    - `average`: the mean of the months' goals, weighted by their days inside;
    - `latest`: the goal of the last month that has one.

    None when no month in the range has a goal: then there is nothing to compare with.
    """
    touching: list[tuple[date, float, int, int]] = []
    for month, goal in sorted(monthly.items()):
        last = _month_end(month)
        days = days_in_range(month, last, start, end)
        if days > 0:
            touching.append((month, goal, days, (last - month).days + 1))
    if not touching:
        return None

    if aggregation == MetricAggregation.SUM:
        return sum(goal * days / month_days for _, goal, days, month_days in touching)
    if aggregation == MetricAggregation.AVERAGE:
        weighted = sum(goal * days for _, goal, days, _ in touching)
        return weighted / sum(days for _, _, days, _ in touching)
    return touching[-1][1]


def _month_end(month: date) -> date:
    """The last day of `month`'s month: the day before the next month's 1st."""
    next_month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def gva(goal: float | None, actual: float | None) -> float | None:
    """Actual ÷ Goal, or None when there's no goal above 0 or no actual.

    A goal of 0 can't be divided by, and a negative goal (an NPS of −10) divided out
    gives a number that means nothing, so neither gets a GvA. GAP still works for them.
    """
    if goal is None or actual is None or goal <= 0:
        return None
    return _round(actual / goal)


def gap(goal: float | None, actual: float | None) -> float | None:
    """Actual − Goal, or None when either is missing."""
    if goal is None or actual is None:
        return None
    return _round(actual - goal)


def productivity_score(rows: Sequence[Row]) -> float | None:
    """The average GvA over the rows with a goal above 0 (the sheet's
    `AVERAGEIF(goal<>0, GvA)`).

    Lower-is-better rows are left out: their GvA above 1 is bad news, so averaging it
    with the others would hide a problem (Tech Lead, 2026-12-29). None when no row
    counts.
    """
    ratios = [
        ratio
        for row in rows
        if not row.lower_is_better and (ratio := gva(row.goal, row.actual)) is not None
    ]
    if not ratios:
        return None
    return _round(sum(ratios) / len(ratios))


# Exchange products as they appear in metric keys (`expa_<product>_<stage>`).
PRODUCT_KEYS = ("ogv", "ogta", "ogte", "ogx")
# The funnel steps shown as conversion rates. Opens are one number for every product
# (`expa_ogv_open`, docs/expa-api.md), so open → applied is only shown for oGV and oGX,
# the two whose applications that number really feeds.
_STEPS = (("applied", "accepted"), ("accepted", "approved"), ("approved", "realised"))
_OPENS_KEY = "expa_ogv_open"
_WITH_OPENS = ("ogv", "ogx")


def conversions(actuals: Mapping[str, float | None]) -> list[Conversion]:
    """Conversion rates down the exchange funnel, per product, from metric actuals.

    A product is listed when any of its own stages (applied onwards) has a number. A
    rate is None when the earlier stage is 0 or either number is missing.
    """
    result: list[Conversion] = []
    for product in PRODUCT_KEYS:
        stages = [f"expa_{product}_{stage}" for step in _STEPS for stage in step]
        if not any(actuals.get(key) is not None for key in stages):
            continue
        steps: list[tuple[str, str, str, str]] = []
        if product in _WITH_OPENS:
            steps.append(("open", "applied", _OPENS_KEY, f"expa_{product}_applied"))
        for from_stage, to_stage in _STEPS:
            steps.append(
                (from_stage, to_stage, f"expa_{product}_{from_stage}", f"expa_{product}_{to_stage}")
            )
        for from_stage, to_stage, from_key, to_key in steps:
            before, after = actuals.get(from_key), actuals.get(to_key)
            rate = None if not before or after is None else _round(after / before)
            result.append(Conversion(product, from_stage, to_stage, rate))
    return result

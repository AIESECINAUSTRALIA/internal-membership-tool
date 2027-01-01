"""Weeks: Monday to Sunday, calculated from the date.

**Decision (Tech Lead, 2026-12-10).** A week runs from Monday to Sunday, everywhere:
Tracking records one value per metric per week, and the week view scrolls week by
week. This replaced an earlier plan to copy the national sheet's month-bound weeks
(where "Jan W1" was 1–11 January), so weekly numbers won't line up with the old
sheet's. The tool replaces the sheet, so that was accepted.

Because weeks are calculated, there is **no calendar table** and nothing to add each
year.

**A week can cross a month** (Mon 28 Dec – Sun 3 Jan). Monthly figures split it by
days: 4/7 of a count goes to December and 3/7 to January. Averages are weighted by
those days, and "latest" metrics use the latest week touching the month. That rule
belongs to the rollup queries (MVP tasks 5.1 and 7.1); see docs/data-model.md,
"Weeks".

Plain dates only, no timezones. `date.weekday()` counts Monday as 0.
"""

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True, order=True)
class Week:
    """One Monday-to-Sunday week, identified by its Monday."""

    start: date

    def __post_init__(self) -> None:
        if self.start.weekday() != 0:
            raise ValueError(f"A week starts on a Monday; {self.start} is not one")

    @property
    def end(self) -> date:
        """The Sunday that ends the week (inclusive)."""
        return self.start + timedelta(days=6)

    @property
    def label(self) -> str:
        """For pickers and tables. Shows only what differs between the two ends:
        "7–13 Dec 2026", "30 Nov – 6 Dec 2026", "28 Dec 2026 – 3 Jan 2027"."""
        start, end = self.start, self.end
        if start.year != end.year:
            return f"{start.day} {start:%b %Y} – {end.day} {end:%b %Y}"
        if start.month != end.month:
            return f"{start.day} {start:%b} – {end.day} {end:%b %Y}"
        return f"{start.day}–{end.day} {end:%b %Y}"

    def next(self) -> "Week":
        return Week(self.start + timedelta(days=7))

    def previous(self) -> "Week":
        return Week(self.start - timedelta(days=7))


def week_of(day: date) -> Week:
    """The week containing `day`: the one starting on the Monday on or before it."""
    return Week(day - timedelta(days=day.weekday()))


def weeks_between(start: date, end: date) -> list[Week]:
    """Every week that overlaps `[start, end]` (both inclusive), in date order. A
    week only partly inside the range is included. Raises `ValueError` if
    `start` is after `end`, rather than quietly returning nothing."""
    if start > end:
        raise ValueError(f"The range starts ({start}) after it ends ({end})")
    weeks = []
    week = week_of(start)
    while week.start <= end:
        weeks.append(week)
        week = week.next()
    return weeks


def days_in_range(start: date, end: date, range_start: date, range_end: date) -> int:
    """How many days of the period `[start, end]` fall inside `[range_start, range_end]`
    (all inclusive); 0 if they don't overlap.

    Used to split a week (or month) that crosses a range's edge by days: Mon 28 Dec –
    Sun 3 Jan has 4 days in December and 3 in January, so 4/7 of its count goes to a
    December report.
    """
    first = max(start, range_start)
    last = min(end, range_end)
    return max((last - first).days + 1, 0)

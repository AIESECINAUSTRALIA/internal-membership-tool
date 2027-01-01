"""Unique people per exchange stage, for any date range, asked from EXPA live.

**Why live (Tech Lead, 2026-12-29):** EXPA counts people uniquely *within one call*.
Someone who applied in two weeks is in both weeks' counts, so the weekly numbers the
sync stores can't be added up into a month or a term. Only EXPA can count a whole range
at once, so the API asks it for exactly the range being viewed. One `performance_v3` call
on MC Australia returns every LC.

Answers are kept in memory for `CACHE_FOR`, so a page that many people open makes one
EXPA call, not one per view. Only aggregate counts are kept, for the whole country; who
may see which LC is applied after the cache, in the endpoint (`app/api/v1/exchange.py`).
Each API instance has its own cache: that's fine, it only saves EXPA calls.
"""

from datetime import UTC, date, datetime, timedelta

from app.services.expa_analytics import ExpaAnalyticsClient

# How long an answer is reused. An hour keeps EXPA calls rare while a number that changed
# in EXPA shows up the same morning.
CACHE_FOR = timedelta(hours=1)
# At most this many ranges are kept, so odd one-off ranges can't grow memory forever.
MAX_RANGES = 256

# {office id: {(product, stage): unique people}}
PeopleByOffice = dict[int, dict[tuple[str, str], int]]


def people_by_office(
    client: ExpaAnalyticsClient, national_office: int, start: date, end: date
) -> PeopleByOffice:
    """Unique people per product and stage, for every office, in `[start, end]`.

    Opens are left out: EXPA has no people count for them. A cell EXPA left out means
    nobody, so 0. Raises `ExpaAnalyticsError` (with a safe message) if EXPA fails.
    """
    return {
        office: {
            (count.product, count.stage): count.people or 0
            for count in counts
            if count.stage != "open"
        }
        for office, counts in client.funnel(national_office, start, end).items()
    }


class PeopleCache:
    """Remembers `people_by_office` answers per (start, end) for `CACHE_FOR`."""

    def __init__(self) -> None:
        self._entries: dict[tuple[date, date], tuple[datetime, PeopleByOffice]] = {}

    def now(self) -> datetime:
        """The current time. A method so tests can move the clock."""
        return datetime.now(UTC)

    def get(self, start: date, end: date) -> tuple[datetime, PeopleByOffice] | None:
        """(when it was fetched, the answer), or None if not kept or too old."""
        entry = self._entries.get((start, end))
        if entry is None or self.now() - entry[0] > CACHE_FOR:
            return None
        return entry

    def put(self, start: date, end: date, answer: PeopleByOffice) -> datetime:
        """Keep an answer; returns the time it's stamped with. Old ones are dropped first."""
        now = self.now()
        self._entries = {
            key: entry for key, entry in self._entries.items() if now - entry[0] <= CACHE_FOR
        }
        if len(self._entries) >= MAX_RANGES:
            oldest = min(self._entries, key=lambda key: self._entries[key][0])
            del self._entries[oldest]
        self._entries[(start, end)] = (now, answer)
        return now

    def clear(self) -> None:
        self._entries.clear()

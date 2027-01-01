"""`make expa-sync`: copy EXPA's exchange numbers into the database (MVP step 4).

What it does, for a date range (by default the previous and the current LC term):

1. For every Monday–Sunday week, one `performance_v3` call on the MC's office. EXPA
   answers with the national total and one block per LC, every product's funnel.
2. For every month, per office (the MC included): one `conversion_v2` call for all
   products (sign-ups and all-products process times), then one per product (7, 8, 9)
   for that product's process times.
3. **Only then** writes, in one transaction: each covered week's and month's rows are
   replaced for every LC with an EXPA office id. If any call fails, nothing is written.

Counts and days only; no personal data. The token comes from `EXPA_ACCESS_TOKEN` and is
never printed (see `app/services/expa_analytics.py`). How to run it and what the numbers
mean: `docs/exchange-data.md`. What EXPA returns: `docs/expa-api.md`.
"""

import argparse
import calendar
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.weeks import weeks_between
from app.db.session import SessionLocal
from app.models.org import LC, LCType, Term
from app.repositories.exchange import CountRow, MonthlyRow, replace_counts, replace_monthly
from app.repositories.kpi import month_starts
from app.services.expa_analytics import (
    ALL,
    PRODUCTS,
    STAGES,
    ExpaAnalyticsClient,
    ExpaAnalyticsError,
    StageCount,
)

# Print a progress line every this many EXPA calls: a default run makes about 300.
PROGRESS_EVERY = 25


class SyncError(Exception):
    """The sync can't start (nothing to sync against). Safe to print."""


@dataclass
class SyncSummary:
    """What one sync did (or, with `dry_run`, would have done)."""

    weeks: int
    months: int
    lcs: int
    skipped_offices: int
    calls: int
    dry_run: bool
    # Short codes (or names) of LCs whose office id never appeared in EXPA's answer:
    # most likely a wrong `lc.expa_office_id`. Their numbers are stored as 0.
    missing_lcs: list[str] = field(default_factory=list)

    def line(self) -> str:
        text = (
            f"{self.weeks} weeks, {self.months} months, {self.lcs} LCs + Australia, "
            f"{self.calls} EXPA calls, {self.skipped_offices} offices not in the tool"
        )
        return text + (" (dry run: nothing saved)" if self.dry_run else "")


def default_range(terms: Sequence[Term], today: date) -> tuple[date, date] | None:
    """From the start of the previous LC term to today (Tech Lead, 2026-12-29).

    Only LC-level terms count (`level` 'lc', or NULL for terms made before levels
    existed): MC terms overlap them. None if no LC term covers today.
    """
    lc_terms = sorted((t for t in terms if t.level in ("lc", None)), key=lambda t: t.start_date)
    current = next((t for t in lc_terms if t.start_date <= today <= t.end_date), None)
    if current is None:
        return None
    earlier = [t for t in lc_terms if t.end_date < current.start_date]
    start = earlier[-1].start_date if earlier else current.start_date
    return start, today


def sync(
    session: Session,
    client: ExpaAnalyticsClient,
    *,
    start: date,
    end: date,
    today: date,
    dry_run: bool = False,
    progress: Callable[[str], None] = print,
) -> SyncSummary:
    """Fetch every week and month in `[start, end]` (none after today), then store them.

    Raises `ExpaAnalyticsError` (nothing written) if any EXPA call fails, and
    `SyncError` if the database has no MC with an EXPA office id.
    """
    offices = {
        lc.expa_office_id: lc
        for lc in session.execute(select(LC).where(LC.expa_office_id.is_not(None))).scalars()
        if lc.expa_office_id is not None
    }
    national = next((office for office, lc in offices.items() if lc.type == LCType.MC), None)
    if national is None:
        raise SyncError("No MC with an EXPA office id (lc.expa_office_id); nothing to sync.")

    last = min(end, today)
    weeks = [week for week in weeks_between(start, last) if week.start <= today]
    months = month_starts(start, last)
    calls = 0

    def counted() -> None:
        nonlocal calls
        calls += 1
        if calls % PROGRESS_EVERY == 0:
            progress(f"  {calls} EXPA calls so far…")

    # 1. The funnel, week by week. Every LC gets every cell: 0 where EXPA had nothing.
    count_rows: list[CountRow] = []
    seen: set[int] = set()
    skipped: set[int] = set()
    for week in weeks:
        blocks = client.funnel(national, week.start, week.end)
        counted()
        seen.update(blocks)
        skipped.update(office for office in blocks if office not in offices)
        for office, lc in offices.items():
            counts = {(c.product, c.stage): c for c in blocks.get(office, [])}
            count_rows.extend(
                _count_row(lc.id, week.start, counts.get(cell), *cell) for cell in _ALL_CELLS
            )

    # 2. Sign-ups and process times, month by month and office by office.
    monthly_rows: list[MonthlyRow] = []
    for month in months:
        month_end = month.replace(day=calendar.monthrange(month.year, month.month)[1])
        for office, lc in offices.items():
            overall = client.month(office, month, month_end, product_id=None)
            counted()
            monthly_rows.append(MonthlyRow(lc.id, month, ALL, "sign_ups", overall.sign_ups))
            monthly_rows.extend(
                MonthlyRow(lc.id, month, ALL, measure, days)
                for measure, days in overall.times.items()
            )
            for product_id, product in PRODUCTS.items():
                figures = client.month(office, month, month_end, product_id=product_id)
                counted()
                monthly_rows.extend(
                    MonthlyRow(lc.id, month, product, measure, days)
                    for measure, days in figures.times.items()
                )

    # 3. Everything fetched: now write (in the caller's transaction).
    if not dry_run:
        now = datetime.now(UTC)
        lc_ids = {lc.id for lc in offices.values()}
        replace_counts(session, lc_ids, [w.start for w in weeks], count_rows, now)
        replace_monthly(session, lc_ids, months, monthly_rows, now)

    missing = [
        lc.short_code or lc.name
        for office, lc in offices.items()
        if office not in seen and office != national
    ]
    return SyncSummary(
        weeks=len(weeks),
        months=len(months),
        lcs=sum(1 for lc in offices.values() if lc.type == LCType.LC),
        skipped_offices=len(skipped),
        calls=calls,
        dry_run=dry_run,
        missing_lcs=sorted(missing),
    )


# Every (product, stage) an LC has a row for each week: the shared opens, then each
# product's stages after opens.
_ALL_CELLS: list[tuple[str, str]] = [(ALL, "open")] + [
    (product, stage) for product in PRODUCTS.values() for stage in STAGES if stage != "open"
]


def _count_row(
    lc_id: int, week_start: date, count: StageCount | None, product: str, stage: str
) -> CountRow:
    if count is None:
        return CountRow(lc_id, week_start, product, stage, 0, None)
    return CountRow(lc_id, week_start, product, stage, count.applications, count.people)


def _http_client() -> httpx.Client:
    """One connection for the whole run. A function so tests can replace it."""
    return httpx.Client(timeout=30)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy EXPA's exchange numbers (counts only).")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="end", type=date.fromisoformat, help="YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and report, save nothing")
    args = parser.parse_args(argv)

    settings = get_settings()
    token = settings.expa_access_token.get_secret_value().strip()
    if not token:
        print("EXPA_ACCESS_TOKEN is not set. See docs/exchange-data.md for how to get one.")
        return 1

    today = date.today()
    with SessionLocal() as session:
        start = args.start
        if start is None:
            terms = session.execute(select(Term)).scalars().all()
            found = default_range(terms, today)
            if found is None:
                print("No LC term covers today, so there's no default range: give --from.")
                return 1
            start = found[0]
        end = args.end or today
        if start > end:
            print(f"--from ({start}) is after --to ({end}).")
            return 1

        print(f"Syncing EXPA numbers from {start} to {min(end, today)}…")
        with _http_client() as http:
            client = ExpaAnalyticsClient(token, settings.expa_analytics_url, http)
            try:
                summary = sync(
                    session, client, start=start, end=end, today=today, dry_run=args.dry_run
                )
            except (ExpaAnalyticsError, SyncError) as error:
                session.rollback()
                print(f"Stopped, nothing was saved: {error}")
                return 1
        if not args.dry_run:
            session.commit()

    print(summary.line())
    if summary.missing_lcs:
        print(
            "EXPA never mentioned these LCs (check their EXPA office id); stored as 0: "
            + ", ".join(summary.missing_lcs)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

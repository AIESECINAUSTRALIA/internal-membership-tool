"""Reading and writing EXPA's exchange numbers (MVP step 4).

The tables (`app/models/exchange.py`) mirror EXPA. This module is the bridge to our
metrics: `EXPA_METRIC_SOURCES` says which stored cells each `expa_*` metric reads, so
the goal-vs-actual query (MVP 5.1) and the exchange summary never repeat that knowledge.
"""

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.weeks import days_in_range
from app.models.exchange import ExpaCount, ExpaMonthly
from app.models.org import LC
from app.services.expa_analytics import ALL, PROCESS_MEASURES, PRODUCTS, STAGES

# What `expa_monthly.measure` may hold: sign-ups (EOIs), then the process times.
MONTHLY_MEASURES: tuple[str, ...] = ("sign_ups", *PROCESS_MEASURES)


@dataclass(frozen=True)
class CountRow:
    """One `expa_count` row to store."""

    lc_id: int
    week_start: date
    product: str
    stage: str
    applications: int
    people: int | None


@dataclass(frozen=True)
class MonthlyRow:
    """One `expa_monthly` row to store. `value` None = EXPA had no data."""

    lc_id: int
    month: date
    product: str
    measure: str
    value: float | None


@dataclass(frozen=True)
class CountSource:
    """A metric that adds up `expa_count.applications` for these products at one stage."""

    products: tuple[str, ...]
    stage: str


@dataclass(frozen=True)
class MonthlySource:
    """A metric that reads one `expa_monthly` measure for one product."""

    product: str
    measure: str


# --- The map from our metric keys to the stored cells ---------------------------
# Metric keys are `expa_<function>_<stage>` and `expa_<function>_<time>` (seed_metrics.py).
# oGX is an LC that runs every product under one function, so it reads all of them.

_COUNT_PRODUCTS: dict[str, tuple[str, ...]] = {
    "ogv": ("GV",),
    "ogta": ("GTa",),
    "ogte": ("GTe",),
    "ogx": ("GV", "GTa", "GTe"),
}
# Process times can't be added up across products, so oGX reads EXPA's own
# all-products figure instead of averaging three averages.
_TIME_PRODUCT: dict[str, str] = {"ogv": "GV", "ogta": "GTa", "ogte": "GTe", "ogx": ALL}
_FUNNEL_STAGES = (
    "applied",
    "accepted",
    "approved",
    "approval_broken",
    "realised",
    "realisation_broken",
    "finished",
    "completed",
)
_TIME_MEASURES: dict[str, str] = {
    "pt_open_app": "open_to_applied",
    "pt_app_acc": "applied_to_accepted",
    "pt_acc_apd": "accepted_to_approved",
}


def _build_sources() -> dict[str, CountSource | MonthlySource]:
    sources: dict[str, CountSource | MonthlySource] = {
        # One number for all products: EXPA doesn't split opens or sign-ups.
        "expa_ogv_open": CountSource((ALL,), "open"),
        "expa_eoi": MonthlySource(ALL, "sign_ups"),
    }
    for function, products in _COUNT_PRODUCTS.items():
        for stage in _FUNNEL_STAGES:
            sources[f"expa_{function}_{stage}"] = CountSource(products, stage)
        for time, measure in _TIME_MEASURES.items():
            sources[f"expa_{function}_{time}"] = MonthlySource(_TIME_PRODUCT[function], measure)
    return sources


EXPA_METRIC_SOURCES: dict[str, CountSource | MonthlySource] = _build_sources()


# --- Writing (the sync) -----------------------------------------------------------


def replace_counts(
    session: Session,
    lc_ids: set[int],
    weeks: Iterable[date],
    rows: list[CountRow],
    synced_at: datetime,
) -> int:
    """Replace the stored counts for these LCs and weeks with `rows`. Returns how many
    rows were written.

    Delete-then-insert rather than upsert: a stage EXPA no longer reports for a week must
    disappear too, not keep last sync's number. Other LCs and weeks are untouched. Runs in
    the caller's transaction, so a failed sync leaves nothing half-written.
    """
    session.execute(
        delete(ExpaCount).where(ExpaCount.lc_id.in_(lc_ids), ExpaCount.week_start.in_(list(weeks)))
    )
    session.add_all(
        ExpaCount(
            lc_id=row.lc_id,
            week_start=row.week_start,
            product=row.product,
            stage=row.stage,
            applications=row.applications,
            people=row.people,
            synced_at=synced_at,
        )
        for row in rows
    )
    session.flush()
    return len(rows)


def replace_monthly(
    session: Session,
    lc_ids: set[int],
    months: Iterable[date],
    rows: list[MonthlyRow],
    synced_at: datetime,
) -> int:
    """Replace the stored monthly figures for these LCs and months, as `replace_counts`."""
    session.execute(
        delete(ExpaMonthly).where(
            ExpaMonthly.lc_id.in_(lc_ids), ExpaMonthly.month.in_(list(months))
        )
    )
    session.add_all(
        ExpaMonthly(
            lc_id=row.lc_id,
            month=row.month,
            product=row.product,
            measure=row.measure,
            value=Decimal(str(row.value)) if row.value is not None else None,
            synced_at=synced_at,
        )
        for row in rows
    )
    session.flush()
    return len(rows)


# --- Reading (the exchange summary) ---------------------------------------------


@dataclass(frozen=True)
class OfficeSummary:
    """One LC's (or Australia's) exchange numbers for a date range.

    - `funnel`: applications per (product, stage), every product and stage after opens.
    - `opens`, `sign_ups`: one number for all products (EXPA doesn't split them).
    - `process_times`: days per (product, measure), products GV/GTa/GTe and ALL; None
      when EXPA had no data in the range.
    """

    lc: LC
    funnel: dict[tuple[str, str], int]
    opens: int
    sign_ups: int
    process_times: dict[tuple[str, str], float | None]


def summary(session: Session, lcs: Sequence[LC], start: date, end: date) -> list[OfficeSummary]:
    """The exchange numbers of these LCs for `[start, end]`, in the order given.

    - **A stored period only covers the days up to its sync** (`synced_at`): the current
      week or month is partial. Each one counts over the days it covers, so a range
      ending today gets all of this week's numbers so far, not 2/7 of them.
    - Weekly counts: a week crossing the range's edge counts by days (×days inside ÷ 7),
      the rule the goal-vs-actual query uses too (docs/data-model.md, "Weeks"). Totals
      are rounded to whole applications at the end.
    - Monthly sign-ups: prorated by days of the month inside the range.
    - Process times: averaged over the months touched, weighted by their days inside
      the range, skipping months with no data.
    Only `applications` are summed, never `people` (unique per week only).
    """
    lc_ids = [lc.id for lc in lcs]
    counts: dict[int, dict[tuple[str, str], float]] = {lc_id: {} for lc_id in lc_ids}
    count_rows = session.execute(
        select(ExpaCount).where(
            ExpaCount.lc_id.in_(lc_ids),
            ExpaCount.week_start >= start - timedelta(days=6),
            ExpaCount.week_start <= end,
        )
    ).scalars()
    for row in count_rows:
        first, last = _covered(row.week_start, row.week_start + timedelta(days=6), row.synced_at)
        share = days_in_range(first, last, start, end) / ((last - first).days + 1)
        cell = (row.product, row.stage)
        counts[row.lc_id][cell] = counts[row.lc_id].get(cell, 0.0) + row.applications * share

    sign_ups: dict[int, float] = {lc_id: 0.0 for lc_id in lc_ids}
    # (lc, product, measure) -> [sum of days × weight, sum of weights]
    times: dict[tuple[int, str, str], list[float]] = {}
    monthly_rows = session.execute(
        select(ExpaMonthly).where(
            ExpaMonthly.lc_id.in_(lc_ids),
            ExpaMonthly.month >= start.replace(day=1),
            ExpaMonthly.month <= end,
        )
    ).scalars()
    for monthly in monthly_rows:
        if monthly.value is None:
            continue
        month_days = calendar.monthrange(monthly.month.year, monthly.month.month)[1]
        first, last = _covered(
            monthly.month, monthly.month.replace(day=month_days), monthly.synced_at
        )
        covered_days = (last - first).days + 1
        inside = days_in_range(first, last, start, end)
        if monthly.measure == "sign_ups":
            sign_ups[monthly.lc_id] += float(monthly.value) * inside / covered_days
        else:
            total = times.setdefault((monthly.lc_id, monthly.product, monthly.measure), [0.0, 0.0])
            total[0] += float(monthly.value) * inside
            total[1] += inside

    def average(lc_id: int, product: str, measure: str) -> float | None:
        total = times.get((lc_id, product, measure))
        return round(total[0] / total[1], 2) if total and total[1] else None

    return [
        OfficeSummary(
            lc=lc,
            funnel={
                (product, stage): round(counts[lc.id].get((product, stage), 0.0))
                for product in PRODUCTS.values()
                for stage in STAGES
                if stage != "open"
            },
            opens=round(counts[lc.id].get((ALL, "open"), 0.0)),
            sign_ups=round(sign_ups[lc.id]),
            process_times={
                (product, measure): average(lc.id, product, measure)
                for product in (*PRODUCTS.values(), ALL)
                for measure in PROCESS_MEASURES
            },
        )
        for lc in lcs
    ]


def _covered(first: date, last: date, synced_at: datetime) -> tuple[date, date]:
    """The days a stored period really holds numbers for: from its first day to its
    last, or to the day it was synced if that came first (the current week or month).

    The sync's "today" and `synced_at` are both UTC (`docs/exchange-data.md`). Never
    shorter than one day.
    """
    return first, max(first, min(last, synced_at.date()))


def metric_values(office: OfficeSummary) -> dict[str, float | None]:
    """One office's EXPA numbers as metric values, for every key in `EXPA_METRIC_SOURCES`.

    This is how EXPA numbers reach the Data page's goal-vs-actual tables: a count adds up
    its products at one stage (oGX reads all three), opens and sign-ups are one number for
    every product, and a process time is EXPA's figure for that product (None when EXPA
    had no data in the range).
    """
    values: dict[str, float | None] = {}
    for key, source in EXPA_METRIC_SOURCES.items():
        if isinstance(source, CountSource):
            if source.stage == "open":
                values[key] = office.opens
            else:
                values[key] = sum(office.funnel[(p, source.stage)] for p in source.products)
        elif source.measure == "sign_ups":
            values[key] = office.sign_ups
        else:
            values[key] = office.process_times[(source.product, source.measure)]
    return values


def last_synced_at(session: Session) -> datetime | None:
    """When EXPA numbers were last stored, or None if never."""
    return session.execute(select(func.max(ExpaCount.synced_at))).scalar_one_or_none()

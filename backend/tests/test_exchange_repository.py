"""The stored EXPA numbers and the map from our metrics to them (MVP step 4)."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.exchange import ExpaCount, ExpaMonthly
from app.models.org import LC
from app.repositories.exchange import (
    EXPA_METRIC_SOURCES,
    MONTHLY_MEASURES,
    CountRow,
    CountSource,
    MonthlyRow,
    MonthlySource,
    replace_counts,
    replace_monthly,
)
from app.seeds.seed_metrics import METRICS
from app.services.expa_analytics import ALL, PRODUCTS, STAGES
from tests.helpers import make_lc

WEEK_1 = date(2026, 12, 7)
WEEK_2 = date(2026, 12, 14)
NOW = datetime(2026, 12, 29, tzinfo=UTC)


# --- The map (no database) ------------------------------------------------------


def test_every_expa_metric_has_a_source() -> None:
    expa_keys = {metric.key for metric in METRICS if metric.key.startswith("expa_")}

    assert set(EXPA_METRIC_SOURCES) == expa_keys


def test_every_source_names_a_known_cell() -> None:
    products = set(PRODUCTS.values()) | {ALL}
    for key, source in EXPA_METRIC_SOURCES.items():
        if isinstance(source, CountSource):
            assert source.stage in STAGES, key
            assert set(source.products) <= products, key
        else:
            assert source.measure in MONTHLY_MEASURES, key
            assert source.product in products, key


def test_ogx_sources_cover_all_three_products() -> None:
    assert EXPA_METRIC_SOURCES["expa_ogx_approved"] == CountSource(("GV", "GTa", "GTe"), "approved")
    assert EXPA_METRIC_SOURCES["expa_ogx_pt_app_acc"] == MonthlySource(ALL, "applied_to_accepted")
    assert EXPA_METRIC_SOURCES["expa_ogta_realised"] == CountSource(("GTa",), "realised")
    assert EXPA_METRIC_SOURCES["expa_ogv_open"] == CountSource((ALL,), "open")
    assert EXPA_METRIC_SOURCES["expa_eoi"] == MonthlySource(ALL, "sign_ups")


# --- Storing --------------------------------------------------------------------


@pytest.fixture
def lcs(db_session: Session) -> tuple[LC, LC]:
    return make_lc(db_session, name="Test Exchange A"), make_lc(db_session, name="Test Exchange B")


def _count_rows(db: Session, lc: LC) -> dict[tuple[date, str, str], int]:
    rows = db.execute(select(ExpaCount).where(ExpaCount.lc_id == lc.id)).scalars()
    return {(r.week_start, r.product, r.stage): r.applications for r in rows}


def test_replace_counts_replaces_not_adds(db_session: Session, lcs: tuple[LC, LC]) -> None:
    lc, _ = lcs
    first = [
        CountRow(lc.id, WEEK_1, "GV", "applied", 5, 4),
        CountRow(lc.id, WEEK_1, ALL, "open", 2, None),
    ]
    replace_counts(db_session, {lc.id}, [WEEK_1], first, NOW)
    # A second sync of the same week: EXPA now says 6, and no longer mentions opens.
    second = [CountRow(lc.id, WEEK_1, "GV", "applied", 6, 5)]
    inserted = replace_counts(db_session, {lc.id}, [WEEK_1], second, NOW)

    assert inserted == 1
    assert _count_rows(db_session, lc) == {(WEEK_1, "GV", "applied"): 6}


def test_replace_only_touches_the_given_lcs_and_weeks(
    db_session: Session, lcs: tuple[LC, LC]
) -> None:
    lc, other = lcs
    replace_counts(
        db_session,
        {lc.id, other.id},
        [WEEK_1, WEEK_2],
        [
            CountRow(lc.id, WEEK_1, "GV", "applied", 1, 1),
            CountRow(lc.id, WEEK_2, "GV", "applied", 2, 2),
            CountRow(other.id, WEEK_1, "GV", "applied", 3, 3),
        ],
        NOW,
    )

    replace_counts(
        db_session, {lc.id}, [WEEK_1], [CountRow(lc.id, WEEK_1, "GV", "applied", 9, 9)], NOW
    )

    assert _count_rows(db_session, lc) == {
        (WEEK_1, "GV", "applied"): 9,
        (WEEK_2, "GV", "applied"): 2,
    }
    assert _count_rows(db_session, other) == {(WEEK_1, "GV", "applied"): 3}


def test_replace_monthly_replaces_and_keeps_empty_values(
    db_session: Session, lcs: tuple[LC, LC]
) -> None:
    lc, _ = lcs
    month = date(2026, 11, 1)
    replace_monthly(
        db_session, {lc.id}, [month], [MonthlyRow(lc.id, month, ALL, "sign_ups", 14)], NOW
    )
    replace_monthly(
        db_session,
        {lc.id},
        [month],
        [
            MonthlyRow(lc.id, month, ALL, "sign_ups", 15),
            MonthlyRow(lc.id, month, "GV", "applied_to_accepted", None),
        ],
        NOW,
    )

    rows = db_session.execute(select(ExpaMonthly).where(ExpaMonthly.lc_id == lc.id)).scalars()
    stored = {(r.product, r.measure): r.value for r in rows}
    assert stored == {(ALL, "sign_ups"): 15, ("GV", "applied_to_accepted"): None}


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (dict(week_start=date(2026, 12, 8)), "ck_expa_count_monday"),
        (dict(product="GX"), "ck_expa_count_product"),
        (dict(stage="matched"), "ck_expa_count_stage"),
        (dict(applications=-1), "ck_expa_count_not_negative"),
    ],
)
def test_count_rows_are_checked(
    db_session: Session, lcs: tuple[LC, LC], row: dict[str, object], constraint: str
) -> None:
    lc, _ = lcs
    values: dict[str, object] = {
        "lc_id": lc.id,
        "week_start": WEEK_1,
        "product": "GV",
        "stage": "applied",
        "applications": 1,
        "people": 1,
        "synced_at": NOW,
        **row,
    }
    db_session.add(ExpaCount(**values))
    with pytest.raises(IntegrityError) as raised:
        db_session.flush()
    assert constraint in str(raised.value)


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (dict(month=date(2026, 11, 2)), "ck_expa_monthly_first_of_month"),
        (dict(product="GX"), "ck_expa_monthly_product"),
        (dict(measure="speed"), "ck_expa_monthly_measure"),
    ],
)
def test_monthly_rows_are_checked(
    db_session: Session, lcs: tuple[LC, LC], row: dict[str, object], constraint: str
) -> None:
    lc, _ = lcs
    values: dict[str, object] = {
        "lc_id": lc.id,
        "month": date(2026, 11, 1),
        "product": ALL,
        "measure": "sign_ups",
        "value": 3,
        "synced_at": NOW,
        **row,
    }
    db_session.add(ExpaMonthly(**values))
    with pytest.raises(IntegrityError) as raised:
        db_session.flush()
    assert constraint in str(raised.value)


def test_one_row_per_lc_week_product_and_stage(db_session: Session, lcs: tuple[LC, LC]) -> None:
    lc, _ = lcs
    for _ in range(2):
        db_session.add(
            ExpaCount(
                lc_id=lc.id,
                week_start=WEEK_1,
                product="GV",
                stage="applied",
                applications=1,
                people=1,
                synced_at=NOW,
            )
        )
    with pytest.raises(IntegrityError) as raised:
        db_session.flush()
    assert "uq_expa_count_lc_week_product_stage" in str(raised.value)


def test_metric_values_maps_expa_sources(db_session: Session, lcs: tuple[LC, LC]) -> None:
    """How the Data page reads EXPA numbers: every metric key gets a value from the summary."""
    from app.repositories.exchange import metric_values, summary

    lc, _ = lcs
    week = date(2026, 11, 2)
    rows = [
        CountRow(lc.id, week, "GV", "applied", 5, 4),
        CountRow(lc.id, week, "GTa", "applied", 2, 2),
        CountRow(lc.id, week, "GTe", "applied", 1, 1),
        CountRow(lc.id, week, ALL, "open", 7, None),
    ]
    replace_counts(db_session, {lc.id}, [week], rows, NOW)

    office = summary(db_session, [lc], week, date(2026, 11, 8))[0]
    values = metric_values(office)

    assert set(values) == set(EXPA_METRIC_SOURCES)
    assert values["expa_ogv_applied"] == 5
    assert values["expa_ogx_applied"] == 8
    assert values["expa_ogta_applied"] == 2
    assert values["expa_ogv_open"] == 7
    assert values["expa_eoi"] == 0
    assert values["expa_ogv_approved"] == 0
    assert values["expa_ogv_pt_open_app"] is None

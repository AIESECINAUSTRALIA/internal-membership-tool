"""Metrics shared across functions (`function_metric`) and how values combine
(`attribute.aggregation`). MVP task 1.2; see docs/data-model.md.

The rule for "can function F use metric M", decided in one place
(`metric_available_to`):

1. M has links in `function_metric` -> only the linked functions.
2. M has no links -> the old `attribute.function_id` rule (NULL = every function).
3. No function (a president's membership) -> only unlinked metrics shared by all.
"""

from datetime import date, datetime

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, MetricAggregation
from app.models.kpi import FunctionMetric, KpiRecord, KpiSource
from app.models.membership import Membership
from app.models.org import Function
from app.repositories.analytics import Target, series
from app.repositories.attribute import AttributeValidationError
from app.repositories.kpi import (
    metric_owners,
    metrics_for_function,
    record_kpi,
    rollup_by_function,
    set_home_chart_default,
    set_metric_functions,
)
from tests.helpers import (
    make_attribute,
    make_function,
    make_kpi_attribute,
    make_lc,
    make_membership,
    make_person,
    make_position,
    make_term,
)

PERIOD_START = date(2026, 6, 1)
PERIOD_END = date(2026, 6, 7)


def _functions(db: Session, count: int) -> list[Function]:
    return [make_function(db, key=f"test_fn_{i}", label=f"Test Function {i}") for i in range(count)]


def _link(db: Session, attribute: Attribute, *functions: Function) -> None:
    set_metric_functions(db, attribute, [f.id for f in functions])


def _membership(db: Session, function: Function | None) -> Membership:
    return make_membership(
        db,
        person=make_person(db),
        lc=make_lc(db),
        position=make_position(db),
        term=make_term(db),
        function=function,
    )


def _record(db: Session, attribute: Attribute, membership: Membership) -> KpiRecord:
    return record_kpi(
        db,
        attribute=attribute,
        membership_id=membership.id,
        value_number=1,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        source=KpiSource.SELF,
        recorded_by_membership_id=membership.id,
    )


def _keys(metrics: object) -> set[str]:
    return {m.key for m in metrics}  # type: ignore[attr-defined]


# --- Which functions can use a metric -------------------------------------------


def test_metric_linked_to_two_functions_is_available_to_both(db_session: Session) -> None:
    f1, f2 = _functions(db_session, 2)
    metric = make_kpi_attribute(db_session, key="test_shared_two")
    _link(db_session, metric, f1, f2)

    assert "test_shared_two" in _keys(metrics_for_function(db_session, f1.id))
    assert "test_shared_two" in _keys(metrics_for_function(db_session, f2.id))


def test_linked_metric_is_not_available_to_other_functions(db_session: Session) -> None:
    f1, f2, f3 = _functions(db_session, 3)
    metric = make_kpi_attribute(db_session, key="test_shared_two")
    _link(db_session, metric, f1, f2)

    assert "test_shared_two" not in _keys(metrics_for_function(db_session, f3.id))
    assert "test_shared_two" not in _keys(metrics_for_function(db_session, None))


def test_unlinked_metric_keeps_legacy_rule(db_session: Session) -> None:
    f1, f2 = _functions(db_session, 2)
    make_kpi_attribute(db_session, key="test_own", label="Test Own", function=f1)
    make_kpi_attribute(db_session, key="test_everyone", label="Test Everyone")

    assert {"test_own", "test_everyone"} <= _keys(metrics_for_function(db_session, f1.id))
    assert "test_own" not in _keys(metrics_for_function(db_session, f2.id))
    assert "test_everyone" in _keys(metrics_for_function(db_session, f2.id))
    assert "test_everyone" in _keys(metrics_for_function(db_session, None))


def test_links_override_legacy_function_id(db_session: Session) -> None:
    f1, f2 = _functions(db_session, 2)
    metric = make_kpi_attribute(db_session, key="test_moved", function=f1)
    _link(db_session, metric, f2)

    assert "test_moved" in _keys(metrics_for_function(db_session, f2.id))
    assert "test_moved" not in _keys(metrics_for_function(db_session, f1.id))


def test_set_metric_functions_replaces_links(db_session: Session) -> None:
    f1, f2, f3 = _functions(db_session, 3)
    metric = make_kpi_attribute(db_session)
    _link(db_session, metric, f1, f2)

    _link(db_session, metric, f2, f3)

    linked = db_session.execute(
        select(FunctionMetric.function_id).where(FunctionMetric.attribute_id == metric.id)
    ).scalars()
    assert set(linked) == {f2.id, f3.id}


def test_set_metric_functions_refuses_non_kpi_and_unknown_function(db_session: Session) -> None:
    (f1,) = _functions(db_session, 1)
    custom_field = make_attribute(db_session)
    metric = make_kpi_attribute(db_session)

    with pytest.raises(AttributeValidationError):
        set_metric_functions(db_session, custom_field, [f1.id])
    with pytest.raises(AttributeValidationError):
        set_metric_functions(db_session, metric, [999_999_999])


# Owners (task 1.6): a metric several functions see can be owned by one role,
# flagged on each of that role's naming variants. Only the owners' goals count.


def test_set_metric_functions_with_owners(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)
    a, b, c = _functions(db_session, 3)
    set_metric_functions(db_session, metric, [a.id, b.id, c.id], owner_ids=[a.id, b.id])

    assert metric_owners(db_session, metric.id) == {a.id, b.id}
    for function in (a, b, c):
        assert metric.key in _keys(metrics_for_function(db_session, function.id))


def test_metric_without_owner(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)
    (a,) = _functions(db_session, 1)
    _link(db_session, metric, a)
    assert metric_owners(db_session, metric.id) == set()


def test_owner_must_be_linked(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)
    a, b = _functions(db_session, 2)
    with pytest.raises(AttributeValidationError):
        set_metric_functions(db_session, metric, [a.id], owner_ids=[b.id])


def test_relinking_replaces_owners(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)
    a, b = _functions(db_session, 2)
    set_metric_functions(db_session, metric, [a.id, b.id], owner_ids=[a.id])
    set_metric_functions(db_session, metric, [a.id, b.id], owner_ids=[b.id])
    assert metric_owners(db_session, metric.id) == {b.id}

    set_metric_functions(db_session, metric, [a.id, b.id])
    assert metric_owners(db_session, metric.id) == set()


def test_duplicate_link_is_rejected_by_the_database(db_session: Session) -> None:
    (f1,) = _functions(db_session, 1)
    metric = make_kpi_attribute(db_session)
    db_session.add(FunctionMetric(function_id=f1.id, attribute_id=metric.id))
    db_session.flush()

    db_session.add(FunctionMetric(function_id=f1.id, attribute_id=metric.id))
    with pytest.raises(IntegrityError):
        db_session.flush()


# --- Recording values --------------------------------------------------------------


def test_record_kpi_refuses_metric_not_used_by_function(db_session: Session) -> None:
    f1, f2 = _functions(db_session, 2)
    metric = make_kpi_attribute(db_session)
    _link(db_session, metric, f1)
    membership = _membership(db_session, f2)

    with pytest.raises(AttributeValidationError, match="isn't tracked"):
        _record(db_session, metric, membership)

    written = db_session.execute(
        select(KpiRecord).where(KpiRecord.membership_id == membership.id)
    ).scalars()
    assert list(written) == []


def test_record_kpi_accepts_linked_metric(db_session: Session) -> None:
    (f1,) = _functions(db_session, 1)
    metric = make_kpi_attribute(db_session)
    _link(db_session, metric, f1)

    record = _record(db_session, metric, _membership(db_session, f1))

    assert record.id is not None


def test_record_kpi_without_function_only_shared_metrics(db_session: Session) -> None:
    (f1,) = _functions(db_session, 1)
    shared = make_kpi_attribute(db_session, key="test_everyone", label="Test Everyone")
    linked = make_kpi_attribute(db_session, key="test_linked", label="Test Linked")
    _link(db_session, linked, f1)
    president = _membership(db_session, None)

    assert _record(db_session, shared, president).id is not None
    with pytest.raises(AttributeValidationError):
        _record(db_session, linked, president)


def test_home_chart_default_accepts_linked_metric(db_session: Session) -> None:
    f1, f2 = _functions(db_session, 2)
    metric = make_kpi_attribute(db_session, function=f1)
    _link(db_session, metric, f2)

    set_home_chart_default(db_session, function_id=f2.id, attribute=metric)


# --- How values combine (attribute.aggregation) -------------------------------


def _metric_with(db: Session, aggregation: MetricAggregation) -> Attribute:
    metric = make_kpi_attribute(db, key=f"test_{aggregation.value}", label=f"Test {aggregation}")
    metric.aggregation = aggregation
    db.flush()
    return metric


def _value(
    db: Session, metric: Attribute, membership: Membership, value: float, period_end: date
) -> KpiRecord:
    return record_kpi(
        db,
        attribute=metric,
        membership_id=membership.id,
        value_number=value,
        period_start=period_end.replace(day=1),
        period_end=period_end,
        source=KpiSource.SELF,
        recorded_by_membership_id=membership.id,
    )


def _both_rollups(db: Session, metric: Attribute, membership: Membership) -> tuple[float, float]:
    """The November value from `rollup_by_function` and from the Data page's month series
    (`analytics.series`, which Home's chart also uses)."""
    rows = rollup_by_function(
        db,
        lc_id=membership.lc_id,
        attribute_id=metric.id,
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
    )
    by_function = {row[0]: float(row[2]) for row in rows}
    function = db.get(Function, membership.function_id)
    assert function is not None
    target = Target("function", lc_id=membership.lc_id, function_id=membership.function_id)
    _, points = series(db, target, metric, date(2026, 11, 1), date(2026, 11, 30), grain="month")
    (november,) = points
    assert november[2] is not None
    return by_function[function.key], november[2]


def _two_members(db: Session) -> tuple[Membership, Membership]:
    """Two members of the same LC and function."""
    (function,) = _functions(db, 1)
    lc, term, position = make_lc(db), make_term(db), make_position(db)
    return tuple(  # type: ignore[return-value]
        make_membership(
            db,
            person=make_person(db, email=f"test_member{i}@aiesec.net"),
            lc=lc,
            position=position,
            term=term,
            function=function,
        )
        for i in range(2)
    )


def test_aggregation_defaults_to_sum(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)
    db_session.refresh(metric)

    assert metric.aggregation == MetricAggregation.SUM


def test_database_rejects_unknown_aggregation(db_session: Session) -> None:
    metric = make_kpi_attribute(db_session)

    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE attribute SET aggregation = 'MEDIAN' WHERE id = :id"), {"id": metric.id}
        )


def test_sum_metric_adds_up(db_session: Session) -> None:
    metric = _metric_with(db_session, MetricAggregation.SUM)
    first, second = _two_members(db_session)
    _value(db_session, metric, first, 2, date(2026, 11, 7))
    _value(db_session, metric, second, 3, date(2026, 11, 14))

    assert _both_rollups(db_session, metric, first) == (5, 5)


def test_average_metric_is_not_summed(db_session: Session) -> None:
    metric = _metric_with(db_session, MetricAggregation.AVERAGE)
    first, second = _two_members(db_session)
    _value(db_session, metric, first, 40, date(2026, 11, 7))
    _value(db_session, metric, second, 60, date(2026, 11, 14))

    # Neither sums (that would be 100). `rollup_by_function` takes a plain average; the
    # Data page weights each value by its days (40 over 7 days, 60 over 14 days), the
    # rule for averages in docs/data-model.md, "Weeks".
    by_function, data_page = _both_rollups(db_session, metric, first)
    assert by_function == 50
    assert data_page == pytest.approx((40 * 7 + 60 * 14) / 21)


def test_latest_metric_takes_most_recent_period(db_session: Session) -> None:
    metric = _metric_with(db_session, MetricAggregation.LATEST)
    first, second = _two_members(db_session)
    _value(db_session, metric, first, 100, date(2026, 11, 3))
    _value(db_session, metric, second, 80, date(2026, 11, 24))

    assert _both_rollups(db_session, metric, first) == (80, 80)


def test_latest_breaks_ties_by_recorded_at(db_session: Session) -> None:
    metric = _metric_with(db_session, MetricAggregation.LATEST)
    first, second = _two_members(db_session)
    later = _value(db_session, metric, first, 7, date(2026, 11, 24))
    earlier = _value(db_session, metric, second, 9, date(2026, 11, 24))
    later.recorded_at = datetime(2026, 11, 25, 12, 0)
    earlier.recorded_at = datetime(2026, 11, 25, 9, 0)
    db_session.flush()

    assert _both_rollups(db_session, metric, first) == (7, 7)

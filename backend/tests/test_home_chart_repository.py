"""Tests for the homepage chart's repository functions (spec §2A.4,
docs/home-chart.md): the per-function default KPI. The monthly rollup was retired in
step 7: Home reads the Data page's numbers (docs/home-page.md)."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.core.permissions import home_chart_scope
from app.models.attribute import AttributeAppliesTo, AttributeDataType
from app.models.kpi import HomeChartDefault
from app.repositories.attribute import AttributeValidationError
from app.repositories.kpi import (
    month_starts,
    resolve_home_chart_kpi,
    set_home_chart_default,
)
from tests.helpers import (
    make_attribute,
    make_function,
    make_kpi_attribute,
)

# ---------------------------------------------------------------------------
# Scope by position
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("position_key", "expected"),
    [
        ("member", "team"),
        ("team_leader", "team"),
        ("lcvp", "function"),
        ("lcp", "function"),
        ("mcd", "all"),
        ("mcvp", "all"),
        ("mcp", "all"),
        # Positions the rule doesn't know get the narrowest scope, never a wider one.
        ("admin", "team"),
        ("some_future_position", "team"),
    ],
)
def test_home_chart_scope_follows_position(position_key: str, expected: str) -> None:
    assert home_chart_scope(position_key) == expected


# ---------------------------------------------------------------------------
# Default KPI per function
# ---------------------------------------------------------------------------


def test_set_default_then_replace_then_clear(db_session: Session) -> None:
    function = make_function(db_session)
    first = make_kpi_attribute(db_session, key="test_first")
    second = make_kpi_attribute(db_session, key="test_second", function=function)

    set_home_chart_default(db_session, function_id=function.id, attribute=first)
    assert resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key=None) == first

    set_home_chart_default(db_session, function_id=function.id, attribute=second)
    assert resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key=None) == second

    set_home_chart_default(db_session, function_id=function.id, attribute=None)
    assert db_session.get(HomeChartDefault, function.id) is None
    assert resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key=None) is None


def test_default_must_be_a_kpi(db_session: Session) -> None:
    function = make_function(db_session)
    not_a_kpi = make_attribute(
        db_session, applies_to=AttributeAppliesTo.MEMBERSHIP, data_type=AttributeDataType.NUMBER
    )

    with pytest.raises(AttributeValidationError, match="not a KPI"):
        set_home_chart_default(db_session, function_id=function.id, attribute=not_a_kpi)


def test_default_cannot_belong_to_another_function(db_session: Session) -> None:
    function = make_function(db_session)
    other = make_function(db_session, key="test_other", label="Test Other")
    others_kpi = make_kpi_attribute(db_session, function=other)

    with pytest.raises(AttributeValidationError, match="different function"):
        set_home_chart_default(db_session, function_id=function.id, attribute=others_kpi)


def test_default_cannot_be_inactive(db_session: Session) -> None:
    function = make_function(db_session)
    kpi = make_kpi_attribute(db_session)
    kpi.active = False

    with pytest.raises(AttributeValidationError, match="inactive"):
        set_home_chart_default(db_session, function_id=function.id, attribute=kpi)


def test_a_default_deactivated_later_counts_as_no_default(db_session: Session) -> None:
    function = make_function(db_session)
    kpi = make_kpi_attribute(db_session)
    set_home_chart_default(db_session, function_id=function.id, attribute=kpi)

    kpi.active = False
    db_session.flush()

    assert resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key=None) is None


# ---------------------------------------------------------------------------
# Picking a KPI
# ---------------------------------------------------------------------------


def test_an_explicit_pick_wins_over_the_default(db_session: Session) -> None:
    function = make_function(db_session)
    default = make_kpi_attribute(db_session, key="test_default")
    picked = make_kpi_attribute(db_session, key="test_picked", function=function)
    set_home_chart_default(db_session, function_id=function.id, attribute=default)

    resolved = resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key="test_picked")

    assert resolved == picked


def test_picking_another_functions_kpi_is_rejected(db_session: Session) -> None:
    function = make_function(db_session)
    other = make_function(db_session, key="test_other", label="Test Other")
    make_kpi_attribute(db_session, key="test_others", function=other)

    with pytest.raises(AttributeValidationError, match="not a KPI you can chart"):
        resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key="test_others")


def test_picking_an_unknown_kpi_is_rejected(db_session: Session) -> None:
    function = make_function(db_session)

    with pytest.raises(AttributeValidationError, match="not a KPI you can chart"):
        resolve_home_chart_kpi(db_session, function_id=function.id, kpi_key="test_no_such_kpi")


def test_month_starts_crosses_a_year_boundary() -> None:
    assert month_starts(date(2026, 11, 20), date(2027, 2, 3)) == [
        date(2026, 11, 1),
        date(2026, 12, 1),
        date(2027, 1, 1),
        date(2027, 2, 1),
    ]

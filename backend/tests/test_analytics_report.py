"""The Data page's report, breakdown, chart series and viewing rules (MVP step 5).

Starts from `tests/analytics_builder.py`, adding November 2026 numbers:
- `ic` records: m1 (oGV) 7, m5 (oGTa, no team) 4; goals as in `test_analytics_goals.py`
  (MU's LC goal works out to 35: oGV 20 + oGTa 15).
- An EXPA number (`expa_ogv_applied`: MU 5, Australia 40, MU LC goal 12) and a
  SONA-style number (`test_an_revenue`, inactive: m1 recorded 100), both used by oGV.
"""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, MetricAggregation
from app.models.membership import Membership
from app.models.org import ChartGroup
from app.repositories.analytics import (
    Report,
    Target,
    breakdown,
    can_view,
    default_target,
    home_metric_key,
    label,
    path,
    report,
    series,
)
from app.repositories.exchange import CountRow, replace_counts
from app.repositories.kpi import set_home_chart_default, set_metric_functions
from app.repositories.membership import build_membership_context
from app.services.expa_analytics import ALL
from tests.analytics_builder import NOV, Builder, build
from tests.helpers import make_kpi_attribute

WEEK = date(2026, 11, 2)
RANGE = (date(2026, 11, 1), date(2026, 11, 30))
SYNCED = datetime(2026, 12, 29, tzinfo=UTC)


def _metric(db: Session, key: str, *, active: bool, aggregation: MetricAggregation) -> Attribute:
    """The metric with this key, made if missing (CI is unseeded), inactive or not."""
    found = db.execute(select(Attribute).where(Attribute.key == key)).scalar_one_or_none()
    if found is None:
        found = make_kpi_attribute(db, key=key, label=f"Test An {key}")
    found.active = active
    found.aggregation = aggregation
    return found


@pytest.fixture
def b(db_session: Session) -> Builder:
    b = build(db_session)
    b.goal(b.ic, 20, function=b.ogv)
    b.goal(b.ic, 30, membership=b.m1)
    b.goal(b.ic, 20, membership=b.m2)
    b.goal(b.ic, 6, team=b.t1)
    b.goal(b.ic, 2, membership=b.m3)
    b.goal(b.ic, 3, membership=b.m4)
    b.goal(b.ic, 4, membership=b.m5)
    b.goal(b.ic, 10, lc=b.usyd)
    b.record(b.ic, b.m1, 7, WEEK)
    b.record(b.ic, b.m5, 4, WEEK)

    applied = _metric(
        db_session, "expa_ogv_applied", active=False, aggregation=MetricAggregation.SUM
    )
    set_metric_functions(db_session, applied, [b.ogv.id])
    revenue = _metric(
        db_session, "test_an_revenue", active=False, aggregation=MetricAggregation.SUM
    )
    set_metric_functions(db_session, revenue, [b.ogv.id])
    b.goal(applied, 12, lc=b.mu)
    b.record(revenue, b.m1, 100, WEEK)
    replace_counts(
        db_session,
        {b.mu.id, b.mc.id},
        [WEEK],
        [
            CountRow(b.mu.id, WEEK, "GV", "applied", 5, 4),
            CountRow(b.mc.id, WEEK, "GV", "applied", 40, 30),
            CountRow(b.mu.id, WEEK, ALL, "open", 9, None),
        ],
        SYNCED,
    )
    return b


def _report(b: Builder, target: Target) -> Report:
    return report(b.db, target, *RANGE)


def _line(lines: list, key: str):  # type: ignore[no-untyped-def]
    return next(line for line in lines if line.metric.key == key)


def _group(r: Report, function_id: int):  # type: ignore[no-untyped-def]
    return next(g for g in r.productivity if g.function.id == function_id)


MU = lambda b: Target("lc", lc_id=b.mu.id)  # noqa: E731
OGV = lambda b: Target("function", lc_id=b.mu.id, function_id=b.ogv.id)  # noqa: E731
OGTA = lambda b: Target("function", lc_id=b.mu.id, function_id=b.ogta.id)  # noqa: E731


# --- The report -------------------------------------------------------------------


def test_lc_view_groups_lc_totals_by_function(b: Builder) -> None:
    r = _report(b, MU(b))
    for function in (b.ogv, b.ogta):
        line = _line(_group(r, function.id).lines, "test_an_ic")
        assert (line.goal, line.actual, line.gva, line.gap) == (35, 11, 0.31, -24)
    assert [g.function.label for g in r.productivity] == ["Test An oGTa", "Test An oGV"]


def test_function_view_uses_the_functions_own_numbers(b: Builder) -> None:
    r = _report(b, OGV(b))
    assert [g.function.id for g in r.productivity] == [b.ogv.id]
    line = _line(r.productivity[0].lines, "test_an_ic")
    assert (line.goal, line.actual) == (20, 7)


def test_productivity_leaves_out_exchange_and_sona_numbers(b: Builder) -> None:
    keys = {line.metric.key for line in _group(_report(b, MU(b)), b.ogv.id).lines}
    assert "test_an_ic" in keys
    assert "expa_ogv_applied" not in keys
    assert "test_an_revenue" not in keys


def test_score_skips_lower_is_better(b: Builder) -> None:
    slow = make_kpi_attribute(b.db, key="test_an_slow", label="Test An Slow")
    slow.lower_is_better = True
    set_metric_functions(b.db, slow, [b.ogv.id])
    b.goal(slow, 10, lc=b.mu)
    b.record(slow, b.m1, 20, WEEK)

    group = _group(_report(b, MU(b)), b.ogv.id)
    assert _line(group.lines, "test_an_slow").gva == 2
    assert group.score == 0.31  # only test_an_ic counts


def test_performance_uses_the_lc_for_a_function_view(b: Builder) -> None:
    r = _report(b, OGV(b))
    applied = _line(r.performance, "expa_ogv_applied")
    assert (applied.goal, applied.actual) == (12, 5)
    revenue = _line(r.performance, "test_an_revenue")
    assert revenue.actual == 100
    # The latest sync anywhere (a local database may hold a real one too).
    assert r.last_synced_at is not None and r.last_synced_at >= SYNCED


def test_australia_performance_reads_the_mc_office(b: Builder) -> None:
    r = _report(b, Target("australia"))
    assert _line(r.performance, "expa_ogv_applied").actual == 40


def test_conversions_come_from_the_performance_numbers(b: Builder) -> None:
    r = _report(b, MU(b))
    first = r.conversions[0]
    assert (first.product, first.from_stage, first.to_stage) == ("ogv", "open", "applied")


def test_team_and_member_views_have_no_performance(b: Builder) -> None:
    assert _report(b, Target("team", team_id=b.t2.id)).performance == []
    assert _report(b, Target("member", membership_id=b.m1.id)).performance == []


def test_team_and_member_views_use_their_function(b: Builder) -> None:
    team = _report(b, Target("team", team_id=b.t2.id))
    assert [g.function.id for g in team.productivity] == [b.ogta.id]
    member = _report(b, Target("member", membership_id=b.m1.id))
    assert _line(member.productivity[0].lines, "test_an_ic").goal == 30


# --- The breakdown ----------------------------------------------------------------


def _rows(b: Builder, target: Target, metric: Attribute | None = None):  # type: ignore[no-untyped-def]
    return breakdown(b.db, target, metric or b.ic, *RANGE)


def test_australia_breaks_down_by_lc_without_the_mc(b: Builder) -> None:
    labels = [row_label for _, row_label, _, _ in _rows(b, Target("australia"))]
    assert "Test An MU" in labels and "Test An USYD" in labels
    assert "Test An MC" not in labels


def test_lc_breaks_down_by_function(b: Builder) -> None:
    rows = _rows(b, MU(b))
    assert [(t, lbl, n) for t, lbl, n, _ in rows] == [
        (OGTA(b), "Test An oGTa", 3),
        (OGV(b), "Test An oGV", 2),
    ]


def test_function_breaks_down_by_team_and_not_in_a_team(b: Builder) -> None:
    rows = _rows(b, OGTA(b))
    assert [(t, lbl, n) for t, lbl, n, _ in rows] == [
        (Target("team", team_id=b.t1.id), "Test An T1", 0),
        (Target("team", team_id=b.t2.id), "Test An T2", 2),
        (None, "Not in a team", 1),
    ]
    goals_and_actuals = [(line.goal, line.actual) for *_, line in rows]
    assert goals_and_actuals == [(6, 0), (5, 0), (4, 4)]


def test_team_breaks_down_by_member(b: Builder) -> None:
    rows = _rows(b, Target("team", team_id=b.t2.id))
    assert [(t, lbl) for t, lbl, _, _ in rows] == [
        (Target("member", membership_id=b.m3.id), "Test An M3"),
        (Target("member", membership_id=b.m4.id), "Test An M4"),
    ]


def test_a_member_has_no_breakdown(b: Builder) -> None:
    assert _rows(b, Target("member", membership_id=b.m1.id)) == []


def test_exchange_numbers_only_break_down_by_lc(b: Builder) -> None:
    applied = b.db.execute(
        select(Attribute).where(Attribute.key == "expa_ogv_applied")
    ).scalar_one()
    assert _rows(b, MU(b), applied) == []
    mu_row = next(r for r in _rows(b, Target("australia"), applied) if r[1] == "Test An MU")
    assert mu_row[3].actual == 5


# --- The chart --------------------------------------------------------------------


def test_series_weeks_add_up_to_the_range(b: Builder) -> None:
    grain, points = series(b.db, MU(b), b.ic, *RANGE)
    assert grain == "week"
    assert (points[0][0], points[0][1]) == (date(2026, 11, 1), date(2026, 11, 1))
    assert (points[-1][0], points[-1][1]) == (date(2026, 11, 30), date(2026, 11, 30))
    assert sum(p[3] or 0 for p in points) == pytest.approx(35, abs=0.05)
    assert sum(p[2] or 0 for p in points) == pytest.approx(11, abs=0.05)


def test_series_is_monthly_for_process_times(b: Builder) -> None:
    pt = _metric(b.db, "expa_ogv_pt_open_app", active=False, aggregation=MetricAggregation.AVERAGE)
    grain, points = series(b.db, MU(b), pt, *RANGE)
    assert grain == "month"
    assert [(p[0], p[1]) for p in points] == [RANGE]


def test_series_by_month_for_a_tracked_metric(b: Builder) -> None:
    """Home's chart (step 7): a week crossing two months is split by days, as in the tables."""
    dec, jan = date(2026, 12, 1), date(2027, 1, 1)
    b.goal(b.ic, 31, function=b.ogv, month=dec)
    b.goal(b.ic, 62, function=b.ogv, month=jan)
    b.record(b.ic, b.m1, 7, date(2026, 12, 28))  # Mon 28 Dec - Sun 3 Jan: 4 days, then 3
    grain, points = series(b.db, OGV(b), b.ic, dec, date(2027, 1, 31), grain="month")
    assert grain == "month"
    assert [(p[0], p[1]) for p in points] == [(dec, date(2026, 12, 31)), (jan, date(2027, 1, 31))]
    assert points[0][2] == pytest.approx(4) and points[1][2] == pytest.approx(3)
    assert points[0][3] == pytest.approx(31) and points[1][3] == pytest.approx(62)


def test_series_month_points_add_up_to_the_range_total(b: Builder) -> None:
    """For a tracked `sum` metric only: averages and EXPA totals (rounded per range) don't add."""
    start, end = date(2026, 10, 1), date(2026, 11, 30)
    _, points = series(b.db, MU(b), b.ic, start, end, grain="month")
    line = next(
        line for group in report(b.db, MU(b), start, end).productivity
        for line in group.lines if line.metric.id == b.ic.id
    )  # fmt: skip
    assert sum(p[2] or 0 for p in points) == pytest.approx(line.actual)


# --- The Home chart's metric (step 7) ----------------------------------------------


def test_performance_lines_name_the_view_functions_that_use_them(b: Builder) -> None:
    """Home's two-step metric picker files EXPA and SONA numbers under their functions,
    following the catalog's links: `expa_ogv_applied` is linked to oGV only."""
    r = _report(b, MU(b))
    assert r.performance_functions[_line(r.performance, "expa_ogv_applied").metric.id] == [
        b.ogv.key
    ]


def test_a_number_two_functions_use_is_filed_under_both(b: Builder) -> None:
    opens = _metric(b.db, "expa_ogv_open", active=False, aggregation=MetricAggregation.SUM)
    set_metric_functions(b.db, opens, [b.ogv.id, b.ogta.id])
    r = _report(b, MU(b))
    assert sorted(r.performance_functions[opens.id]) == sorted([b.ogv.key, b.ogta.key])


def test_each_function_group_carries_its_chart_group(b: Builder) -> None:
    """Home and the Data page use it to decide which metrics may share a chart."""
    exchange = b.db.execute(select(ChartGroup).where(ChartGroup.key == "exchange")).scalar_one()
    b.ogv.chart_group_id = exchange.id
    b.db.flush()
    r = _report(b, MU(b))
    group = _group(r, b.ogv.id).chart_group
    assert group is not None and (group.key, group.joins_any) == ("exchange", False)
    assert _group(r, b.ogta.id).chart_group is None


def test_each_function_group_names_its_home_metric(b: Builder) -> None:
    """An LC view has no single default, but each of its functions does."""
    set_home_chart_default(b.db, function_id=b.ogta.id, attribute=b.hr)
    r = _report(b, MU(b))
    assert _group(r, b.ogta.id).home_metric_key == "test_an_hr"
    assert _group(r, b.ogv.id).home_metric_key is None


def test_home_metric_is_the_functions_default(b: Builder) -> None:
    set_home_chart_default(b.db, function_id=b.ogv.id, attribute=b.ic)
    assert home_metric_key(b.db, OGV(b)) == "test_an_ic"


def test_home_metric_for_team_and_member_views_follows_their_function(b: Builder) -> None:
    set_home_chart_default(b.db, function_id=b.ogta.id, attribute=b.nps)
    assert home_metric_key(b.db, Target("team", team_id=b.t2.id)) == "test_an_nps"
    assert home_metric_key(b.db, Target("member", membership_id=b.m3.id)) == "test_an_nps"


def test_home_metric_is_none_for_lc_and_australia(b: Builder) -> None:
    set_home_chart_default(b.db, function_id=b.ogv.id, attribute=b.ic)
    assert home_metric_key(b.db, MU(b)) is None
    assert home_metric_key(b.db, Target("australia")) is None


def test_home_metric_none_when_default_no_longer_usable(b: Builder) -> None:
    set_home_chart_default(b.db, function_id=b.ogv.id, attribute=b.ic)
    b.ic.active = False  # retired after it was made the default
    b.db.flush()
    assert home_metric_key(b.db, OGV(b)) is None


# --- Who may view what --------------------------------------------------------------


def _viewer(b: Builder, name: str, position_key: str, lc, function=None):  # type: ignore[no-untyped-def]
    membership: Membership = b.member(name, lc, function, position_key=position_key, rank=5)
    return [build_membership_context(b.db, membership, as_of=NOV)]


def test_can_view_per_grant(b: Builder) -> None:
    mc = _viewer(b, "Vmc", "mcvp", b.mc)
    lcp = _viewer(b, "Vlcp", "lcp", b.mu)
    lcvp = _viewer(b, "Vlcvp", "lcvp", b.mu, b.ogv)
    m1 = Target("member", membership_id=b.m1.id)
    m3 = Target("member", membership_id=b.m3.id)
    t2 = Target("team", team_id=b.t2.id)
    usyd = Target("lc", lc_id=b.usyd.id)

    assert can_view(b.db, mc, Target("australia")) and can_view(b.db, mc, usyd)
    assert all(can_view(b.db, lcp, t) for t in (MU(b), OGTA(b), t2, m3))
    assert not can_view(b.db, lcp, usyd) and not can_view(b.db, lcp, Target("australia"))
    assert can_view(b.db, lcvp, OGV(b)) and can_view(b.db, lcvp, m1)
    assert not any(can_view(b.db, lcvp, t) for t in (OGTA(b), MU(b), t2, m3))


def test_member_may_view_own_member_view(b: Builder) -> None:
    """Home shows everyone their own numbers (step 7, H2)."""
    member = [build_membership_context(b.db, b.m1, as_of=NOV)]
    assert can_view(b.db, member, Target("member", membership_id=b.m1.id))


def test_member_may_not_view_teammate_or_anything_wider(b: Builder) -> None:
    member = [build_membership_context(b.db, b.m3, as_of=NOV)]  # m3 and m4 share T2
    assert not can_view(b.db, member, Target("member", membership_id=b.m4.id))
    assert not can_view(b.db, member, Target("team", team_id=b.t2.id))
    assert not can_view(b.db, member, OGTA(b))


def test_member_still_has_no_default_view(b: Builder) -> None:
    """The Data page stays closed to members: no default view."""
    assert default_target(b.db, [build_membership_context(b.db, b.m1, as_of=NOV)]) is None


def test_a_target_that_does_not_exist_is_not_viewable_below_all_scope(b: Builder) -> None:
    lcp = _viewer(b, "Vlcp", "lcp", b.mu)
    mc = _viewer(b, "Vmc", "mcvp", b.mc)
    ghost = Target("team", team_id=999_999_999)
    assert not can_view(b.db, lcp, ghost)
    assert can_view(b.db, mc, ghost)  # the API then answers 404


def test_default_target_per_position(b: Builder) -> None:
    assert default_target(b.db, _viewer(b, "Vmc", "mcvp", b.mc)) == Target("australia")
    assert default_target(b.db, _viewer(b, "Vlcp", "lcp", b.mu)) == MU(b)
    assert default_target(b.db, _viewer(b, "Vlcvp", "lcvp", b.mu, b.ogv)) == OGV(b)
    assert default_target(b.db, [build_membership_context(b.db, b.m1, as_of=NOV)]) is None


def test_path_hides_levels_the_viewer_cant_see(b: Builder) -> None:
    lcvp = _viewer(b, "Vlcvp", "lcvp", b.mu, b.ogv)
    m1 = Target("member", membership_id=b.m1.id)
    assert path(b.db, lcvp, m1) == [OGV(b), m1]

    mc = _viewer(b, "Vmc", "mcvp", b.mc)
    m3 = Target("member", membership_id=b.m3.id)
    full = path(b.db, mc, m3)
    assert full == [Target("australia"), MU(b), OGTA(b), Target("team", team_id=b.t2.id), m3]
    assert [label(b.db, t) for t in full] == [
        "Australia", "Test An MU", "Test An oGTa", "Test An T2", "Test An M3",
    ]  # fmt: skip

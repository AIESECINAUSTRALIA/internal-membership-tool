"""Which goal each level compares against (MVP doc section 11; Data page S4, P4, P5).

A goal set at a level wins. Without one, the level uses the goals one level down,
recursively: LC → functions → teams → members. Counts add up, averaged metrics take
the mean, and latest-value metrics don't fall through. See `tests/analytics_builder.py`
for the LC these tests start from.
"""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.models.attribute import Attribute
from app.repositories.analytics import Target, monthly_goals
from tests.analytics_builder import DEC, NOV, Builder, build


@pytest.fixture
def b(db_session: Session) -> Builder:
    builder = build(db_session)
    # oGV: a function goal of 20, while its members' goals add up to 50.
    builder.goal(builder.ic, 20, function=builder.ogv)
    builder.goal(builder.ic, 30, membership=builder.m1)
    builder.goal(builder.ic, 20, membership=builder.m2)
    # oGTa: no function goal. T1 has 6; T2 has none but its members have 2 and 3;
    # m5 (no team) has 4.
    builder.goal(builder.ic, 6, team=builder.t1)
    builder.goal(builder.ic, 2, membership=builder.m3)
    builder.goal(builder.ic, 3, membership=builder.m4)
    builder.goal(builder.ic, 4, membership=builder.m5)
    # USYD: an LC goal of 10.
    builder.goal(builder.ic, 10, lc=builder.usyd)
    return builder


def _goal(
    b: Builder, target: Target, metric: Attribute | None = None, month: date = NOV
) -> float | None:
    metric = metric or b.ic
    goals = monthly_goals(b.db, target, [metric], [NOV, DEC])
    return goals.get(metric.id, {}).get(month)


def function(b: Builder, which: str) -> Target:
    fn = b.ogv if which == "ogv" else b.ogta
    return Target("function", lc_id=b.mu.id, function_id=fn.id)


def test_a_goal_at_the_level_wins(b: Builder) -> None:
    assert _goal(b, function(b, "ogv")) == 20


def test_a_member_has_their_own_goal(b: Builder) -> None:
    assert _goal(b, Target("member", membership_id=b.m1.id)) == 30


def test_team_without_goal_sums_its_members(b: Builder) -> None:
    assert _goal(b, Target("team", team_id=b.t2.id)) == 5


def test_function_sums_teams_and_teamless_members(b: Builder) -> None:
    assert _goal(b, function(b, "ogta")) == 6 + 5 + 4


def test_not_in_a_team_sums_teamless_members(b: Builder) -> None:
    target = Target("no_team", lc_id=b.mu.id, function_id=b.ogta.id)
    assert _goal(b, target) == 4


def test_lc_without_goal_sums_functions(b: Builder) -> None:
    assert _goal(b, Target("lc", lc_id=b.mu.id)) == 35


def test_lc_goal_wins_over_functions(b: Builder) -> None:
    b.goal(b.ic, 50, lc=b.mu)
    assert _goal(b, Target("lc", lc_id=b.mu.id)) == 50


def test_australia_sums_lcs_and_skips_the_mc(b: Builder) -> None:
    b.goal(b.ic, 999, lc=b.mc)
    assert _goal(b, Target("australia")) == 35 + 10


def test_fall_through_is_per_month(b: Builder) -> None:
    b.goal(b.ic, 62, lc=b.mu, month=DEC)
    mu = Target("lc", lc_id=b.mu.id)
    assert _goal(b, mu, month=NOV) == 35
    assert _goal(b, mu, month=DEC) == 62


def test_average_metric_takes_the_mean_below(b: Builder) -> None:
    b.goal(b.nps, 40, function=b.ogv)
    b.goal(b.nps, 60, function=b.ogta)
    assert _goal(b, Target("lc", lc_id=b.mu.id), b.nps) == 50


def test_latest_metric_does_not_fall_through(b: Builder) -> None:
    b.goal(b.hr, 12, function=b.ogv)
    assert _goal(b, function(b, "ogv"), b.hr) == 12
    assert _goal(b, Target("lc", lc_id=b.mu.id), b.hr) is None


def test_member_moved_team_counts_where_they_were_that_month(b: Builder) -> None:
    """m3 leaves T2 on 30 November and joins T1 on 1 December (Review Focus 1)."""
    from sqlalchemy import update

    from app.models.membership import TeamMember

    b.db.execute(
        update(TeamMember)
        .where(TeamMember.membership_id == b.m3.id)
        .values(end_date=date(2026, 11, 30))
    )
    b.join(b.t1, b.m3, start=DEC)
    b.goal(b.ic, 2, membership=b.m3, month=DEC)
    b.goal(b.ic, 3, membership=b.m4, month=DEC)
    t1, t2 = Target("team", team_id=b.t1.id), Target("team", team_id=b.t2.id)

    assert _goal(b, t2, month=NOV) == 5
    assert _goal(b, t2, month=DEC) == 3
    assert _goal(b, t1, month=DEC) == 2  # T1's own goal is November only; Dec falls through


def test_member_who_moved_mid_month_counts_once(b: Builder) -> None:
    """m3 leaves T2 on 10 December and joins T1 on 11 December (final review).

    Their December goal belongs to one team only, the one they spent most of the month
    in (T1), so the function's total counts it once.
    """
    from sqlalchemy import update

    from app.models.membership import TeamMember

    b.db.execute(
        update(TeamMember)
        .where(TeamMember.membership_id == b.m3.id)
        .values(end_date=date(2026, 12, 10))
    )
    b.join(b.t1, b.m3, start=date(2026, 12, 11))
    b.goal(b.ic, 2, membership=b.m3, month=DEC)
    b.goal(b.ic, 3, membership=b.m4, month=DEC)
    b.goal(b.ic, 4, membership=b.m5, month=DEC)

    assert _goal(b, Target("team", team_id=b.t1.id), month=DEC) == 2
    assert _goal(b, Target("team", team_id=b.t2.id), month=DEC) == 3
    assert _goal(b, function(b, "ogta"), month=DEC) == 9  # 2 + 3 + 4, m3 once


def test_no_goals_anywhere_is_absent(b: Builder) -> None:
    assert _goal(b, Target("lc", lc_id=b.mu.id), b.nps) is None
    assert _goal(b, Target("australia"), b.nps) is None

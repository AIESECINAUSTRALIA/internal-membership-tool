"""Which records belong to a Data page target (P7), before they're combined.

A team's numbers are the ones recorded while the member was in that team
(`kpi_record.team_id`), not their team today. See `tests/analytics_builder.py`.
"""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.repositories.analytics import Target, records_for
from tests.analytics_builder import Builder, build

WEEK = date(2026, 11, 2)
NOV = (date(2026, 11, 1), date(2026, 11, 30))


@pytest.fixture
def b(db_session: Session) -> Builder:
    builder = build(db_session)
    usyd_member = builder.member("U1", builder.usyd, builder.ogv)
    builder.record(builder.ic, builder.m1, 7, WEEK)
    builder.record(builder.ic, builder.m3, 3, WEEK, team=builder.t2)
    builder.record(builder.ic, builder.m5, 4, WEEK)
    builder.record(builder.ic, usyd_member, 9, WEEK)
    return builder


def _values(b: Builder, target: Target) -> list[float]:
    return sorted(r.value for r in records_for(b.db, target, [b.ic.id], *NOV).get(b.ic.id, []))


def test_records_follow_the_target(b: Builder) -> None:
    mu, ogta = b.mu.id, b.ogta.id
    assert _values(b, Target("australia")) == [3, 4, 7, 9]
    assert _values(b, Target("lc", lc_id=mu)) == [3, 4, 7]
    assert _values(b, Target("function", lc_id=mu, function_id=b.ogv.id)) == [7]
    assert _values(b, Target("function", lc_id=mu, function_id=ogta)) == [3, 4]
    assert _values(b, Target("team", team_id=b.t2.id)) == [3]
    assert _values(b, Target("no_team", lc_id=mu, function_id=ogta)) == [4]
    assert _values(b, Target("member", membership_id=b.m5.id)) == [4]


def test_a_record_counts_for_the_team_it_was_recorded_in(b: Builder) -> None:
    """m3 moves to T1 later: the number logged in T2 stays T2's (Review Focus 1)."""
    b.join(b.t1, b.m3, start=date(2026, 11, 16))
    assert _values(b, Target("team", team_id=b.t2.id)) == [3]
    assert _values(b, Target("team", team_id=b.t1.id)) == []


def test_only_records_overlapping_the_range(b: Builder) -> None:
    b.record(b.ic, b.m1, 5, date(2026, 10, 19))  # ends 25 October
    b.record(b.ic, b.m1, 6, date(2026, 10, 26))  # ends 1 November: overlaps
    assert _values(b, Target("member", membership_id=b.m1.id)) == [6, 7]


def test_the_mc_entity_is_not_part_of_australia(b: Builder) -> None:
    mc_member = b.member("C1", b.mc, b.ogv)
    b.record(b.ic, mc_member, 100, WEEK)
    assert 100 not in _values(b, Target("australia"))
    assert _values(b, Target("lc", lc_id=b.mc.id)) == [100]

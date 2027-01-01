"""Tracking by week: reading the scorecard grid and saving cells (MVP step 3.1).

Decisions tested here (docs/design/tracking-and-goals.md):
- a blank cell has no row; clearing deletes the row; 0 is a real value;
- one row per membership, metric and week for numbers entered in the app;
- own numbers can be changed until the end of the month after the week ends;
- leaders above the person may correct any week;
- no week that starts more than a day ahead (the server runs on UTC).
"""

from dataclasses import dataclass
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permissions import MembershipContext
from app.core.weeks import Week
from app.models.attribute import Attribute, MetricAggregation
from app.models.kpi import KpiRecord, KpiSource
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, Position, Term
from app.models.person import Person
from app.models.privacy import AuditLog
from app.repositories.membership import build_membership_context
from app.repositories.reporting import set_goal, set_week_goal
from app.repositories.tracking import (
    CellChange,
    TrackingNotVisible,
    TrackingRefused,
    can_track_team,
    latest_allowed_week_start,
    own_edit_deadline,
    read_grid,
    save_cells,
    weekly_goal,
)
from tests.helpers import (
    make_function,
    make_kpi_attribute,
    make_lc,
    make_membership,
    make_person,
    make_team,
    make_term,
)

# A Monday-to-Sunday week well inside every membership below, and a "today" after it.
WEEK = Week(date(2026, 12, 14))
TODAY = date(2026, 12, 20)
START = date(2026, 6, 1)


def seeded_position(session: Session, key: str) -> Position:
    """The seeded position with this key. Grants are keyed by position key, so tests
    use the real `member` / `team_leader` / `lcvp` rows."""
    return session.execute(select(Position).where(Position.key == key)).scalar_one()


@dataclass
class World:
    lc: LC
    function: Function
    other_function: Function
    term: Term
    member: Membership
    peer: Membership
    tl: Membership
    lcvp: Membership
    contacts: Attribute
    calls: Attribute
    nps: Attribute

    def contexts(self, session: Session, *memberships: Membership) -> list[MembershipContext]:
        return [build_membership_context(session, m, as_of=TODAY) for m in memberships]


@pytest.fixture
def world(db_session: Session) -> World:
    lc = make_lc(db_session)
    function = make_function(db_session, key="test_ogv", label="Test oGV")
    other_function = make_function(db_session, key="test_bnm", label="Test BnM")
    term = make_term(db_session, start=START, end=date(2027, 5, 31))
    team = make_team(db_session, lc=lc, function=function, term=term)

    def membership(position_key: str, email: str, fn: Function | None = function) -> Membership:
        return make_membership(
            db_session,
            person=make_person(db_session, full_name=email, email=f"test_{email}@aiesec.net"),
            lc=lc,
            position=seeded_position(db_session, position_key),
            term=term,
            function=fn,
            start=START,
        )

    member = membership("member", "member")
    peer = membership("member", "peer")
    tl = membership("team_leader", "tl")
    lcvp = membership("lcvp", "lcvp")
    for m in (member, peer, tl):
        db_session.add(TeamMember(membership_id=m.id, team_id=team.id, start_date=START))
    db_session.flush()

    contacts = make_kpi_attribute(
        db_session, key="test_contacts", label="Test Contacts", function=function
    )
    calls = make_kpi_attribute(db_session, key="test_calls", label="Test Calls", function=function)
    nps = make_kpi_attribute(
        db_session, key="test_nps", label="Test NPS", minimum=-100, function=function
    )
    nps.validation = {"min": -100, "max": 100}
    nps.aggregation = MetricAggregation.AVERAGE
    db_session.flush()
    return World(lc, function, other_function, term, member, peer, tl, lcvp, contacts, calls, nps)


def save(
    session: Session,
    world: World,
    actor: Membership,
    target: Membership,
    changes: list[CellChange],
    today: date = TODAY,
) -> None:
    save_cells(
        session,
        actor_memberships=world.contexts(session, actor),
        actor_person_id=actor.person_id,
        actor_membership_id=actor.id,
        membership=target,
        changes=changes,
        today=today,
    )


def rows(session: Session, membership: Membership) -> list[KpiRecord]:
    return list(
        session.execute(
            select(KpiRecord)
            .where(KpiRecord.membership_id == membership.id)
            .order_by(KpiRecord.attribute_id)
        ).scalars()
    )


def change(metric: str, value: float | None, week: Week = WEEK) -> CellChange:
    return CellChange(week_start=week.start, metric_key=metric, value=value)


# --- Dates -------------------------------------------------------------------


def test_own_edit_deadline_is_end_of_following_month() -> None:
    assert own_edit_deadline(Week(date(2026, 11, 2))) == date(2026, 12, 31)
    assert own_edit_deadline(Week(date(2026, 12, 28))) == date(2027, 2, 28)  # ends 3 Jan


def test_latest_allowed_week_start_allows_one_day_ahead() -> None:
    # Sunday on the server's clock is already Monday in Australia.
    assert latest_allowed_week_start(date(2026, 12, 27)) == date(2026, 12, 28)


# --- Saving ------------------------------------------------------------------


def test_save_creates_one_row_per_cell_with_week_bounds(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])

    [row] = rows(db_session, world.member)
    assert (row.period_start, row.period_end) == (WEEK.start, WEEK.end)
    assert row.value_number == 4
    assert row.source == KpiSource.SELF
    assert row.recorded_by == world.member.id


def test_second_save_updates_not_duplicates(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    save(db_session, world, world.tl, world.member, [change("test_contacts", 6)])

    [row] = rows(db_session, world.member)
    assert row.value_number == 6
    assert row.source == KpiSource.LEADER
    assert row.recorded_by == world.tl.id


def test_unique_index_refuses_a_second_tracked_row(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    duplicate = KpiRecord(
        attribute_id=world.contacts.id,
        membership_id=world.member.id,
        value_number=5,
        period_start=WEEK.start,
        period_end=WEEK.end,
        source=KpiSource.LEADER,
        recorded_by=world.tl.id,
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(duplicate)
        db_session.flush()


def test_null_clears_the_row(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    save(db_session, world, world.member, world.member, [change("test_contacts", None)])
    assert rows(db_session, world.member) == []


def test_zero_is_stored(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 0)])
    [row] = rows(db_session, world.member)
    assert row.value_number == 0


def test_untouched_cells_unchanged(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_calls", 2)])
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    values = {r.attribute_id: r.value_number for r in rows(db_session, world.member)}
    assert values == {world.calls.id: 2, world.contacts.id: 4}


def test_leader_save_sets_source_leader(db_session: Session, world: World) -> None:
    save(db_session, world, world.lcvp, world.member, [change("test_contacts", 4)])
    [row] = rows(db_session, world.member)
    assert row.source == KpiSource.LEADER


def test_peer_refused(db_session: Session, world: World) -> None:
    with pytest.raises(TrackingRefused):
        save(db_session, world, world.peer, world.member, [change("test_contacts", 4)])


def test_self_refused_after_deadline(db_session: Session, world: World) -> None:
    november = Week(date(2026, 11, 23))  # 23–29 Nov
    ok = [change("test_contacts", 1, november)]
    save(db_session, world, world.member, world.member, ok, today=date(2026, 12, 31))
    with pytest.raises(TrackingRefused, match="closed for changes"):
        save(db_session, world, world.member, world.member, ok, today=date(2027, 1, 1))


def test_self_on_ended_membership_inside_deadline_ok(db_session: Session, world: World) -> None:
    world.member.end_date = date(2026, 11, 30)
    current = make_membership(
        db_session,
        person=db_session.get_one(Person, world.member.person_id),
        lc=world.lc,
        position=seeded_position(db_session, "member"),
        term=world.term,
        function=world.other_function,
        start=date(2026, 12, 1),
    )
    november = Week(date(2026, 11, 23))

    save(db_session, world, current, world.member, [change("test_contacts", 3, november)])

    assert [r.value_number for r in rows(db_session, world.member)] == [3]


def test_leader_not_limited_by_deadline(db_session: Session, world: World) -> None:
    november = Week(date(2026, 11, 23))
    late = date(2027, 3, 1)
    save(db_session, world, world.tl, world.member, [change("test_contacts", 1, november)], late)
    assert len(rows(db_session, world.member)) == 1


def test_leader_fixes_week_before_team_move(db_session: Session, world: World) -> None:
    # The member left the TL's team on 15 Dec for another team.
    other_team = make_team(
        db_session, lc=world.lc, function=world.function, term=world.term, name="Other"
    )
    link = db_session.execute(
        select(TeamMember).where(TeamMember.membership_id == world.member.id)
    ).scalar_one()
    link.end_date = date(2026, 12, 15)
    db_session.add(
        TeamMember(
            membership_id=world.member.id, team_id=other_team.id, start_date=date(2026, 12, 16)
        )
    )
    db_session.flush()

    save(
        db_session,
        world,
        world.tl,
        world.member,
        [change("test_contacts", 2, Week(date(2026, 12, 7)))],
    )
    assert len(rows(db_session, world.member)) == 1
    with pytest.raises(TrackingRefused):
        save(
            db_session,
            world,
            world.tl,
            world.member,
            [change("test_contacts", 2, Week(date(2026, 12, 21)))],
            today=date(2026, 12, 23),
        )


def test_future_week_refused(db_session: Session, world: World) -> None:
    sunday = date(2026, 12, 27)
    next_week = Week(date(2026, 12, 28))
    save(
        db_session,
        world,
        world.member,
        world.member,
        [change("test_contacts", 1, next_week)],
        sunday,
    )
    with pytest.raises(TrackingRefused, match="hasn't started"):
        save(
            db_session,
            world,
            world.member,
            world.member,
            [change("test_contacts", 1, next_week.next())],
            sunday,
        )


def test_week_outside_membership_refused(db_session: Session, world: World) -> None:
    before = Week(date(2026, 5, 25))
    with pytest.raises(TrackingRefused, match="doesn't cover"):
        save(db_session, world, world.lcvp, world.member, [change("test_contacts", 1, before)])


def test_week_must_start_on_monday(db_session: Session, world: World) -> None:
    tuesday = CellChange(week_start=date(2026, 12, 15), metric_key="test_contacts", value=1)
    with pytest.raises(TrackingRefused, match="Monday"):
        save(db_session, world, world.member, world.member, [tuesday])


def test_metric_not_in_function_refused_and_nothing_written(
    db_session: Session, world: World
) -> None:
    make_kpi_attribute(
        db_session, key="test_bnm_posts", label="Test Posts", function=world.other_function
    )
    with pytest.raises(TrackingRefused, match="isn't tracked"):
        save(
            db_session,
            world,
            world.member,
            world.member,
            [change("test_contacts", 4), change("test_bnm_posts", 1)],
        )
    assert rows(db_session, world.member) == []


def test_inactive_metric_refused(db_session: Session, world: World) -> None:
    world.calls.active = False
    db_session.flush()
    with pytest.raises(TrackingRefused, match="isn't entered in Tracking"):
        save(db_session, world, world.member, world.member, [change("test_calls", 1)])


def test_unknown_metric_key_refused(db_session: Session, world: World) -> None:
    with pytest.raises(TrackingRefused, match="Unknown metric"):
        save(db_session, world, world.member, world.member, [change("test_nope", 1)])


@pytest.mark.parametrize(
    ("metric", "value", "ok"),
    [
        ("test_contacts", -3, False),
        ("test_nps", -30, True),
        ("test_nps", -101, False),
        ("test_contacts", 2.555, False),
        ("test_contacts", 2.5, False),  # whole numbers only (Tech Lead, 2026-12-29)
        ("test_contacts", 3, True),
        ("test_nps", 42.5, False),
        ("test_contacts", 10_000_000_000, False),
    ],
)
def test_values_follow_metric_validation(
    db_session: Session, world: World, metric: str, value: float, ok: bool
) -> None:
    changes = [change(metric, value)]
    if ok:
        save(db_session, world, world.member, world.member, changes)
        assert len(rows(db_session, world.member)) == 1
    else:
        with pytest.raises(TrackingRefused):
            save(db_session, world, world.member, world.member, changes)


def test_create_only_grant_cannot_change_existing_row(
    db_session: Session, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    from app.core import permissions

    without_edit = [
        g
        for g in permissions.BASELINE_PERMISSION_MATRIX
        if not (g.position_key == "member" and g.resource == "kpi_record" and g.action == "edit")
    ]
    monkeypatch.setattr(permissions, "BASELINE_PERMISSION_MATRIX", without_edit)

    with pytest.raises(TrackingRefused, match="already entered"):
        save(db_session, world, world.member, world.member, [change("test_contacts", 5)])
    with pytest.raises(TrackingRefused, match="already entered"):
        save(db_session, world, world.member, world.member, [change("test_contacts", None)])


def test_system_row_cell_is_locked_and_save_refused(db_session: Session, world: World) -> None:
    db_session.add(
        KpiRecord(
            attribute_id=world.contacts.id,
            membership_id=world.member.id,
            value_number=9,
            period_start=WEEK.start,
            period_end=WEEK.end,
            source=KpiSource.SYSTEM,
            recorded_by=world.member.id,
        )
    )
    db_session.flush()

    with pytest.raises(TrackingRefused, match="can't be changed here"):
        save(db_session, world, world.lcvp, world.member, [change("test_contacts", 1)])

    grid = read_grid(
        db_session,
        actor_memberships=world.contexts(db_session, world.member),
        actor_person_id=world.member.person_id,
        membership=world.member,
        weeks=[WEEK],
        today=TODAY,
    )
    assert ("test_contacts", WEEK.start) in grid.locked_cells
    assert grid.cells[("test_contacts", WEEK.start)].source == KpiSource.SYSTEM


def test_save_writes_one_audit_entry_with_keys_only(db_session: Session, world: World) -> None:
    before = db_session.scalar(select(func.max(AuditLog.id))) or 0
    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])
    save(
        db_session,
        world,
        world.member,
        world.member,
        [change("test_contacts", 5), change("test_calls", 1)],
    )

    entries = list(
        db_session.execute(
            select(AuditLog).where(AuditLog.id > before).order_by(AuditLog.id)
        ).scalars()
    )
    assert [e.action for e in entries] == ["kpi_record.save", "kpi_record.save"]
    assert entries[0].diff == {
        "created": ["test_contacts@2026-12-14"],
        "updated": [],
        "cleared": [],
    }
    assert entries[1].diff == {
        "created": ["test_calls@2026-12-14"],
        "updated": ["test_contacts@2026-12-14"],
        "cleared": [],
    }
    assert entries[0].resource_type == "membership"
    assert entries[0].resource_id == world.member.id
    assert "4" not in str(entries[0].diff["created"]).replace("2026-12-14", "")


def test_two_memberships_save_only_the_given_one(db_session: Session, world: World) -> None:
    bnm = make_membership(
        db_session,
        person=db_session.get_one(Person, world.member.person_id),
        lc=world.lc,
        position=seeded_position(db_session, "member"),
        term=world.term,
        function=world.other_function,
        start=START,
    )

    save(db_session, world, world.member, world.member, [change("test_contacts", 4)])

    assert rows(db_session, bnm) == []
    assert len(rows(db_session, world.member)) == 1


# --- Reading the grid --------------------------------------------------------


def grid_for(
    session: Session, world: World, actor: Membership, target: Membership, weeks: list[Week]
):  # noqa: ANN201
    return read_grid(
        session,
        actor_memberships=world.contexts(session, actor),
        actor_person_id=actor.person_id,
        membership=target,
        weeks=weeks,
        today=TODAY,
    )


def test_read_grid_returns_metrics_cells_and_access(db_session: Session, world: World) -> None:
    save(db_session, world, world.member, world.member, [change("test_contacts", 0)])
    grid = grid_for(db_session, world, world.member, world.member, [WEEK.previous(), WEEK])

    assert grid.access == "self"
    assert {m.key for m in grid.metrics} == {"test_contacts", "test_calls", "test_nps"}
    assert grid.cells == {("test_contacts", WEEK.start): grid.cells[("test_contacts", WEEK.start)]}
    assert grid.cells[("test_contacts", WEEK.start)].value == 0


def test_read_grid_marks_editable_weeks_for_self(db_session: Session, world: World) -> None:
    october = Week(date(2026, 10, 26))  # ends 1 Nov: open until 31 Dec
    september = Week(date(2026, 9, 28))  # ends 4 Oct: closed after 30 Nov
    next_week = Week(date(2026, 12, 28))  # starts more than a day after TODAY
    grid = grid_for(
        db_session, world, world.member, world.member, [september, october, WEEK, next_week]
    )
    assert grid.editable == {
        september.start: False,
        october.start: True,
        WEEK.start: True,
        next_week.start: False,
    }


def test_read_grid_says_why_each_locked_week_is_locked(db_session: Session, world: World) -> None:
    """New members must not be told their pre-join weeks are "closed": the reason is
    sent by the server, not guessed by the browser (final review, 2026-12-28)."""
    before_joining = Week(date(2026, 5, 25))  # the membership starts 1 Jun
    september = Week(date(2026, 9, 28))  # own window closed after 30 Nov
    next_week = Week(date(2026, 12, 28))
    grid = grid_for(
        db_session, world, world.member, world.member, [before_joining, september, WEEK, next_week]
    )
    assert grid.lock_reasons == {
        before_joining.start: "outside_membership",
        september.start: "closed",
        WEEK.start: None,
        next_week.start: "not_started",
    }


def test_read_grid_leader_can_edit_closed_weeks(db_session: Session, world: World) -> None:
    september = Week(date(2026, 9, 28))
    grid = grid_for(db_session, world, world.tl, world.member, [september])
    assert grid.access == "leader"
    assert grid.editable == {september.start: True}


def test_read_grid_refuses_unseen_membership(db_session: Session, world: World) -> None:
    with pytest.raises(TrackingNotVisible):
        grid_for(db_session, world, world.peer, world.member, [WEEK])


def test_weekly_goal_from_member_goal() -> None:
    december = Week(date(2026, 12, 7))
    assert weekly_goal(31, MetricAggregation.SUM, december) == 7.0
    assert weekly_goal(8.5, MetricAggregation.AVERAGE, december) == 8.5


def test_read_grid_shows_member_goal_only(db_session: Session, world: World) -> None:
    set_goal(
        db_session,
        lc_id=world.lc.id,
        attribute=world.contacts,
        month=WEEK.start,
        value=31,
        membership_id=world.member.id,
    )
    set_goal(
        db_session,
        lc_id=world.lc.id,
        attribute=world.calls,
        month=WEEK.start,
        value=62,
        function_id=world.function.id,
    )

    grid = grid_for(db_session, world, world.member, world.member, [WEEK])

    assert grid.weekly_goals == {("test_contacts", WEEK.start): 7.0}


def test_team_grant_reaches_only_the_team_it_was_given_for() -> None:
    """A TL of oGV team 20 who is also a plain Member of BnM team 30 may enter numbers
    for team 20 only. The TL's `team` scope belongs to the TL membership; the Member
    membership only has `own`, which never reaches a whole team."""
    tl = MembershipContext(
        membership_id=1,
        person_id=9,
        lc_id=100,
        position_key="team_leader",
        position_rank=2,
        function_id=5,
        team_id=20,
    )
    member = MembershipContext(
        membership_id=2,
        person_id=9,
        lc_id=100,
        position_key="member",
        position_rank=1,
        function_id=6,
        team_id=30,
    )
    own_team = Team(id=20, lc_id=100, function_id=5)
    member_team = Team(id=30, lc_id=100, function_id=6)

    assert can_track_team([tl, member], own_team)
    assert not can_track_team([tl, member], member_team)


def test_read_grid_uses_a_week_goal_over_the_month_goal(db_session: Session, world: World) -> None:
    """A goal set for one week replaces the month's spread-out figure for that week only
    (Tech Lead, 2026-12-29); 0 there means "no goal this week"."""
    next_week = Week(WEEK.start + timedelta(days=7))
    set_goal(
        db_session,
        lc_id=world.lc.id,
        attribute=world.contacts,
        month=WEEK.start,
        value=31,
        membership_id=world.member.id,
    )
    set_week_goal(
        db_session,
        lc_id=world.lc.id,
        attribute=world.contacts,
        week_start=WEEK.start,
        value=2,
        membership_id=world.member.id,
    )
    set_week_goal(
        db_session,
        lc_id=world.lc.id,
        attribute=world.calls,
        week_start=WEEK.start,
        value=9,
        function_id=world.function.id,
    )

    grid = grid_for(db_session, world, world.member, world.member, [WEEK, next_week])

    assert grid.weekly_goals == {
        ("test_contacts", WEEK.start): 2,  # its own week goal
        ("test_contacts", next_week.start): 7.0,  # still the month's, spread out
    }

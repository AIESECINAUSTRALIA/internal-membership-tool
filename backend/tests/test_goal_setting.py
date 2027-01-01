"""Setting goals from the app (MVP task 3.4, section 11; plan D10, D10a, D11).

Who may set which goal comes from `can_set_goal` (tested in test_permissions.py);
these tests cover the repository: the owner rule, weekly input, clearing, all or
nothing, the audit entry and who may read a goal sheet.
"""

from dataclasses import dataclass
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import MembershipContext
from app.models.attribute import Attribute, MetricAggregation
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, Position
from app.models.privacy import AuditLog
from app.models.reporting import KpiGoal, KpiWeekGoal
from app.repositories.kpi import set_metric_functions
from app.repositories.membership import build_membership_context
from app.repositories.reporting import (
    GoalChange,
    GoalRefused,
    GoalsNotVisible,
    GoalTarget,
    WeekGoalChange,
    goal_sheet,
    save_goals,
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

DEC = date(2026, 12, 1)
TODAY = date(2026, 12, 20)
START = date(2026, 6, 1)


def seeded_position(session: Session, key: str) -> Position:
    return session.execute(select(Position).where(Position.key == key)).scalar_one()


@dataclass
class World:
    lc: LC
    other_lc: LC
    ogv: Function
    bnm: Function
    team: Team
    bnm_team: Team
    member: Membership
    peer_tl: Membership
    tl: Membership
    lcvp: Membership
    bnm_lcvp: Membership
    other_lc_member: Membership
    contacts: Attribute
    nps: Attribute
    eois: Attribute

    def ctx(self, session: Session, *memberships: Membership) -> list[MembershipContext]:
        return [build_membership_context(session, m, as_of=TODAY) for m in memberships]


@pytest.fixture
def world(db_session: Session) -> World:
    lc = make_lc(db_session, name="Test Goals LC")
    other_lc = make_lc(db_session, name="Test Goals LC 2")
    ogv = make_function(db_session, key="test_g_ogv", label="Test G oGV")
    bnm = make_function(db_session, key="test_g_bnm", label="Test G BnM")
    term = make_term(db_session, start=START, end=date(2027, 5, 31))
    team = make_team(db_session, lc=lc, function=ogv, term=term, name="Test G oGV 1")
    other_team = make_team(db_session, lc=lc, function=ogv, term=term, name="Test G oGV 2")
    bnm_team = make_team(db_session, lc=lc, function=bnm, term=term, name="Test G BnM 1")

    def membership(key: str, name: str, fn: Function, at: LC = lc) -> Membership:
        return make_membership(
            db_session,
            person=make_person(db_session, full_name=name, email=f"test_g_{name}@aiesec.net"),
            lc=at,
            position=seeded_position(db_session, key),
            term=term,
            function=fn,
            start=START,
        )

    member = membership("member", "member", ogv)
    tl = membership("team_leader", "tl", ogv)
    peer_tl = membership("team_leader", "peer_tl", ogv)
    lcvp = membership("lcvp", "lcvp", ogv)
    bnm_lcvp = membership("lcvp", "bnm_lcvp", bnm)
    other_lc_member = membership("member", "far", ogv, other_lc)
    db_session.add_all(
        [
            TeamMember(membership_id=member.id, team_id=team.id, start_date=START),
            TeamMember(membership_id=tl.id, team_id=team.id, start_date=START),
            TeamMember(membership_id=peer_tl.id, team_id=other_team.id, start_date=START),
        ]
    )
    contacts = make_kpi_attribute(db_session, key="test_g_contacts", label="Test G Contacts")
    nps = make_kpi_attribute(db_session, key="test_g_nps", label="Test G NPS", minimum=-100)
    nps.validation = {"min": -100, "max": 100}
    nps.aggregation = MetricAggregation.AVERAGE
    eois = make_kpi_attribute(db_session, key="test_g_eois", label="Test G EOIs")
    eois.active = False  # like the EXPA metrics: goals, but no tracking
    db_session.flush()
    set_metric_functions(db_session, attribute=contacts, function_ids=[ogv.id, bnm.id])
    set_metric_functions(db_session, attribute=nps, function_ids=[ogv.id])
    # EOIs: shared by oGV and BnM, owned by BnM (marketing owns EOIs, section 11).
    set_metric_functions(
        db_session, attribute=eois, function_ids=[ogv.id, bnm.id], owner_ids=[bnm.id]
    )
    db_session.flush()
    return World(
        lc,
        other_lc,
        ogv,
        bnm,
        team,
        bnm_team,
        member,
        peer_tl,
        tl,
        lcvp,
        bnm_lcvp,
        other_lc_member,
        contacts,
        nps,
        eois,
    )


def save(
    session: Session,
    world: World,
    actor: Membership,
    target: GoalTarget,
    *changes: GoalChange | WeekGoalChange,
) -> None:
    save_goals(
        session,
        actor_memberships=world.ctx(session, actor),
        target=target,
        changes=list(changes),
        actor_membership_id=actor.id,
        today=TODAY,
    )


def goals(session: Session, **level: int) -> list[tuple[str, date, float]]:
    stmt = (
        select(Attribute.key, KpiGoal.month, KpiGoal.value)
        .join(Attribute, Attribute.id == KpiGoal.attribute_id)
        .where(Attribute.key.like("test_g_%"))
    )
    for column, value in level.items():
        stmt = stmt.where(getattr(KpiGoal, column) == value)
    return [tuple(row) for row in session.execute(stmt.order_by(Attribute.key, KpiGoal.month))]  # type: ignore[misc]


def function_target(world: World, fn: Function | None = None) -> GoalTarget:
    return GoalTarget(level="function", lc_id=world.lc.id, function_id=(fn or world.ogv).id)


def team_target(world: World, team: Team | None = None) -> GoalTarget:
    return GoalTarget(level="team", lc_id=world.lc.id, team_id=(team or world.team).id)


def member_target(world: World, m: Membership | None = None) -> GoalTarget:
    m = m or world.member
    return GoalTarget(level="member", lc_id=m.lc_id, membership_id=m.id)


def test_save_goals_lcvp_function_goal_ok(db_session: Session, world: World) -> None:
    save(
        db_session,
        world,
        world.lcvp,
        function_target(world),
        GoalChange("test_g_contacts", DEC, 500),
    )
    assert goals(db_session, function_id=world.ogv.id) == [("test_g_contacts", DEC, 500)]


def test_save_goals_weekly_input_converted_for_sum(db_session: Session, world: World) -> None:
    weekly = GoalChange("test_g_contacts", DEC, 10, per="week")
    save(db_session, world, world.lcvp, function_target(world), weekly)
    # 10 a week × 31 days ÷ 7 = 44.29, rounded to a whole goal (Tech Lead, 2026-12-29).
    assert goals(db_session, function_id=world.ogv.id) == [("test_g_contacts", DEC, 44)]


def test_save_goals_refuses_a_fraction(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="whole number"):
        save(
            db_session,
            world,
            world.lcvp,
            function_target(world),
            GoalChange("test_g_contacts", DEC, 12.5),
        )


def test_save_goals_weekly_refused_for_average(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="per month"):
        save(
            db_session,
            world,
            world.lcvp,
            function_target(world),
            GoalChange("test_g_nps", DEC, 40, per="week"),
        )


def test_save_goals_mixed_per_in_one_save(db_session: Session, world: World) -> None:
    save(
        db_session,
        world,
        world.lcvp,
        function_target(world),
        GoalChange("test_g_contacts", DEC, 7, per="week"),
        GoalChange("test_g_nps", DEC, -10),
    )
    assert goals(db_session, function_id=world.ogv.id) == [
        ("test_g_contacts", DEC, 31.0),
        ("test_g_nps", DEC, -10),
    ]


def test_save_goals_zero_and_blank_clear(db_session: Session, world: World) -> None:
    target = function_target(world)
    save(
        db_session,
        world,
        world.lcvp,
        target,
        GoalChange("test_g_contacts", DEC, 5),
        GoalChange("test_g_nps", DEC, 20),
    )
    save(
        db_session,
        world,
        world.lcvp,
        target,
        GoalChange("test_g_contacts", DEC, 0),
        GoalChange("test_g_nps", DEC, None),
    )
    assert goals(db_session, function_id=world.ogv.id) == []


def test_save_goals_function_goal_must_be_owner(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="Only Test G BnM"):
        save(
            db_session, world, world.lcvp, function_target(world), GoalChange("test_g_eois", DEC, 9)
        )
    save(
        db_session,
        world,
        world.bnm_lcvp,
        function_target(world, world.bnm),
        GoalChange("test_g_eois", DEC, 9),
    )
    assert goals(db_session, function_id=world.bnm.id) == [("test_g_eois", DEC, 9)]


def test_save_goals_lcvp_other_function_goal_refused(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused):
        save(
            db_session,
            world,
            world.lcvp,
            function_target(world, world.bnm),
            GoalChange("test_g_contacts", DEC, 9),
        )


def test_save_goals_lcvp_other_function_team_goal_ok(db_session: Session, world: World) -> None:
    save(
        db_session,
        world,
        world.lcvp,
        team_target(world, world.bnm_team),
        GoalChange("test_g_contacts", DEC, 12),
    )
    assert goals(db_session, team_id=world.bnm_team.id) == [("test_g_contacts", DEC, 12)]


def test_save_goals_tl_team_and_member_goals_ok(db_session: Session, world: World) -> None:
    save(db_session, world, world.tl, team_target(world), GoalChange("test_g_contacts", DEC, 40))
    save(db_session, world, world.tl, member_target(world), GoalChange("test_g_contacts", DEC, 10))
    assert goals(db_session, team_id=world.team.id) == [("test_g_contacts", DEC, 40)]
    assert goals(db_session, membership_id=world.member.id) == [("test_g_contacts", DEC, 10)]


def test_save_goals_peer_refused(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused):
        save(
            db_session,
            world,
            world.peer_tl,
            member_target(world),
            GoalChange("test_g_contacts", DEC, 10),
        )


def test_save_goals_other_lc_refused(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused):
        save(
            db_session,
            world,
            world.lcvp,
            member_target(world, world.other_lc_member),
            GoalChange("test_g_contacts", DEC, 10),
        )


def test_save_goals_member_cannot_set_own(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused):
        save(
            db_session,
            world,
            world.member,
            member_target(world),
            GoalChange("test_g_contacts", DEC, 10),
        )


def test_save_goals_all_or_nothing(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused):
        save(
            db_session,
            world,
            world.lcvp,
            function_target(world),
            GoalChange("test_g_contacts", DEC, 10),
            GoalChange("test_g_contacts", DEC, -5),
        )
    assert goals(db_session, function_id=world.ogv.id) == []


def test_save_goals_unknown_metric_refused(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="Unknown metric"):
        save(db_session, world, world.lcvp, function_target(world), GoalChange("test_g_x", DEC, 1))


def test_save_goals_audit_keys_only(db_session: Session, world: World) -> None:
    before = db_session.scalar(select(func.max(AuditLog.id))) or 0
    save(db_session, world, world.tl, team_target(world), GoalChange("test_g_contacts", DEC, 40))
    [entry] = db_session.execute(select(AuditLog).where(AuditLog.id > before)).scalars()
    assert entry.action == "kpi_goal.save"
    assert entry.resource_type == "kpi_goal"
    assert entry.resource_id is None
    assert entry.summary == f"Saved goals for team {world.team.id}"
    assert entry.diff == {"set": ["test_g_contacts@2026-12-01"], "cleared": []}


# --- Reading a goal sheet ------------------------------------------------------------


def sheet(session: Session, world: World, actor: Membership, target: GoalTarget):  # noqa: ANN201
    return goal_sheet(
        session,
        actor_memberships=world.ctx(session, actor),
        actor_person_id=actor.person_id,
        target=target,
        start=DEC,
        end=date(2027, 1, 31),
        today=TODAY,
    )


def test_goal_sheet_lists_metrics_months_and_goals(db_session: Session, world: World) -> None:
    save(
        db_session, world, world.lcvp, function_target(world), GoalChange("test_g_contacts", DEC, 5)
    )
    result = sheet(db_session, world, world.lcvp, function_target(world))

    keys = [m.key for m in result.metrics if m.key.startswith("test_g_")]
    assert keys == ["test_g_contacts", "test_g_eois", "test_g_nps"]  # inactive EOIs included
    assert result.months == [DEC, date(2027, 1, 1)]
    assert result.goals == {("test_g_contacts", DEC): 5}
    assert result.can_edit is True
    assert result.owned["test_g_eois"] is False
    assert result.owner_labels["test_g_eois"] == "Test G BnM"
    assert result.owned["test_g_contacts"] is True


def test_goal_sheet_peer_member_not_visible(db_session: Session, world: World) -> None:
    with pytest.raises(GoalsNotVisible):
        sheet(db_session, world, world.peer_tl, member_target(world))


def test_goal_sheet_member_reads_own(db_session: Session, world: World) -> None:
    result = sheet(db_session, world, world.member, member_target(world))
    assert result.can_edit is False


# --- Goals for one week (Tech Lead, 2026-12-29) ---------------------------------

WEEK_7_DEC = date(2026, 12, 7)


def week_goals(session: Session, **level: int) -> list[tuple[str, date, float]]:
    stmt = (
        select(Attribute.key, KpiWeekGoal.week_start, KpiWeekGoal.value)
        .join(Attribute, Attribute.id == KpiWeekGoal.attribute_id)
        .where(Attribute.key.like("test_g_%"))
    )
    for column, value in level.items():
        stmt = stmt.where(getattr(KpiWeekGoal, column) == value)
    rows = session.execute(stmt.order_by(Attribute.key, KpiWeekGoal.week_start))
    return [tuple(row) for row in rows]  # type: ignore[misc]


def test_week_goal_is_set_changed_and_cleared(db_session: Session, world: World) -> None:
    target = member_target(world)
    save(db_session, world, world.tl, target, WeekGoalChange("test_g_contacts", WEEK_7_DEC, 3))
    save(db_session, world, world.tl, target, WeekGoalChange("test_g_contacts", WEEK_7_DEC, 5))
    assert week_goals(db_session, membership_id=world.member.id) == [
        ("test_g_contacts", WEEK_7_DEC, 5)
    ]
    # None (an emptied box) clears it, so the week goes back to the month's goal.
    save(db_session, world, world.tl, target, WeekGoalChange("test_g_contacts", WEEK_7_DEC, None))
    assert week_goals(db_session, membership_id=world.member.id) == []
    # The month goal is untouched throughout.
    assert goals(db_session, membership_id=world.member.id) == []


def test_week_goal_of_zero_is_kept_as_no_goal_that_week(db_session: Session, world: World) -> None:
    save(
        db_session,
        world,
        world.tl,
        member_target(world),
        GoalChange("test_g_contacts", DEC, 20),
        WeekGoalChange("test_g_contacts", WEEK_7_DEC, 0),
    )
    assert week_goals(db_session, membership_id=world.member.id) == [
        ("test_g_contacts", WEEK_7_DEC, 0)
    ]
    assert goals(db_session, membership_id=world.member.id) == [("test_g_contacts", DEC, 20)]


def test_week_goals_at_every_level(db_session: Session, world: World) -> None:
    change = WeekGoalChange("test_g_contacts", WEEK_7_DEC, 4)
    save(db_session, world, world.lcvp, function_target(world), change)
    save(db_session, world, world.tl, team_target(world), change)
    assert week_goals(db_session, function_id=world.ogv.id) == [("test_g_contacts", WEEK_7_DEC, 4)]
    assert week_goals(db_session, team_id=world.team.id) == [("test_g_contacts", WEEK_7_DEC, 4)]


def test_week_goal_of_an_averaged_metric_is_allowed(db_session: Session, world: World) -> None:
    """Unlike a weekly number converted to a month, a week's own goal adds nothing up."""
    save(
        db_session,
        world,
        world.lcvp,
        function_target(world),
        WeekGoalChange("test_g_nps", WEEK_7_DEC, -10),
    )
    assert week_goals(db_session, function_id=world.ogv.id) == [("test_g_nps", WEEK_7_DEC, -10)]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (WeekGoalChange("test_g_contacts", date(2026, 12, 8), 3), "Monday"),
        (WeekGoalChange("test_g_contacts", WEEK_7_DEC, 2.5), "whole number"),
        (WeekGoalChange("test_g_contacts", WEEK_7_DEC, -1), "a goal must be"),
        (WeekGoalChange("test_g_nope", WEEK_7_DEC, 3), "Unknown metric"),
    ],
)
def test_week_goal_refused(
    db_session: Session, world: World, change: WeekGoalChange, message: str
) -> None:
    with pytest.raises(GoalRefused, match=message):
        save(db_session, world, world.tl, member_target(world), change)


def test_week_goal_outside_the_membership_refused(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="starts on"):
        save(
            db_session,
            world,
            world.tl,
            member_target(world),
            WeekGoalChange("test_g_contacts", date(2026, 5, 18), 3),
        )


def test_week_goal_follows_the_same_who_may_rules(db_session: Session, world: World) -> None:
    with pytest.raises(GoalRefused, match="can't set goals"):
        save(
            db_session,
            world,
            world.peer_tl,
            member_target(world),
            WeekGoalChange("test_g_contacts", WEEK_7_DEC, 3),
        )
    with pytest.raises(GoalRefused, match="sets function goals"):
        save(
            db_session,
            world,
            world.lcvp,
            function_target(world),
            WeekGoalChange("test_g_eois", WEEK_7_DEC, 3),
        )


def test_week_goal_is_audited_by_key_and_week(db_session: Session, world: World) -> None:
    before = db_session.scalar(select(func.max(AuditLog.id))) or 0
    save(
        db_session,
        world,
        world.tl,
        member_target(world),
        WeekGoalChange("test_g_contacts", WEEK_7_DEC, 3),
    )
    [entry] = db_session.execute(select(AuditLog).where(AuditLog.id > before)).scalars()
    assert entry.diff == {"set": ["test_g_contacts@week 2026-12-07"], "cleared": []}


def test_goal_sheet_lists_week_goals_for_weeks_starting_in_its_months(
    db_session: Session, world: World
) -> None:
    target = function_target(world)
    save(
        db_session,
        world,
        world.lcvp,
        target,
        WeekGoalChange("test_g_contacts", date(2026, 11, 30), 1),  # a November Monday
        WeekGoalChange("test_g_contacts", WEEK_7_DEC, 2),
        WeekGoalChange("test_g_contacts", date(2027, 1, 25), 3),
    )
    result = sheet(db_session, world, world.lcvp, target)
    assert result.week_goals == {
        ("test_g_contacts", WEEK_7_DEC): 2,
        ("test_g_contacts", date(2027, 1, 25)): 3,
    }

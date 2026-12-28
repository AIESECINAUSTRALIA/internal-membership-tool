"""KPI goals at every level (MVP task 1.4, MVP doc section 11)."""

from datetime import date

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, AttributeAppliesTo, AttributeDataType
from app.models.membership import Membership, Team
from app.models.org import LC, Function
from app.models.reporting import KpiGoal
from app.repositories.attribute import AttributeValidationError
from app.repositories.kpi import set_metric_functions
from app.repositories.reporting import goals_for, set_goal
from tests.helpers import (
    make_attribute,
    make_function,
    make_kpi_attribute,
    make_lc,
    make_membership,
    make_person,
    make_position,
    make_team,
    make_term,
)

NOV = date(2026, 11, 1)


class _World:
    """Two LCs; LC A has a function, a team and a member. One KPI."""

    def __init__(self, db: Session) -> None:
        self.lc: LC = make_lc(db, name="Test LC A")
        self.other_lc: LC = make_lc(db, name="Test LC B")
        self.function: Function = make_function(db)
        term = make_term(db)
        self.team: Team = make_team(db, lc=self.lc, function=self.function, term=term)
        self.other_team: Team = make_team(
            db, lc=self.other_lc, function=self.function, term=term, name="Test Team B"
        )
        position = make_position(db)
        self.member: Membership = make_membership(
            db,
            person=make_person(db),
            lc=self.lc,
            position=position,
            term=term,
            function=self.function,
        )
        self.other_member: Membership = make_membership(
            db,
            person=make_person(db, email="test_bob@aiesec.net"),
            lc=self.other_lc,
            position=position,
            term=term,
            function=self.function,
        )
        self.kpi: Attribute = make_kpi_attribute(db)


@pytest.fixture
def world(db_session: Session) -> _World:
    return _World(db_session)


def _goal_count(db: Session) -> int:
    """Goals on this file's test KPI only (the local database may hold demo goals)."""
    return db.execute(
        select(func.count())
        .select_from(KpiGoal)
        .join(Attribute, Attribute.id == KpiGoal.attribute_id)
        .where(Attribute.key.like("test_%"))
    ).scalar_one()


def test_set_goal_creates_row(db_session: Session, world: _World) -> None:
    goal = set_goal(db_session, lc_id=world.lc.id, attribute=world.kpi, month=NOV, value=100)
    assert (goal.lc_id, goal.function_id, goal.team_id, goal.membership_id) == (
        world.lc.id,
        None,
        None,
        None,
    )
    assert (goal.month, goal.value) == (NOV, 100)


def test_set_goal_at_each_level(db_session: Session, world: _World) -> None:
    common = {"lc_id": world.lc.id, "attribute": world.kpi, "month": NOV}
    set_goal(db_session, **common, value=1000)
    set_goal(db_session, **common, value=500, function_id=world.function.id)
    set_goal(db_session, **common, value=200, team_id=world.team.id)
    set_goal(db_session, **common, value=50, membership_id=world.member.id)
    assert _goal_count(db_session) == 4


def test_set_goal_updates_existing(db_session: Session, world: _World) -> None:
    common = {"lc_id": world.lc.id, "attribute": world.kpi, "month": NOV}
    set_goal(db_session, **common, value=10)
    lc_goal = set_goal(db_session, **common, value=20)
    set_goal(db_session, **common, value=5, membership_id=world.member.id)
    member_goal = set_goal(db_session, **common, value=7, membership_id=world.member.id)

    assert _goal_count(db_session) == 2
    assert lc_goal.value == 20
    assert member_goal.value == 7


def test_two_lc_level_goals_are_rejected_by_the_database(
    db_session: Session, world: _World
) -> None:
    for value in (1, 2):
        db_session.add(
            KpiGoal(lc_id=world.lc.id, attribute_id=world.kpi.id, month=NOV, value=value)
        )
    with pytest.raises(IntegrityError) as exc:
        db_session.flush()
    assert "uq_kpi_goal_level_metric_month" in str(exc.value)


def test_set_goal_refuses_two_levels(db_session: Session, world: _World) -> None:
    with pytest.raises(AttributeValidationError):
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=world.kpi,
            month=NOV,
            value=1,
            function_id=world.function.id,
            team_id=world.team.id,
        )


def test_set_goal_refuses_team_or_member_from_another_lc(
    db_session: Session, world: _World
) -> None:
    common = {"lc_id": world.lc.id, "attribute": world.kpi, "month": NOV, "value": 1}
    with pytest.raises(AttributeValidationError):
        set_goal(db_session, **common, team_id=world.other_team.id)
    with pytest.raises(AttributeValidationError):
        set_goal(db_session, **common, membership_id=world.other_member.id)


def test_set_goal_refuses_function_that_cannot_use_metric(
    db_session: Session, world: _World
) -> None:
    other_function = make_function(db_session, key="test_er", label="Test ER")
    set_metric_functions(db_session, world.kpi, [other_function.id])
    with pytest.raises(AttributeValidationError):
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=world.kpi,
            month=NOV,
            value=1,
            function_id=world.function.id,
        )


def test_set_goal_normalises_month(db_session: Session, world: _World) -> None:
    goal = set_goal(
        db_session, lc_id=world.lc.id, attribute=world.kpi, month=date(2026, 11, 15), value=1
    )
    assert goal.month == NOV


def test_set_goal_refuses_non_kpi(db_session: Session, world: _World) -> None:
    field = make_attribute(
        db_session, applies_to=AttributeAppliesTo.PERSON, data_type=AttributeDataType.TEXT
    )
    with pytest.raises(AttributeValidationError):
        set_goal(db_session, lc_id=world.lc.id, attribute=field, month=NOV, value=1)


def test_goal_month_must_be_first_of_month(db_session: Session, world: _World) -> None:
    with pytest.raises(IntegrityError) as exc:
        db_session.execute(
            text(
                "INSERT INTO kpi_goal (lc_id, attribute_id, month, value) "
                "VALUES (:lc, :attr, '2026-11-15', 1)"
            ),
            {"lc": world.lc.id, "attr": world.kpi.id},
        )
    assert "ck_kpi_goal_first_of_month" in str(exc.value)


def test_goals_for_filters_by_lc_metric_and_range(db_session: Session, world: _World) -> None:
    other_kpi = make_kpi_attribute(db_session, key="test_other_kpi", label="Other KPI")
    for month in (date(2026, 10, 1), NOV, date(2026, 12, 1)):
        set_goal(db_session, lc_id=world.lc.id, attribute=world.kpi, month=month, value=10)
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=world.kpi,
            month=month,
            value=3,
            membership_id=world.member.id,
        )
        set_goal(db_session, lc_id=world.other_lc.id, attribute=world.kpi, month=month, value=9)
        set_goal(db_session, lc_id=world.lc.id, attribute=other_kpi, month=month, value=8)

    goals = goals_for(
        db_session,
        lc_ids=[world.lc.id],
        attribute_ids=[world.kpi.id],
        start=date(2026, 11, 10),
        end=date(2026, 12, 5),
    )

    # Ordered by month; both levels (LC and member) are returned for each month.
    assert [g.month for g in goals] == [NOV, NOV, date(2026, 12, 1), date(2026, 12, 1)]
    assert {(g.month, g.membership_id) for g in goals} == {
        (NOV, None),
        (NOV, world.member.id),
        (date(2026, 12, 1), None),
        (date(2026, 12, 1), world.member.id),
    }
    assert {g.lc_id for g in goals} == {world.lc.id}
    assert {g.attribute_id for g in goals} == {world.kpi.id}


# --- Team and member goals: the metric must suit them (schema review 2026-12-10) ---


def _metric_for_another_function(db: Session, world: _World) -> Attribute:
    other = make_function(db, key="test_er", label="Test ER")
    set_metric_functions(db, world.kpi, [other.id])
    return world.kpi


def test_team_goal_refuses_metric_its_function_cannot_use(
    db_session: Session, world: _World
) -> None:
    metric = _metric_for_another_function(db_session, world)
    with pytest.raises(AttributeValidationError):
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=metric,
            month=NOV,
            value=1,
            team_id=world.team.id,
        )


def test_member_goal_refuses_metric_their_function_cannot_use(
    db_session: Session, world: _World
) -> None:
    metric = _metric_for_another_function(db_session, world)
    with pytest.raises(AttributeValidationError):
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=metric,
            month=NOV,
            value=1,
            membership_id=world.member.id,
        )

    # A member with no function (e.g. an LCP) can't have it either.
    world.member.function_id = None
    db_session.flush()
    with pytest.raises(AttributeValidationError):
        set_goal(
            db_session,
            lc_id=world.lc.id,
            attribute=metric,
            month=NOV,
            value=1,
            membership_id=world.member.id,
        )


# --- Member goals must fall inside the membership (Tech Lead, 2026-12-10) ---


def _member_goal(db: Session, world: _World, month: date) -> KpiGoal:
    return set_goal(
        db,
        lc_id=world.lc.id,
        attribute=world.kpi,
        month=month,
        value=1,
        membership_id=world.member.id,
    )


def test_member_goal_month_must_overlap_membership(db_session: Session, world: _World) -> None:
    world.member.start_date = date(2026, 3, 1)
    world.member.end_date = date(2026, 11, 15)
    db_session.flush()

    _member_goal(db_session, world, date(2026, 3, 1))
    _member_goal(db_session, world, date(2026, 11, 1))  # ends mid-November: still allowed
    for outside in (date(2026, 2, 1), date(2026, 12, 1)):
        with pytest.raises(AttributeValidationError):
            _member_goal(db_session, world, outside)


def test_member_goal_open_ended_membership(db_session: Session, world: _World) -> None:
    world.member.start_date = date(2026, 3, 1)
    world.member.end_date = None
    db_session.flush()
    assert _member_goal(db_session, world, date(2027, 6, 1)).month == date(2027, 6, 1)


def test_set_goal_twice_keeps_one_row_atomic_upsert(db_session: Session, world: _World) -> None:
    common = {"lc_id": world.lc.id, "attribute": world.kpi, "month": NOV}
    first = set_goal(db_session, **common, value=10, team_id=world.team.id)
    second = set_goal(db_session, **common, value=12, team_id=world.team.id)
    assert first.id == second.id
    assert second.value == 12
    assert _goal_count(db_session) == 1


@pytest.mark.parametrize("value", [-1, 10_000_000_000])
def test_set_goal_refuses_out_of_range(db_session: Session, world: _World, value: float) -> None:
    # The test KPI is a count (min 0); the column holds at most 9,999,999,999.99.
    with pytest.raises(AttributeValidationError):
        set_goal(db_session, lc_id=world.lc.id, attribute=world.kpi, month=NOV, value=value)


def test_set_goal_allows_negative_nps_goal(db_session: Session, world: _World) -> None:
    nps = make_kpi_attribute(db_session, key="test_goal_nps", label="Test Goal NPS", minimum=-100)
    nps.validation = {"min": -100, "max": 100}
    db_session.flush()
    goal = set_goal(db_session, lc_id=world.lc.id, attribute=nps, month=NOV, value=-20)
    assert goal.value == -20
    with pytest.raises(AttributeValidationError):
        set_goal(db_session, lc_id=world.lc.id, attribute=nps, month=NOV, value=101)

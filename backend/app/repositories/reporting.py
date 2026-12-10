"""KPI goals (MVP task 1.4, docs/data-model.md "kpi_goal").

Weeks aren't here: they're calculated in `app/core/weeks.py`. `set_goal` is the
write path for `kpi_goal`; it has no audit entry or permission check because its
callers differ. The goals API (task 3.4) adds both. The goal import (1.8) and the
demo seed (1.7) call it directly.
"""

from collections.abc import Collection, Sequence
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, AttributeAppliesTo
from app.models.membership import Membership, Team
from app.models.reporting import KpiGoal
from app.repositories.attribute import AttributeValidationError
from app.repositories.kpi import is_metric_available

# ---------------------------------------------------------------------------
# Goals (kpi_goal)
# ---------------------------------------------------------------------------


def _check_goal_target(
    session: Session,
    *,
    lc_id: int,
    attribute: Attribute,
    function_id: int | None,
    team_id: int | None,
    membership_id: int | None,
    month: date,
) -> None:
    """The checks a foreign key can't make. Raises `AttributeValidationError`.

    `month` is the 1st of the goal's month. Every level gets the same metric check
    as a function goal: a team or member can only have goals for metrics their
    function uses, or the goal could never be met and would inflate the sum one
    level up."""
    if attribute.applies_to != AttributeAppliesTo.KPI:
        raise AttributeValidationError(f"{attribute.key} is not a KPI attribute")

    levels_given = [x for x in (function_id, team_id, membership_id) if x is not None]
    if len(levels_given) > 1:
        raise AttributeValidationError(
            "A goal is for one level: give at most one of function, team or member"
        )

    # A metric that isn't active can still have goals: EXPA and SONA numbers
    # are seeded inactive because nobody types them in, but MC sets goals for them.
    if function_id is not None and not is_metric_available(session, attribute, function_id):
        raise AttributeValidationError(f"{attribute.key} isn't tracked by that function")

    if team_id is not None:
        team = session.get(Team, team_id)
        if team is None or team.lc_id != lc_id:
            raise AttributeValidationError(f"Team {team_id} isn't in LC {lc_id}")
        if not is_metric_available(session, attribute, team.function_id):
            raise AttributeValidationError(f"{attribute.key} isn't tracked by that team's function")

    if membership_id is not None:
        membership = session.get(Membership, membership_id)
        if membership is None or membership.lc_id != lc_id:
            raise AttributeValidationError(f"Membership {membership_id} isn't in LC {lc_id}")
        if not is_metric_available(session, attribute, membership.function_id):
            raise AttributeValidationError(
                f"{attribute.key} isn't tracked by this member's function"
            )
        _check_month_inside_membership(membership, month)


def _check_month_inside_membership(membership: Membership, month: date) -> None:
    """A member goal's month must overlap the membership (Tech Lead, 2026-12-10).
    A membership ending mid-month can still have a goal for that month. No end
    date means the membership is still running."""
    last_day = _last_day_of_month(month)
    if last_day < membership.start_date:
        raise AttributeValidationError(
            f"This membership starts on {_day(membership.start_date)}, "
            f"so it can't have a goal for {month:%b %Y}"
        )
    if membership.end_date is not None and month > membership.end_date:
        raise AttributeValidationError(
            f"This membership ends on {_day(membership.end_date)}, "
            f"so it can't have a goal for {month:%b %Y}"
        )


def _day(day: date) -> str:
    """'15 Nov 2026' (no leading zero, on every platform)."""
    return f"{day.day} {day:%b %Y}"


def _last_day_of_month(first: date) -> date:
    next_month = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def set_goal(
    session: Session,
    *,
    lc_id: int,
    attribute: Attribute,
    month: date,
    value: float,
    function_id: int | None = None,
    team_id: int | None = None,
    membership_id: int | None = None,
) -> KpiGoal:
    """Set the goal for one level, metric and month, replacing any goal already
    there (an upsert, never a second row).

    The level is the one optional id given (none = an LC goal). `month` may be any
    day of the month: it is stored as the 1st. Raises `AttributeValidationError`
    when the metric isn't a KPI, more than one level is given, the function, team
    or member can't use the metric, the team or member belongs to another LC, or
    a member goal's month is outside the membership.
    """
    first_of_month = month.replace(day=1)
    _check_goal_target(
        session,
        lc_id=lc_id,
        attribute=attribute,
        function_id=function_id,
        team_id=team_id,
        membership_id=membership_id,
        month=first_of_month,
    )

    # IS NOT DISTINCT FROM matches NULL to NULL, like the unique constraint does.
    existing = session.execute(
        select(KpiGoal).where(
            KpiGoal.lc_id == lc_id,
            KpiGoal.function_id.is_not_distinct_from(function_id),
            KpiGoal.team_id.is_not_distinct_from(team_id),
            KpiGoal.membership_id.is_not_distinct_from(membership_id),
            KpiGoal.attribute_id == attribute.id,
            KpiGoal.month == first_of_month,
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.value = value
        session.flush()
        return existing

    goal = KpiGoal(
        lc_id=lc_id,
        function_id=function_id,
        team_id=team_id,
        membership_id=membership_id,
        attribute_id=attribute.id,
        month=first_of_month,
        value=value,
    )
    session.add(goal)
    session.flush()
    return goal


def goals_for(
    session: Session,
    *,
    lc_ids: Collection[int],
    attribute_ids: Collection[int],
    start: date,
    end: date,
) -> Sequence[KpiGoal]:
    """The monthly goals, at **every** level, for these LCs and metrics whose month
    overlaps `[start, end]`. Ordered by LC, metric and month.

    This returns raw rows only. Choosing which level a view compares against
    (set at this level, else the sum one level down) and prorating part months
    belong to the goal-vs-actual query (task 5.1).
    """
    stmt = (
        select(KpiGoal)
        .where(
            KpiGoal.lc_id.in_(lc_ids),
            KpiGoal.attribute_id.in_(attribute_ids),
            # A month overlaps the range when it starts on or before `end` and
            # `start` falls on or before the month's last day, i.e. its 1st is on
            # or after the 1st of `start`'s month.
            KpiGoal.month <= end,
            KpiGoal.month >= start.replace(day=1),
        )
        .order_by(KpiGoal.lc_id, KpiGoal.attribute_id, KpiGoal.month, KpiGoal.id)
    )
    return session.execute(stmt).scalars().all()

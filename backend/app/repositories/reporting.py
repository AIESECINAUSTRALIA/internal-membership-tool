"""KPI goals (MVP task 1.4, docs/data-model.md "kpi_goal").

Weeks aren't here: they're calculated in `app/core/weeks.py`. `set_goal` is the
write path for `kpi_goal`; it has no audit entry or permission check because its
callers differ. The goal import (1.8) and the demo seed (1.7) call it directly.
Goals set in the app go through `save_goals` (MVP task 3.4), which adds who may
set what (`can_set_goal`), the owner rule, weekly input and the audit entry.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.permissions import GoalLevel, MembershipContext, can_set_goal
from app.models.attribute import Attribute, AttributeAppliesTo, MetricAggregation
from app.models.membership import Membership, Team
from app.models.org import Function
from app.models.reporting import KpiGoal, KpiWeekGoal
from app.repositories.attribute import AttributeValidationError
from app.repositories.kpi import (
    is_metric_available,
    metric_available_to,
    metric_bounds,
    metric_owners,
    month_starts,
)
from app.repositories.membership import build_membership_context

# `kpi_goal.value` is Numeric(12, 2): anything bigger fails in Postgres.
GOAL_LIMIT = 9_999_999_999.99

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
    month: date | None,
) -> None:
    """The checks a foreign key can't make. Raises `AttributeValidationError`.

    `month` is the 1st of the goal's month; None for a week goal, whose week is
    checked against the membership by `set_week_goal` instead.

    Every level gets the same metric check as a function goal: a team or member can
    only have goals for metrics their function uses, or the goal could never be met
    and would inflate the sum one level up."""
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
        if month is not None:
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


def _check_week_inside_membership(membership: Membership, week_start: date) -> None:
    """A member's week goal must be for a week that overlaps the membership, like a
    month goal (a membership ending mid-week can still have a goal for that week)."""
    week_end = week_start + timedelta(days=6)
    if week_end < membership.start_date:
        raise AttributeValidationError(
            f"This membership starts on {_day(membership.start_date)}, "
            f"so it can't have a goal for the week of {_day(week_start)}"
        )
    if membership.end_date is not None and week_start > membership.end_date:
        raise AttributeValidationError(
            f"This membership ends on {_day(membership.end_date)}, "
            f"so it can't have a goal for the week of {_day(week_start)}"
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
    or member can't use the metric, the team or member belongs to another LC, a
    member goal's month is outside the membership, or the value is out of range
    (`goal_value_problem`).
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

    problem = goal_value_problem(attribute, value)
    if problem is not None:
        raise AttributeValidationError(problem)

    # One statement, so two saves at the same moment can't both insert: the second
    # updates the first's row (`uq_kpi_goal_level_metric_month`, NULLS NOT DISTINCT).
    statement = (
        insert(KpiGoal)
        .values(
            lc_id=lc_id,
            function_id=function_id,
            team_id=team_id,
            membership_id=membership_id,
            attribute_id=attribute.id,
            month=first_of_month,
            value=value,
        )
        .on_conflict_do_update(constraint="uq_kpi_goal_level_metric_month", set_={"value": value})
        .returning(KpiGoal)
    )
    goal = session.scalars(statement, execution_options={"populate_existing": True}).one()
    session.flush()
    return goal


def set_week_goal(
    session: Session,
    *,
    lc_id: int,
    attribute: Attribute,
    week_start: date,
    value: float,
    function_id: int | None = None,
    team_id: int | None = None,
    membership_id: int | None = None,
) -> KpiWeekGoal:
    """Set the goal for one level, metric and specific week (an upsert), replacing the
    month's spread-out figure for that week only. 0 is stored: "no goal this week".

    Exactly one level id must be given. Raises `AttributeValidationError` for the same
    reasons as `set_goal`, and when `week_start` isn't a Monday or a member's week
    doesn't overlap the membership.
    """
    if week_start.weekday() != 0:
        raise AttributeValidationError(
            f"A week goal is for a week starting on a Monday, not {_day(week_start)}"
        )
    if sum(x is not None for x in (function_id, team_id, membership_id)) != 1:
        raise AttributeValidationError("A week goal is for one function, team or member")
    _check_goal_target(
        session,
        lc_id=lc_id,
        attribute=attribute,
        function_id=function_id,
        team_id=team_id,
        membership_id=membership_id,
        month=None,
    )
    if membership_id is not None:
        membership = session.get(Membership, membership_id)
        assert membership is not None  # checked by _check_goal_target
        _check_week_inside_membership(membership, week_start)

    problem = goal_value_problem(attribute, value)
    if problem is not None:
        raise AttributeValidationError(problem)

    statement = (
        insert(KpiWeekGoal)
        .values(
            lc_id=lc_id,
            function_id=function_id,
            team_id=team_id,
            membership_id=membership_id,
            attribute_id=attribute.id,
            week_start=week_start,
            value=value,
        )
        .on_conflict_do_update(
            constraint="uq_kpi_week_goal_level_metric_week", set_={"value": value}
        )
        .returning(KpiWeekGoal)
    )
    goal = session.scalars(statement, execution_options={"populate_existing": True}).one()
    session.flush()
    return goal


def clear_week_goal(
    session: Session,
    *,
    lc_id: int,
    attribute: Attribute,
    week_start: date,
    function_id: int | None = None,
    team_id: int | None = None,
    membership_id: int | None = None,
) -> bool:
    """Remove one week's own goal, so that week shows the month's figure again. True if
    there was one."""
    result = session.execute(
        delete(KpiWeekGoal).where(
            KpiWeekGoal.lc_id == lc_id,
            KpiWeekGoal.function_id.is_not_distinct_from(function_id),
            KpiWeekGoal.team_id.is_not_distinct_from(team_id),
            KpiWeekGoal.membership_id.is_not_distinct_from(membership_id),
            KpiWeekGoal.attribute_id == attribute.id,
            KpiWeekGoal.week_start == week_start,
        )
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


def goal_value_problem(attribute: Attribute, value: float) -> str | None:
    """Why `value` can't be a goal for `attribute`, or None if it can: the metric's own
    limits (counts from 0, NPS from -100 to 100, so a negative NPS goal is fine) and
    what `Numeric(12, 2)` can hold."""
    low, high = metric_bounds(attribute)
    if (low is not None and value < low) or (high is not None and value > high):
        low_text = "" if low is None else f"from {low:g} "
        high_text = "" if high is None else f"up to {high:g}"
        return f"{attribute.label}: a goal must be {low_text}{high_text}".strip() + "."
    if abs(value) > GOAL_LIMIT:
        return f"{attribute.label}: that goal is too large."
    return None


def clear_goal(
    session: Session,
    *,
    lc_id: int,
    attribute: Attribute,
    month: date,
    function_id: int | None = None,
    team_id: int | None = None,
    membership_id: int | None = None,
) -> bool:
    """Remove the goal at one level, metric and month, so the level rule falls back to
    the level below. True if there was one."""
    result = session.execute(
        delete(KpiGoal).where(
            KpiGoal.lc_id == lc_id,
            KpiGoal.function_id.is_not_distinct_from(function_id),
            KpiGoal.team_id.is_not_distinct_from(team_id),
            KpiGoal.membership_id.is_not_distinct_from(membership_id),
            KpiGoal.attribute_id == attribute.id,
            KpiGoal.month == month.replace(day=1),
        )
    )
    return bool(result.rowcount)  # type: ignore[attr-defined]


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


# ---------------------------------------------------------------------------
# Setting goals from the app (MVP task 3.4, section 11)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GoalTarget:
    """Whose goal: a function of an LC, a team, or one membership."""

    level: GoalLevel
    lc_id: int
    function_id: int | None = None
    team_id: int | None = None
    membership_id: int | None = None


@dataclass(frozen=True)
class GoalChange:
    """One goal cell the person changed. `value` None or 0 means "no goal". With
    `per="week"` the value is per week and is stored per month (count metrics
    only)."""

    metric_key: str
    month: date
    value: float | None
    per: Literal["month", "week"] = "month"


@dataclass(frozen=True)
class WeekGoalChange:
    """One week's own goal the person changed (Tech Lead, 2026-12-29). `week` is the
    Monday. `value` None removes it (the week goes back to the month's figure); 0 is
    kept and means "no goal this week"."""

    metric_key: str
    week: date
    value: float | None


class GoalRefused(Exception):
    """A goal save that can't go ahead. `message` is shown to the person, so it never
    holds personal data."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GoalsNotVisible(Exception):
    """The actor may not see this target's goals (answered as 404)."""


@dataclass(frozen=True)
class GoalSheet:
    """A goal editor's contents: metrics × months for one target."""

    target: GoalTarget
    metrics: Sequence[Attribute]
    months: list[date]
    # (metric key, 1st of month) -> the goal set at exactly this level.
    goals: dict[tuple[str, date], float]
    # (metric key, week's Monday) -> a goal set for that week only, for weeks whose
    # Monday is in one of `months`.
    week_goals: dict[tuple[str, date], float]
    can_edit: bool
    # Function goals only count for the owning function (section 11, "Owned numbers").
    # metric key -> may this target's function hold the goal?
    owned: dict[str, bool]
    # metric key -> who owns it, e.g. "BnM", for owned-elsewhere metrics.
    owner_labels: dict[str, str]


@dataclass(frozen=True)
class _Resolved:
    """A goal target with what the checks need: its function and, for a member, its
    permission context."""

    function_id: int | None
    team_id: int | None
    membership: Membership | None
    context: MembershipContext | None


def _resolve(session: Session, target: GoalTarget, today: date) -> _Resolved:
    """Look the target up. An id that doesn't exist, or isn't in `target.lc_id`, is
    answered like a target you may not see."""
    if target.level == "function":
        if target.function_id is None or session.get(Function, target.function_id) is None:
            raise GoalsNotVisible()
        return _Resolved(target.function_id, None, None, None)
    if target.level == "team":
        team = session.get(Team, target.team_id) if target.team_id else None
        if team is None or team.lc_id != target.lc_id:
            raise GoalsNotVisible()
        return _Resolved(team.function_id, team.id, None, None)
    membership = session.get(Membership, target.membership_id) if target.membership_id else None
    if membership is None or membership.lc_id != target.lc_id:
        raise GoalsNotVisible()
    context = build_membership_context(session, membership, as_of=today)
    return _Resolved(membership.function_id, None, membership, context)


def _may_set(
    actor_memberships: Sequence[MembershipContext], target: GoalTarget, resolved: _Resolved
) -> bool:
    return can_set_goal(
        actor_memberships,
        level=target.level,
        lc_id=target.lc_id,
        function_id=resolved.function_id,
        team_id=resolved.team_id,
        target=resolved.context,
    )


def _owner_labels(session: Session, attribute: Attribute) -> list[str]:
    owners = metric_owners(session, attribute.id)
    if not owners:
        return []
    rows = session.execute(select(Function.label).where(Function.id.in_(owners))).scalars()
    return sorted(rows)


def _days_in_month(month: date) -> int:
    return _last_day_of_month(month.replace(day=1)).day


def save_goals(
    session: Session,
    *,
    actor_memberships: Sequence[MembershipContext],
    target: GoalTarget,
    changes: Sequence[GoalChange | WeekGoalChange],
    actor_membership_id: int,
    today: date,
) -> None:
    """Save goal cells for one target, all or nothing (section 11, plan D10–D11).

    Checks, before anything is written: the actor may set goals for the target
    (`can_set_goal`); the metric exists; a function goal on an owned metric is for an
    owning function; a weekly value is for a count (`sum`) metric. A value of 0 or
    None removes the goal. `set_goal` then checks the rest (the metric is used by the
    target's function, a member goal's month is inside the membership, the range).
    A `WeekGoalChange` sets one week's own goal instead (`set_week_goal`).

    One `kpi_goal.save` audit entry: metric keys, months and weeks only.
    """
    resolved = _resolve(session, target, today)
    if not _may_set(actor_memberships, target, resolved):
        raise GoalRefused("You can't set goals for this.")

    level_ids = {
        "function_id": target.function_id if target.level == "function" else None,
        "team_id": target.team_id if target.level == "team" else None,
        "membership_id": target.membership_id if target.level == "member" else None,
    }
    diff: dict[str, list[str]] = {"set": [], "cleared": []}
    try:
        with session.begin_nested():
            for change in changes:
                _save_one(session, target, level_ids, change, diff)
    except AttributeValidationError as exc:
        raise GoalRefused(str(exc)) from exc

    if any(diff.values()):
        level_id = level_ids[f"{'membership' if target.level == 'member' else target.level}_id"]
        record_audit(
            session,
            action="kpi_goal.save",
            resource_type="kpi_goal",
            resource_id=None,
            summary=f"Saved goals for {target.level} {level_id}",
            actor_membership_id=actor_membership_id,
            diff=diff,
        )


def _goal_metric(session: Session, target: GoalTarget, metric_key: str) -> Attribute:
    """The metric a goal change is for, after the owner rule (section 11)."""
    attribute = session.execute(
        select(Attribute).where(
            Attribute.key == metric_key, Attribute.applies_to == AttributeAppliesTo.KPI
        )
    ).scalar_one_or_none()
    if attribute is None:
        raise GoalRefused(f"Unknown metric: {metric_key}.")

    if target.level == "function":
        owners = metric_owners(session, attribute.id)
        if owners and target.function_id not in owners:
            raise GoalRefused(
                f"Only {' or '.join(_owner_labels(session, attribute))} sets function "
                f"goals for {attribute.label}."
            )
    return attribute


def _save_one(
    session: Session,
    target: GoalTarget,
    level_ids: dict[str, int | None],
    change: GoalChange | WeekGoalChange,
    diff: dict[str, list[str]],
) -> None:
    attribute = _goal_metric(session, target, change.metric_key)
    if isinstance(change, WeekGoalChange):
        _save_week(session, target, level_ids, attribute, change, diff)
        return

    month = change.month.replace(day=1)
    label = f"{attribute.key}@{month.isoformat()}"
    if change.value is None or change.value == 0:
        if clear_goal(session, lc_id=target.lc_id, attribute=attribute, month=month, **level_ids):
            diff["cleared"].append(label)
        return

    value = change.value
    if not float(value).is_integer():
        # Whole numbers only, like Tracking (Tech Lead, 2026-12-29).
        raise GoalRefused(f"{attribute.label}: enter a whole number.")
    if change.per == "week":
        if attribute.aggregation != MetricAggregation.SUM:
            raise GoalRefused(
                f"{attribute.label} is averaged or a latest value: set its goal per month."
            )
        # A weekly count becomes the month's: × days in the month ÷ 7, rounded to a
        # whole number so the goal shows as one in every box.
        value = round(value * _days_in_month(month) / 7)

    set_goal(
        session, lc_id=target.lc_id, attribute=attribute, month=month, value=value, **level_ids
    )
    diff["set"].append(label)


def _save_week(
    session: Session,
    target: GoalTarget,
    level_ids: dict[str, int | None],
    attribute: Attribute,
    change: WeekGoalChange,
    diff: dict[str, list[str]],
) -> None:
    label = f"{attribute.key}@week {change.week.isoformat()}"
    if change.value is None:
        if clear_week_goal(
            session, lc_id=target.lc_id, attribute=attribute, week_start=change.week, **level_ids
        ):
            diff["cleared"].append(label)
        return
    if not float(change.value).is_integer():
        raise GoalRefused(f"{attribute.label}: enter a whole number.")
    set_week_goal(
        session,
        lc_id=target.lc_id,
        attribute=attribute,
        week_start=change.week,
        value=change.value,
        **level_ids,
    )
    diff["set"].append(label)


def goal_sheet(
    session: Session,
    *,
    actor_memberships: Sequence[MembershipContext],
    actor_person_id: int,
    target: GoalTarget,
    start: date,
    end: date,
    today: date,
) -> GoalSheet:
    """The goals set at exactly this target's level, for every metric its function
    uses (active or not: EXPA and SONA numbers have goals too) and every month in
    `[start, end]`.

    Visible to whoever may set them, and to a member for their own goals (read only).
    Raises `GoalsNotVisible` otherwise (plan D10a).
    """
    resolved = _resolve(session, target, today)
    can_edit = _may_set(actor_memberships, target, resolved)
    own = resolved.membership is not None and resolved.membership.person_id == actor_person_id
    if not can_edit and not own:
        raise GoalsNotVisible()

    metrics = (
        session.execute(
            select(Attribute)
            .where(
                Attribute.applies_to == AttributeAppliesTo.KPI,
                metric_available_to(resolved.function_id),
            )
            .order_by(Attribute.label)
        )
        .scalars()
        .all()
    )
    months = month_starts(start, end)
    rows = session.execute(
        select(KpiGoal).where(
            KpiGoal.lc_id == target.lc_id,
            KpiGoal.function_id.is_not_distinct_from(
                target.function_id if target.level == "function" else None
            ),
            KpiGoal.team_id.is_not_distinct_from(
                target.team_id if target.level == "team" else None
            ),
            KpiGoal.membership_id.is_not_distinct_from(
                target.membership_id if target.level == "member" else None
            ),
            KpiGoal.attribute_id.in_([m.id for m in metrics]),
            KpiGoal.month.in_(months),
        )
    ).scalars()
    keys = {m.id: m.key for m in metrics}

    owned: dict[str, bool] = {}
    owner_labels: dict[str, str] = {}
    for metric in metrics:
        owners = metric_owners(session, metric.id)
        owned[metric.key] = target.level != "function" or not owners or target.function_id in owners
        if not owned[metric.key]:
            owner_labels[metric.key] = " or ".join(_owner_labels(session, metric))

    week_rows = (
        session.execute(
            select(KpiWeekGoal).where(
                KpiWeekGoal.lc_id == target.lc_id,
                KpiWeekGoal.function_id.is_not_distinct_from(
                    target.function_id if target.level == "function" else None
                ),
                KpiWeekGoal.team_id.is_not_distinct_from(
                    target.team_id if target.level == "team" else None
                ),
                KpiWeekGoal.membership_id.is_not_distinct_from(
                    target.membership_id if target.level == "member" else None
                ),
                KpiWeekGoal.attribute_id.in_([m.id for m in metrics]),
                # A week belongs to the month its Monday is in.
                KpiWeekGoal.week_start.between(months[0], _last_day_of_month(months[-1])),
            )
        )
        .scalars()
        .all()
        if months
        else []
    )

    return GoalSheet(
        target=target,
        metrics=metrics,
        months=months,
        goals={(keys[g.attribute_id], g.month): g.value for g in rows},
        week_goals={(keys[g.attribute_id], g.week_start): g.value for g in week_rows},
        can_edit=can_edit,
        owned=owned,
        owner_labels=owner_labels,
    )

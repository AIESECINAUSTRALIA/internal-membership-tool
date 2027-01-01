"""Tracking by week: the scorecard grid and saving its cells (MVP step 3.1).

The decisions behind this module are in docs/design/tracking-and-goals.md. In short:

- **One row per membership, metric and week** for numbers entered in the app
  (`source` self or leader). The partial unique index `uq_kpi_record_tracked_week`
  enforces it in the database.
- **A blank cell means "not reported"**, so it has no row. Clearing a cell deletes its
  row. A 0 is a real value and is stored.
- **Own numbers** can be changed until the end of the month after the week ends
  (`own_edit_deadline`). Leaders above the person may correct any week.
- **Rows from other sources** (`import`, `system`, e.g. SONA's monthly numbers) are
  shown read-only and never overwritten here.

Permission is decided **here**, for every week a save touches, not by the caller, so
no endpoint can skip the check. Nothing here commits: the endpoint does, after
`lock_memberships` and `save_cells` succeed.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.permissions import (
    NO_PERSON,
    MembershipContext,
    TrackAccess,
    TrackAction,
    can_track,
    grant_covers,
)
from app.core.weeks import Week, week_of
from app.models.attribute import Attribute, AttributeAppliesTo, MetricAggregation
from app.models.kpi import KpiRecord, KpiSource
from app.models.membership import Membership, Team, TeamMember
from app.models.org import Function, Term
from app.models.reporting import KpiGoal, KpiWeekGoal
from app.repositories.kpi import (
    is_metric_available,
    metric_bounds,
    metrics_for_function,
    record_kpi,
)
from app.repositories.membership import build_membership_context

# Why a week can't be changed, sent to the browser so it shows the real reason.
LockReason = Literal["not_started", "outside_membership", "closed", "no_permission"]


# `kpi_record.value_number` is Numeric(12, 2): anything bigger fails in Postgres.
KPI_VALUE_MAX = 9_999_999_999.99
# The sources a person or their leader enters in Tracking. Any other source is
# read-only here.
TRACKED_SOURCES = (KpiSource.SELF, KpiSource.LEADER)
SOURCE_LABELS = {KpiSource.IMPORT: "an import", KpiSource.SYSTEM: "SONA"}


class TrackingRefused(Exception):
    """A save that can't go ahead. `message` is shown to the person, so it never
    holds personal data (names, emails)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class TrackingNotVisible(Exception):
    """The actor may not see this membership's numbers (answered as 404)."""


@dataclass(frozen=True)
class Cell:
    value: float
    source: KpiSource


@dataclass(frozen=True)
class CellChange:
    """One cell the person changed. `value` None clears the cell."""

    week_start: date
    metric_key: str
    value: float | None


@dataclass(frozen=True)
class TrackingGrid:
    """What the scorecard grid shows for one membership over some weeks."""

    membership_id: int
    access: TrackAccess
    metrics: Sequence[Attribute]
    weeks: list[Week]
    # (metric key, week's Monday) -> the stored value. A missing key is a blank cell.
    cells: dict[tuple[str, date], Cell] = field(default_factory=dict)
    # Week's Monday -> may the actor enter numbers for that week?
    editable: dict[date, bool] = field(default_factory=dict)
    # Week's Monday -> why it can't be changed (None when it can).
    lock_reasons: dict[date, LockReason | None] = field(default_factory=dict)
    # Cells holding an import or SONA row: shown, never changed here.
    locked_cells: set[tuple[str, date]] = field(default_factory=set)
    # (metric key, week's Monday) -> the member's own goal for that week (D12).
    weekly_goals: dict[tuple[str, date], float] = field(default_factory=dict)


# --- Dates -------------------------------------------------------------------


def _last_day_of_month(day: date) -> date:
    next_month = date(day.year + day.month // 12, day.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def own_edit_deadline(week: Week) -> date:
    """The last day a person may change their own numbers for `week`: the end of the
    month after the month the week ends in (Tech Lead, 2026-12-28). The week of
    28 Dec – 3 Jan ends in January, so it closes on 28 February. Monthly figures
    settle after that; a leader can still correct them."""
    end_month = _last_day_of_month(week.end)
    return _last_day_of_month(end_month + timedelta(days=1))


def latest_allowed_week_start(today: date) -> date:
    """The latest Monday a week may start on to take numbers: one day after the
    server's date. The server runs on UTC, so until mid-morning Monday in Australia
    its date is still Sunday. Replaced by the timezone fix flagged for v1
    (spec §4.1)."""
    return today + timedelta(days=1)


def _covers(membership: Membership, week: Week) -> bool:
    """Does the membership's time overlap the week at all?"""
    if week.end < membership.start_date:
        return False
    return membership.end_date is None or week.start <= membership.end_date


def weekly_goal(monthly: float, aggregation: MetricAggregation, week: Week) -> float:
    """A monthly goal shown as a weekly one (plan D12). Counts are spread over the
    month's days (× 7 ÷ days in the month of the week's Monday); an average or a
    latest value means the same per week as per month."""
    if aggregation != MetricAggregation.SUM:
        return monthly
    days = _last_day_of_month(week.start).day
    return round(monthly * 7 / days, 2)


# --- Access ------------------------------------------------------------------


def _access(
    session: Session,
    actor_memberships: Sequence[MembershipContext],
    actor_person_id: int,
    membership: Membership,
    week: Week,
    action: TrackAction,
) -> TrackAccess | None:
    """`can_track` with the target's team taken during the week, not today (plan D11b),
    so a leader can fix a week from before a team move. The week's first and last
    days are both tried: someone who joined on Thursday or left on Tuesday was on the
    team that week."""
    for day in (week.start, week.end):
        target = build_membership_context(session, membership, as_of=day)
        access = can_track(actor_memberships, target, action, actor_person_id=actor_person_id)
        if access is not None:
            return access
    return None


def _week_lock(
    access: TrackAccess | None, membership: Membership, week: Week, today: date
) -> LockReason | None:
    """Why the actor can't enter numbers for this week, or None if they can."""
    if access is None:
        return "no_permission"
    if week.start > latest_allowed_week_start(today):
        return "not_started"
    if not _covers(membership, week):
        return "outside_membership"
    if access == "self" and today > own_edit_deadline(week):
        return "closed"
    return None


def _week_open(access: TrackAccess, membership: Membership, week: Week, today: date) -> bool:
    """The date rules on a week, apart from permission."""
    return _week_lock(access, membership, week, today) is None


# --- Reading -----------------------------------------------------------------


def _rows(session: Session, membership_id: int, weeks: Sequence[Week]) -> Sequence[KpiRecord]:
    """The membership's weekly rows (Monday to Sunday) for these weeks, any source."""
    return (
        session.execute(
            select(KpiRecord).where(
                KpiRecord.membership_id == membership_id,
                KpiRecord.period_start.in_([w.start for w in weeks]),
            )
        )
        .scalars()
        .all()
    )


def _is_week_row(row: KpiRecord) -> bool:
    return row.period_start.weekday() == 0 and row.period_end == row.period_start + timedelta(
        days=6
    )


def read_grid(
    session: Session,
    *,
    actor_memberships: Sequence[MembershipContext],
    actor_person_id: int,
    membership: Membership,
    weeks: list[Week],
    today: date,
) -> TrackingGrid:
    """The scorecard grid for `membership` over `weeks`.

    Raises `TrackingNotVisible` unless the actor may view at least one of the weeks.
    Metrics are the active ones the membership's function uses; inactive metrics
    (EXPA, SONA) are never entered in Tracking.
    """
    access: TrackAccess | None = None
    editable: dict[date, bool] = {}
    lock_reasons: dict[date, LockReason | None] = {}
    for week in weeks:
        week_access = _access(session, actor_memberships, actor_person_id, membership, week, "view")
        access = access or week_access
        can_create = _access(
            session, actor_memberships, actor_person_id, membership, week, "create"
        )
        lock_reasons[week.start] = _week_lock(can_create, membership, week, today)
        editable[week.start] = lock_reasons[week.start] is None
    if access is None:
        raise TrackingNotVisible()

    metrics = metrics_for_function(session, membership.function_id)
    keys_by_id = {m.id: m.key for m in metrics}

    cells: dict[tuple[str, date], Cell] = {}
    locked: set[tuple[str, date]] = set()
    for row in _rows(session, membership.id, weeks):
        key = keys_by_id.get(row.attribute_id)
        if key is None or not _is_week_row(row):
            continue
        cell_key = (key, row.period_start)
        if row.source not in TRACKED_SOURCES:
            locked.add(cell_key)
            cells[cell_key] = Cell(row.value_number, row.source)
        elif cell_key not in locked:
            cells[cell_key] = Cell(row.value_number, row.source)

    return TrackingGrid(
        membership_id=membership.id,
        access=access,
        metrics=metrics,
        weeks=weeks,
        cells=cells,
        editable=editable,
        lock_reasons=lock_reasons,
        locked_cells=locked,
        weekly_goals=_weekly_goals(session, membership, metrics, weeks),
    )


def _weekly_goals(
    session: Session,
    membership: Membership,
    metrics: Sequence[Attribute],
    weeks: Sequence[Week],
) -> dict[tuple[str, date], float]:
    """The member's own goals (member level only, section 11), per week: the week's own
    goal where one is set, otherwise the month's goal spread over the month."""
    if not metrics or not weeks:
        return {}
    by_id = {m.id: m for m in metrics}
    months = {w.start.replace(day=1) for w in weeks}
    goals = session.execute(
        select(KpiGoal).where(
            KpiGoal.membership_id == membership.id,
            KpiGoal.attribute_id.in_(by_id),
            KpiGoal.month.in_(months),
        )
    ).scalars()
    monthly = {(g.attribute_id, g.month): g.value for g in goals}
    # A goal set for one specific week replaces the month's spread-out figure for that
    # week (Tech Lead, 2026-12-29). 0 there means "no goal this week".
    own_weeks = {
        (g.attribute_id, g.week_start): g.value
        for g in session.execute(
            select(KpiWeekGoal).where(
                KpiWeekGoal.membership_id == membership.id,
                KpiWeekGoal.attribute_id.in_(by_id),
                KpiWeekGoal.week_start.in_([w.start for w in weeks]),
            )
        ).scalars()
    }

    result: dict[tuple[str, date], float] = {}
    for week in weeks:
        for metric in metrics:
            if (metric.id, week.start) in own_weeks:
                result[(metric.key, week.start)] = own_weeks[(metric.id, week.start)]
                continue
            value = monthly.get((metric.id, week.start.replace(day=1)))
            if value is not None:
                result[(metric.key, week.start)] = weekly_goal(value, metric.aggregation, week)
    return result


# --- Saving ------------------------------------------------------------------


def lock_memberships(session: Session, membership_ids: Collection[int]) -> None:
    """Lock these membership rows until the transaction ends, so two saves for the
    same person run one after the other (the second then finds the first's row
    instead of failing on the unique index). Ascending id order, so two team saves
    that share people can't deadlock."""
    if not membership_ids:
        return
    session.execute(
        select(Membership.id)
        .where(Membership.id.in_(membership_ids))
        .order_by(Membership.id)
        .with_for_update()
    ).all()


def check_metric_value(metric: Attribute, value: float) -> str | None:
    """Why `value` can't be stored for `metric`, or None if it can: the metric's own
    limits, whole numbers only, and what `Numeric(12, 2)` can hold. Friendlier than
    the generic attribute errors, because these messages are shown in the grid."""
    low, high = metric_bounds(metric)
    if (low is not None and value < low) or (high is not None and value > high):
        if low is not None and high is not None:
            return f"{metric.label}: enter a number from {low:g} to {high:g}."
        if low is not None:
            return f"{metric.label}: enter a number of {low:g} or more."
        return f"{metric.label}: enter a number of {high:g} or less."
    if abs(value) > KPI_VALUE_MAX:
        return f"{metric.label}: that number is too large."
    if not float(value).is_integer():
        # Whole numbers only (Tech Lead, 2026-12-29): every tracked number is a count
        # or a whole NPS score.
        return f"{metric.label}: enter a whole number."
    return None


def _metric(session: Session, key: str, membership: Membership) -> Attribute:
    metric = session.execute(
        select(Attribute).where(
            Attribute.key == key, Attribute.applies_to == AttributeAppliesTo.KPI
        )
    ).scalar_one_or_none()
    if metric is None:
        raise TrackingRefused(f"Unknown metric: {key}.")
    if not metric.active:
        raise TrackingRefused(f"{metric.label} isn't entered in Tracking.")
    if not is_metric_available(session, metric, membership.function_id):
        raise TrackingRefused(f"{metric.label} isn't tracked for this function.")
    return metric


@dataclass
class _Planned:
    """One validated change, ready to write."""

    metric: Attribute
    week: Week
    value: float | None
    existing: KpiRecord | None


def save_cells(
    session: Session,
    *,
    actor_memberships: Sequence[MembershipContext],
    actor_person_id: int,
    actor_membership_id: int,
    membership: Membership,
    changes: Sequence[CellChange],
    today: date,
) -> None:
    """Save the changed cells of one membership's grid, all or nothing.

    Every change is checked before anything is written: a valid Monday, a week that
    has started (give or take a day) and that the membership covers, permission for
    that week (`create`, plus `edit` to change or clear an existing value), the own
    edit window, an active metric the function uses, and the value's limits. The first
    problem raises `TrackingRefused` and nothing is written.

    Writes one `kpi_record.save` audit entry with metric keys and weeks only (never
    values or names). Doesn't commit and doesn't lock: call `lock_memberships` first.
    """
    planned: list[_Planned] = []
    access_for_save: TrackAccess | None = None
    for change in changes:
        try:
            week = Week(change.week_start)
        except ValueError as exc:
            raise TrackingRefused("Pick a week that starts on a Monday.") from exc

        access = _access(session, actor_memberships, actor_person_id, membership, week, "create")
        if access is None:
            raise TrackingRefused("You can't record numbers for this person.")
        access_for_save = access
        if week.start > latest_allowed_week_start(today):
            raise TrackingRefused(f"The week of {week.label} hasn't started yet.")
        if not _covers(membership, week):
            raise TrackingRefused(f"This membership doesn't cover the week of {week.label}.")
        if access == "self" and today > own_edit_deadline(week):
            deadline = own_edit_deadline(week)
            raise TrackingRefused(
                f"The week of {week.label} closed for changes on "
                f"{deadline.day} {deadline:%b %Y}. Ask your team leader or VP to change it."
            )

        metric = _metric(session, change.metric_key, membership)
        problem = None if change.value is None else check_metric_value(metric, change.value)
        if problem is not None:
            raise TrackingRefused(problem)

        rows = [
            r
            for r in session.execute(
                select(KpiRecord).where(
                    KpiRecord.membership_id == membership.id,
                    KpiRecord.attribute_id == metric.id,
                    KpiRecord.period_start == week.start,
                    KpiRecord.period_end == week.end,
                )
            ).scalars()
        ]
        other = next((r for r in rows if r.source not in TRACKED_SOURCES), None)
        if other is not None:
            source = SOURCE_LABELS.get(other.source, other.source.value)
            raise TrackingRefused(
                f"{metric.label} for the week of {week.label} came from {source}; "
                "it can't be changed here."
            )
        existing = next(iter(rows), None)
        if existing is not None:
            may_edit = _access(
                session, actor_memberships, actor_person_id, membership, week, "edit"
            )
            if may_edit is None:
                raise TrackingRefused("You can't change numbers already entered.")
        planned.append(_Planned(metric, week, change.value, existing))

    if access_for_save is None:
        return
    source = KpiSource.SELF if access_for_save == "self" else KpiSource.LEADER
    _write(session, planned, membership, source, actor_membership_id)


def _write(
    session: Session,
    planned: Sequence[_Planned],
    membership: Membership,
    source: KpiSource,
    actor_membership_id: int,
) -> None:
    """Apply validated changes and record one audit entry."""
    diff: dict[str, list[str]] = {"created": [], "updated": [], "cleared": []}
    for item in planned:
        label = f"{item.metric.key}@{item.week.start.isoformat()}"
        if item.value is None:
            if item.existing is not None:
                session.delete(item.existing)
                diff["cleared"].append(label)
            continue
        if item.existing is None:
            record_kpi(
                session,
                attribute=item.metric,
                membership_id=membership.id,
                value_number=item.value,
                period_start=item.week.start,
                period_end=item.week.end,
                source=source,
                recorded_by_membership_id=actor_membership_id,
            )
            diff["created"].append(label)
        else:
            item.existing.value_number = item.value
            item.existing.source = source
            item.existing.recorded_by = actor_membership_id
            item.existing.recorded_at = datetime.now(UTC)
            diff["updated"].append(label)
    session.flush()

    if any(diff.values()):
        record_audit(
            session,
            action="kpi_record.save",
            resource_type="membership",
            resource_id=membership.id,
            summary=f"Saved tracking numbers for membership {membership.id}",
            actor_membership_id=actor_membership_id,
            diff=diff,
        )


# --- Teams -------------------------------------------------------------------


def team_rows(session: Session, team: Team, week: Week) -> Sequence[Membership]:
    """The memberships on `team` at any point of `week` (someone who joined on
    Thursday is in that week's table), in a stable order."""
    return (
        session.execute(
            select(Membership)
            .join(TeamMember, TeamMember.membership_id == Membership.id)
            .where(
                TeamMember.team_id == team.id,
                TeamMember.start_date <= week.end,
                or_(TeamMember.end_date.is_(None), TeamMember.end_date >= week.start),
            )
            .order_by(Membership.id)
            .distinct()
        )
        .scalars()
        .all()
    )


def can_track_team(actor_memberships: Sequence[MembershipContext], team: Team) -> bool:
    """May the actor enter numbers for this team's members: a `kpi_record:create`
    grant that reaches the team. Each grant is checked against the membership that
    holds it, so a TL of one team who is a plain Member of another can't open the
    second team (the Member grant is only `own`, which never reaches a team)."""
    holder = grant_covers(
        actor_memberships,
        "kpi_record",
        target_person_id=NO_PERSON,
        target_lc_id=team.lc_id,
        target_function_id=team.function_id,
        target_team_id=team.id,
    )
    return holder is not None


def trackable_teams(
    session: Session,
    actor_memberships: Sequence[MembershipContext],
    *,
    lc_id: int | None,
    today: date,
) -> Sequence[Team]:
    """Teams whose term covers `today` that the actor may enter numbers for, ordered
    by function and name. `lc_id` narrows to one LC (MC users must pick one)."""
    stmt = (
        select(Team)
        .join(Term, Term.id == Team.term_id)
        .join(Function, Function.id == Team.function_id)
        .where(Term.start_date <= today, Term.end_date >= today)
        .order_by(Function.label, Team.name)
    )
    if lc_id is not None:
        stmt = stmt.where(Team.lc_id == lc_id)
    teams = session.execute(stmt).scalars().all()
    return [t for t in teams if can_track_team(actor_memberships, t)]


def own_trackable_memberships(session: Session, person_id: int, today: date) -> list[Membership]:
    """The person's own memberships that My tracking offers: those active today, and
    those that ended recently enough that their last week is still open to them (D3).

    A renewal (oGV Jun–Nov, then oGV Dec–May) is two memberships. Without this, the
    old one's last weeks, still open until the end of the following month, couldn't
    be reached from My tracking (Tech Lead, 2026-12-29: list it as its own entry).
    Newest first.
    """
    memberships = (
        session.execute(
            select(Membership)
            .where(Membership.person_id == person_id, Membership.start_date <= today)
            .order_by(Membership.start_date.desc(), Membership.id)
        )
        .scalars()
        .all()
    )
    offered = []
    for m in memberships:
        if m.end_date is None or m.end_date >= today:
            offered.append(m)
        elif today <= own_edit_deadline(week_of(m.end_date)):
            offered.append(m)
    return offered

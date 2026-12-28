"""Goal setting endpoints (MVP task 3.4, section 11). Decisions:
docs/design/tracking-and-goals.md.

- `GET /goals/targets`: the functions and teams the signed-in person may set goals for.
- `GET /goals`: one target's goals (metrics × months) at exactly its level.
- `PUT /goals`: save changed goal cells, all or nothing.

Who may set or read what is decided in `app/repositories/reporting.py`
(`save_goals`, `goal_sheet`). `/targets` is declared before any route with a
parameter, so it is never read as one.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db, get_today
from app.core.permissions import MembershipContext, can_set_goal, resolve_widest_scope
from app.models.membership import Team
from app.models.org import LC, Function, LCType, Term
from app.repositories import reporting as repo
from app.repositories.kpi import metric_bounds
from app.repositories.membership import build_membership_context
from app.schemas.goals import (
    GoalCellOut,
    GoalFunctionTarget,
    GoalMetricOut,
    GoalSheetOut,
    GoalTargetIn,
    GoalTargetsOut,
    GoalTeamTarget,
    GoalWeekCellOut,
    Level,
    SaveGoalsIn,
)
from app.schemas.membership import ActionResult

router = APIRouter(prefix="/goals", tags=["goals"])

# The President function is a lookup row nobody holds (see `function_for_position`),
# so it never takes a function goal.
PRESIDENT_FUNCTION_KEY = "president"


def _contexts(db: Session, actor: CurrentActor, today: date) -> list[MembershipContext]:
    return [build_membership_context(db, m, as_of=today) for m in actor.active_memberships]


def _target(payload: GoalTargetIn) -> repo.GoalTarget:
    return repo.GoalTarget(
        level=payload.level,
        lc_id=payload.lcId,
        function_id=payload.functionId,
        team_id=payload.teamId,
        membership_id=payload.membershipId,
    )


def _current_term_range(db: Session, lc_id: int, today: date) -> tuple[date, date]:
    """The current term of the target LC's level (MC terms run Aug–Jul, LC terms
    Dec–May and Jun–Nov). With no such term, the next six months."""
    lc = db.get(LC, lc_id)
    level = "mc" if lc is not None and lc.type == LCType.MC else "lc"
    term = (
        db.execute(
            select(Term)
            .where(
                Term.start_date <= today,
                Term.end_date >= today,
                or_(Term.level == level, Term.level.is_(None)),
            )
            .order_by(Term.level.is_(None), Term.start_date.desc())
        )
        .scalars()
        .first()
    )
    if term is not None:
        return term.start_date, term.end_date
    return today.replace(day=1), today + timedelta(days=183)


@router.get("/targets", response_model=GoalTargetsOut)
def list_goal_targets(
    lcId: int | None = Query(default=None, description="Required for MC users"),  # noqa: N803
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> GoalTargetsOut:
    """The functions and teams the signed-in person may set goals for
    (getGoalTargets). MC users choose an LC first: without `lcId` they get the LC of
    their own membership, which has no functions or teams."""
    contexts = _contexts(db, actor, today)
    if lcId is not None:
        lc_ids = [lcId]
    else:
        lc_ids = sorted({c.lc_id for c in contexts})
    if lcId is None and resolve_widest_scope(contexts, "kpi_goal", "create") == "all":
        lc_ids = []

    functions = (
        db.execute(
            select(Function)
            .where(Function.active.is_(True), Function.key != PRESIDENT_FUNCTION_KEY)
            .order_by(Function.label)
        )
        .scalars()
        .all()
    )
    function_targets = [
        GoalFunctionTarget(lcId=lc_id, functionId=f.id, label=f.label)
        for lc_id in lc_ids
        for f in functions
        if can_set_goal(contexts, level="function", lc_id=lc_id, function_id=f.id)
    ]

    teams = (
        db.execute(
            select(Team)
            .join(Term, Term.id == Team.term_id)
            .where(Team.lc_id.in_(lc_ids), Term.start_date <= today, Term.end_date >= today)
            .order_by(Team.name)
        )
        .scalars()
        .all()
    )
    team_targets = [
        GoalTeamTarget(teamId=t.id, lcId=t.lc_id, label=t.name)
        for t in teams
        if can_set_goal(
            contexts, level="team", lc_id=t.lc_id, function_id=t.function_id, team_id=t.id
        )
    ]
    return GoalTargetsOut(functions=function_targets, teams=team_targets)


@router.get("", response_model=GoalSheetOut)
def get_goals(
    level: Level,
    lcId: int,  # noqa: N803
    functionId: int | None = None,  # noqa: N803
    teamId: int | None = None,  # noqa: N803
    membershipId: int | None = None,  # noqa: N803
    start: date | None = None,
    end: date | None = None,
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> GoalSheetOut:
    """One target's goals by month (getGoals). Default range: the current term."""
    target = _target(
        GoalTargetIn(
            level=level, lcId=lcId, functionId=functionId, teamId=teamId, membershipId=membershipId
        )
    )
    default_start, default_end = _current_term_range(db, lcId, today)
    try:
        sheet = repo.goal_sheet(
            db,
            actor_memberships=_contexts(db, actor, today),
            actor_person_id=actor.person.id,
            target=target,
            start=start or default_start,
            end=end or default_end,
            today=today,
        )
    except repo.GoalsNotVisible as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.") from exc

    metrics = []
    for metric in sheet.metrics:
        low, high = metric_bounds(metric)
        metrics.append(
            GoalMetricOut(
                key=metric.key,
                label=metric.label,
                unit=metric.unit,
                aggregation=metric.aggregation.value,
                category=metric.category,
                min=low,
                max=high,
                owned=sheet.owned[metric.key],
                ownerLabel=sheet.owner_labels.get(metric.key),
            )
        )
    return GoalSheetOut(
        level=level,
        metrics=metrics,
        months=sheet.months,
        goals=[
            GoalCellOut(metric=key, month=month, value=value)
            for (key, month), value in sorted(sheet.goals.items())
        ],
        weekGoals=[
            GoalWeekCellOut(metric=key, week=week, value=value)
            for (key, week), value in sorted(sheet.week_goals.items())
        ],
        canEdit=sheet.can_edit,
    )


@router.put("", response_model=ActionResult)
def save_goals(
    payload: SaveGoalsIn,
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> ActionResult:
    """Save changed goal cells for one target, all or nothing (saveGoals)."""
    if actor.acting_membership is None:
        return ActionResult(status="rejected", message="You have no current membership.")
    try:
        repo.save_goals(
            db,
            actor_memberships=_contexts(db, actor, today),
            target=_target(payload.target),
            changes=[
                *(repo.GoalChange(c.metric, c.month, c.value, per=c.per) for c in payload.changes),
                *(repo.WeekGoalChange(c.metric, c.week, c.value) for c in payload.weekChanges),
            ],
            actor_membership_id=actor.acting_membership.id,
            today=today,
        )
    except repo.GoalsNotVisible:
        return ActionResult(status="rejected", message="You can't set goals for this.")
    except repo.GoalRefused as exc:
        return ActionResult(status="rejected", message=exc.message)
    db.commit()
    return ActionResult(status="ok")

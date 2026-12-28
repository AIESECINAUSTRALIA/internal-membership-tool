"""Tracking endpoints (spec §2A.6, MVP step 3.1). Decisions: docs/design/tracking-and-goals.md.

- `GET/PUT /tracking/{membership_id}`: one person's scorecard grid (weeks × metrics).
- `GET /tracking/teams`, `GET/PUT /tracking/teams/{team_id}`: a team's numbers for
  one week, so a team leader can enter them for everyone at once.
- `GET /tracking/mine`: your own memberships for My tracking, including ones that
  ended recently and can still be fixed.

Who may see and change what is decided in `app/repositories/tracking.py`, for every
week a save touches. These endpoints only translate: refusals come back as
`{status: "rejected", message}` (HTTP 200), as the members endpoints do; an id that
doesn't exist or can't be seen is a 404.

`/mine` and the team routes are declared **first**: `/{membership_id}` takes an int,
so `/teams` would otherwise be read as a membership id and fail with 422.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db, get_today
from app.core.permissions import MembershipContext, resolve_widest_scope
from app.core.weeks import Week, week_of
from app.models.attribute import Attribute
from app.models.membership import Membership, Team
from app.models.org import LC, Function, Position
from app.models.person import Person
from app.repositories import tracking as repo
from app.repositories.kpi import metric_bounds, metrics_for_function
from app.repositories.membership import build_membership_context
from app.schemas.membership import ActionResult
from app.schemas.tracking import (
    CellOut,
    MetricOut,
    MyTrackingMembershipOut,
    SaveTeamWeekIn,
    SaveTrackingIn,
    TeamRowOut,
    TeamSaveResult,
    TeamWeekOut,
    TrackableTeamOut,
    TrackingGridOut,
    WeeklyGoalOut,
    WeekOut,
)

router = APIRouter(prefix="/tracking", tags=["tracking"])

NOT_FOUND = "Not found."


def _contexts(db: Session, actor: CurrentActor, today: date) -> list[MembershipContext]:
    return [build_membership_context(db, m, as_of=today) for m in actor.active_memberships]


def _metric_out(metric: Attribute) -> MetricOut:
    low, high = metric_bounds(metric)
    return MetricOut(
        key=metric.key,
        label=metric.label,
        unit=metric.unit,
        description=metric.description,
        aggregation=metric.aggregation.value,
        category=metric.category,
        min=low,
        max=high,
    )


def _week_out(week: Week, editable: bool, lock_reason: str | None = None) -> WeekOut:
    return WeekOut(
        start=week.start, end=week.end, label=week.label, editable=editable, lockReason=lock_reason
    )


def _team_or_404(db: Session, actor_contexts: list[MembershipContext], team_id: int) -> Team:
    team = db.get(Team, team_id)
    if team is None or not repo.can_track_team(actor_contexts, team):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return team


# --- Teams (declared before /{membership_id}, see the module docstring) ------------


@router.get("/mine", response_model=list[MyTrackingMembershipOut])
def list_my_tracking_memberships(
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> list[MyTrackingMembershipOut]:
    """Your own memberships for My tracking: active ones, plus ones that ended
    recently enough that their last weeks are still yours to change (D3)."""
    result = []
    for m in repo.own_trackable_memberships(db, actor.person.id, today):
        function = db.get(Function, m.function_id) if m.function_id else None
        result.append(
            MyTrackingMembershipOut(
                membershipId=m.id,
                positionLabel=db.get_one(Position, m.position_id).label,
                functionLabel=function.label if function else None,
                lcName=db.get_one(LC, m.lc_id).name,
                startDate=m.start_date,
                endDate=m.end_date,
                isPrimary=bool(m.is_primary),
                ended=m.end_date is not None and m.end_date < today,
            )
        )
    return result


@router.get("/teams", response_model=list[TrackableTeamOut])
def list_trackable_teams(
    lcId: int | None = Query(default=None, description="Required for MC users"),  # noqa: N803
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> list[TrackableTeamOut]:
    """Teams whose numbers the signed-in person may enter (listTrackableTeams)."""
    contexts = _contexts(db, actor, today)
    if lcId is None and resolve_widest_scope(contexts, "kpi_record", "create") == "all":
        # Every team in Australia would be too long a list: MC picks an LC first.
        raise HTTPException(status_code=422, detail="Choose an LC first.")
    teams = repo.trackable_teams(db, contexts, lc_id=lcId, today=today)
    result = []
    for team in teams:
        function = db.get_one(Function, team.function_id)
        lc = db.get_one(LC, team.lc_id)
        result.append(
            TrackableTeamOut(
                teamId=team.id,
                name=team.name,
                functionLabel=function.label,
                lcShortCode=lc.short_code,
            )
        )
    return result


@router.get("/teams/{team_id}", response_model=TeamWeekOut)
def get_team_week(
    team_id: int,
    week: date = Query(description="Any day of the week"),
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> TeamWeekOut:
    """One team's numbers for one week (getTeamWeek). People the actor can't track
    (e.g. a peer team leader) are left out."""
    contexts = _contexts(db, actor, today)
    team = _team_or_404(db, contexts, team_id)
    the_week = week_of(week)

    rows: list[TeamRowOut] = []
    for membership in repo.team_rows(db, team, the_week):
        try:
            grid = repo.read_grid(
                db,
                actor_memberships=contexts,
                actor_person_id=actor.person.id,
                membership=membership,
                weeks=[the_week],
                today=today,
            )
        except repo.TrackingNotVisible:
            continue
        person = db.get_one(Person, membership.person_id)
        position = db.get_one(Position, membership.position_id)
        rows.append(
            TeamRowOut(
                membershipId=membership.id,
                name=person.preferred_name or person.full_name,
                positionLabel=position.label,
                access=grid.access,
                editable=grid.editable[the_week.start],
                cells={key: cell.value for (key, _), cell in grid.cells.items()},
                lockedMetrics=sorted(key for key, _ in grid.locked_cells),
            )
        )

    return TeamWeekOut(
        teamId=team.id,
        teamName=team.name,
        week=_week_out(the_week, any(r.editable for r in rows)),
        metrics=[_metric_out(m) for m in metrics_for_function(db, team.function_id)],
        rows=rows,
    )


@router.put("/teams/{team_id}", response_model=TeamSaveResult)
def save_team_week(
    team_id: int,
    payload: SaveTeamWeekIn,
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> TeamSaveResult:
    """Save a team's changed rows for one week, all or nothing (saveTeamWeek). A
    refusal names the row by membership id, never by the person's name."""
    contexts = _contexts(db, actor, today)
    team = _team_or_404(db, contexts, team_id)
    the_week = week_of(payload.week)
    on_team = {m.id: m for m in repo.team_rows(db, team, the_week)}
    acting_id = actor.acting_membership.id if actor.acting_membership else None
    if acting_id is None:
        return TeamSaveResult(status="rejected", message="You have no current membership.")

    refused: TeamSaveResult | None = None
    try:
        with db.begin_nested():
            repo.lock_memberships(db, [row.membershipId for row in payload.rows])
            for row in payload.rows:
                membership = on_team.get(row.membershipId)
                if membership is None:
                    refused = TeamSaveResult(
                        status="rejected",
                        message="This person isn't on the team that week.",
                        membershipId=row.membershipId,
                    )
                    raise repo.TrackingRefused(refused.message or "")
                try:
                    repo.save_cells(
                        db,
                        actor_memberships=contexts,
                        actor_person_id=actor.person.id,
                        actor_membership_id=acting_id,
                        membership=membership,
                        changes=[
                            repo.CellChange(the_week.start, key, value)
                            for key, value in row.values.items()
                        ],
                        today=today,
                    )
                except repo.TrackingRefused as exc:
                    refused = TeamSaveResult(
                        status="rejected", message=exc.message, membershipId=row.membershipId
                    )
                    raise
    except repo.TrackingRefused:
        # The nested block rolled back every row of this save.
        return refused or TeamSaveResult(status="rejected", message="Nothing was saved.")

    db.commit()
    return TeamSaveResult(status="ok")


# --- One person's grid -------------------------------------------------------------


def _membership_or_404(db: Session, membership_id: int) -> Membership:
    membership = db.get(Membership, membership_id)
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return membership


@router.get("/{membership_id}", response_model=TrackingGridOut)
def get_tracking_grid(
    membership_id: int,
    end: date | None = Query(default=None, description="Any day of the last week shown"),
    weeks: int = Query(default=6, ge=1, le=13),
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> TrackingGridOut:
    """One membership's scorecard grid: `weeks` weeks ending with `end`'s week
    (default: this week) (getTrackingGrid)."""
    membership = _membership_or_404(db, membership_id)
    last = week_of(end or today)
    shown = [Week(last.start - timedelta(weeks=weeks - 1 - i)) for i in range(weeks)]
    try:
        grid = repo.read_grid(
            db,
            actor_memberships=_contexts(db, actor, today),
            actor_person_id=actor.person.id,
            membership=membership,
            weeks=shown,
            today=today,
        )
    except repo.TrackingNotVisible as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND) from exc

    return TrackingGridOut(
        membershipId=membership.id,
        access=grid.access,
        metrics=[_metric_out(m) for m in grid.metrics],
        weeks=[
            _week_out(w, grid.editable[w.start], grid.lock_reasons[w.start]) for w in grid.weeks
        ],
        cells=[
            CellOut(
                metric=key,
                week=week_start,
                value=cell.value,
                source=cell.source.value,
                locked=(key, week_start) in grid.locked_cells,
            )
            for (key, week_start), cell in sorted(grid.cells.items())
        ],
        weeklyGoals=[
            WeeklyGoalOut(metric=key, week=week_start, value=value)
            for (key, week_start), value in sorted(grid.weekly_goals.items())
        ],
    )


@router.put("/{membership_id}", response_model=ActionResult)
def save_tracking(
    membership_id: int,
    payload: SaveTrackingIn,
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    today: date = Depends(get_today),
) -> ActionResult:
    """Save the changed cells of one membership's grid, all or nothing (saveTracking)."""
    membership = _membership_or_404(db, membership_id)
    if actor.acting_membership is None:
        return ActionResult(status="rejected", message="You have no current membership.")
    repo.lock_memberships(db, [membership.id])
    try:
        repo.save_cells(
            db,
            actor_memberships=_contexts(db, actor, today),
            actor_person_id=actor.person.id,
            actor_membership_id=actor.acting_membership.id,
            membership=membership,
            changes=[repo.CellChange(c.week, c.metric, c.value) for c in payload.changes],
            today=today,
        )
    except repo.TrackingRefused as exc:
        return ActionResult(status="rejected", message=exc.message)
    db.commit()
    return ActionResult(status="ok")

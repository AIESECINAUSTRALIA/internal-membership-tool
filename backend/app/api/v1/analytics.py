"""The Data page: goal vs actual for any range and level (MVP step 5, docs/data-page.md).

Three reads, all for one **view** (a level plus its ids) and one date range:
- `GET /api/v1/analytics/gva`: the tables (productivity per function, performance);
- `GET /api/v1/analytics/breakdown?metric=`: one metric, one level down;
- `GET /api/v1/analytics/series?metric=`: one metric week by week, for the chart.

With no `level`, the view is the signed-in person's default (`default_target`). Who may
open which view follows the `analytics_report` grants (`can_view`). A view the person
may not open is a **403 before any 404**, so nobody can tell another LC's ids from
made-up ones.
"""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.api.v1.ranges import check_range
from app.core.gva import for_display
from app.core.permissions import MembershipContext
from app.models.attribute import Attribute, AttributeAppliesTo
from app.repositories import analytics as repo
from app.repositories.membership import build_membership_context
from app.schemas.analytics import (
    BreakdownOut,
    BreakdownRowOut,
    ChartGroupOut,
    ConversionOut,
    GroupOut,
    GvaReportOut,
    LineOut,
    PointOut,
    SeriesOut,
    TargetOut,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])

ViewLevel = Literal["australia", "lc", "function", "team", "member"]
# The level of a view's breakdown rows.
_CHILD_LEVEL: dict[str, Literal["lc", "function", "team", "member", "none"]] = {
    "australia": "lc",
    "lc": "function",
    "function": "team",
    "team": "member",
    "member": "none",
}
NOT_ALLOWED = "You can't view these numbers."


def _contexts(db: Session, actor: CurrentActor, today: date) -> list[MembershipContext]:
    return [build_membership_context(db, m, as_of=today) for m in actor.active_memberships]


def _requested(
    level: ViewLevel | None,
    lc_id: int | None,
    function_id: int | None,
    team_id: int | None,
    membership_id: int | None,
) -> repo.Target | None:
    """The view asked for, or None for "my default". 422 if the level's ids are missing."""
    if level is None:
        return None
    needed = {
        "australia": (),
        "lc": (lc_id,),
        "function": (lc_id, function_id),
        "team": (team_id,),
        "member": (membership_id,),
    }[level]
    if any(value is None for value in needed):
        raise HTTPException(status_code=422, detail=f"A {level} view needs its ids.")
    return repo.Target(
        level,
        lc_id=lc_id if level in ("lc", "function") else None,
        function_id=function_id if level == "function" else None,
        team_id=team_id if level == "team" else None,
        membership_id=membership_id if level == "member" else None,
    )


class _View:
    """The checked view for one request: who is asking, and what they may see."""

    def __init__(
        self,
        start: date = Query(description="First day, YYYY-MM-DD"),
        end: date = Query(description="Last day (inclusive), YYYY-MM-DD"),
        level: ViewLevel | None = Query(None, description="Leave out for your default view"),
        lcId: int | None = Query(None),  # noqa: N803 (camelCase like the JSON)
        functionId: int | None = Query(None),  # noqa: N803
        teamId: int | None = Query(None),  # noqa: N803
        membershipId: int | None = Query(None),  # noqa: N803
        actor: CurrentActor = Depends(get_current_actor),
        db: Session = Depends(get_db),
    ) -> None:
        check_range(start, end)
        requested = _requested(level, lcId, functionId, teamId, membershipId)
        contexts = _contexts(db, actor, date.today())
        target = requested or repo.default_target(db, contexts)
        if target is None or not repo.can_view(db, contexts, target):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NOT_ALLOWED)
        if not repo.exists(db, target):
            raise HTTPException(status_code=404, detail="There is nothing to show here.")
        self.db, self.contexts, self.target = db, contexts, target
        self.start, self.end = start, end


def _target_out(db: Session, target: repo.Target) -> TargetOut:
    return TargetOut(
        level=target.level,
        lcId=target.lc_id,
        functionId=target.function_id,
        teamId=target.team_id,
        membershipId=target.membership_id,
        label=repo.label(db, target),
    )


def _line_out(line: repo.GvaLine, function_keys: list[str] | None = None) -> LineOut:
    return LineOut(
        metricKey=line.metric.key,
        label=line.metric.label,
        unit=line.metric.unit,
        aggregation=line.metric.aggregation.value,
        lowerIsBetter=line.metric.lower_is_better,
        goal=for_display(line.goal),
        actual=for_display(line.actual),
        gva=line.gva,
        gap=line.gap,
        category=line.metric.category,
        functionKeys=function_keys or [],
    )


def _metric_or_404(db: Session, key: str) -> Attribute:
    metric = db.execute(
        select(Attribute).where(
            Attribute.key == key, Attribute.applies_to == AttributeAppliesTo.KPI
        )
    ).scalar_one_or_none()
    if metric is None:
        raise HTTPException(status_code=404, detail="There is no such metric.")
    return metric


def _metric_for_view(view: "_View", key: str) -> Attribute:
    """The metric asked for, if this view has it: 404 otherwise.

    EXPA and SONA numbers belong to the LC (docs/data-page.md), so a team or member view
    has none: the report already leaves them out. The breakdown and the chart must too.
    Otherwise they would read the LC's numbers (`_value_target`), and a member opening
    their own view (step 7) could see their whole LC's exchange results.
    """
    metric = _metric_or_404(view.db, key)
    if view.target.level in ("team", "member") and repo.is_performance(metric):
        raise HTTPException(status_code=404, detail="There is no such metric for this view.")
    return metric


@router.get("/gva", response_model=GvaReportOut)
def get_gva(view: _View = Depends()) -> GvaReportOut:
    """Goal vs actual tables for one view and range."""
    db = view.db
    report = repo.report(db, view.target, view.start, view.end)
    return GvaReportOut(
        start=view.start,
        end=view.end,
        target=_target_out(db, view.target),
        path=[_target_out(db, t) for t in repo.path(db, view.contexts, view.target)],
        productivity=[
            GroupOut(
                functionId=group.function.id,
                functionKey=group.function.key,
                label=group.function.label,
                score=group.score,
                lines=[_line_out(line) for line in group.lines],
                homeMetricKey=group.home_metric_key,
                chartGroup=(
                    ChartGroupOut(key=group.chart_group.key, joinsAny=group.chart_group.joins_any)
                    if group.chart_group is not None
                    else None
                ),
            )
            for group in report.productivity
        ],
        performance=[
            _line_out(line, report.performance_functions.get(line.metric.id))
            for line in report.performance
        ],
        conversions=[
            ConversionOut(
                product=c.product, fromStage=c.from_stage, toStage=c.to_stage, rate=c.rate
            )
            for c in report.conversions
        ],
        lastSyncedAt=report.last_synced_at,
        homeMetricKey=repo.home_metric_key(db, view.target),
    )


@router.get("/breakdown", response_model=BreakdownOut)
def get_breakdown(
    metric: str = Query(description="The metric's key"), view: _View = Depends()
) -> BreakdownOut:
    """One metric for the view, and one level down."""
    db = view.db
    attribute = _metric_for_view(view, metric)
    own = repo.breakdown_line(db, view.target, attribute, view.start, view.end)
    rows = repo.breakdown(db, view.target, attribute, view.start, view.end)
    return BreakdownOut(
        level=_CHILD_LEVEL[view.target.level],
        metric=_line_out(own),
        rows=[
            BreakdownRowOut(
                target=_target_out(db, child) if child is not None else None,
                label=row_label,
                headcount=headcount,
                goal=for_display(line.goal),
                actual=for_display(line.actual),
                gva=line.gva,
                gap=line.gap,
            )
            for child, row_label, headcount, line in rows
        ],
    )


@router.get("/series", response_model=SeriesOut)
def get_series(
    metric: str = Query(description="The metric's key"),
    grain: Literal["auto", "month"] = Query(
        "auto", description="`month` for month by month; `auto` is weekly where it can be"
    ),
    view: _View = Depends(),
) -> SeriesOut:
    """One metric week by week (or month by month), actual against goal."""
    attribute = _metric_for_view(view, metric)
    grain_out, points = repo.series(
        view.db, view.target, attribute, view.start, view.end, grain=grain
    )
    return SeriesOut(
        grain=grain_out,
        points=[
            PointOut(start=a, end=b, actual=for_display(actual), goal=for_display(goal))
            for a, b, actual, goal in points
        ],
    )

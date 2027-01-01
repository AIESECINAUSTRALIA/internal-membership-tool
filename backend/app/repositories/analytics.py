"""Goal vs actual for the Data page (MVP step 5, docs/data-page.md).

A **target** is what a view looks at: Australia, one LC, one function in an LC, a team,
the members of a function in no team, or one member. For a target and a date range this
module works out:
- the **goal**, using the level rule (section 11 of docs/mvp-definition.md): a goal set
  at the target's own level wins, otherwise the goals one level down are combined,
  recursively (LC → functions → teams → members);
- the **actual**, from the records that belong to the target.

The formulas themselves (proration by days, GvA, GAP, the score) are in
`app/core/gva.py`, which knows nothing about the database.
"""

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.gva import (
    Conversion,
    Recorded,
    Row,
    combine_actual,
    conversions,
    gap,
    gva,
    productivity_score,
    prorate_goal,
)
from app.core.permissions import MembershipContext, resolve_widest_scope, scope_rank
from app.core.weeks import weeks_between
from app.models.attribute import Attribute, AttributeAppliesTo, MetricAggregation
from app.models.kpi import KpiRecord
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, ChartGroup, Function, LCType, Term
from app.models.person import Person
from app.models.reporting import KpiGoal
from app.repositories import exchange
from app.repositories.kpi import metric_available_to, month_starts, resolve_home_chart_kpi

Level = Literal["australia", "lc", "function", "team", "no_team", "member"]


@dataclass(frozen=True)
class Target:
    """What a Data page view looks at. Which ids are set depends on `level`:

    - `australia`: none (every LC of type LC; the MC's own entity is not included);
    - `lc`: `lc_id`;
    - `function`: `lc_id` and `function_id`;
    - `team`: `team_id`;
    - `no_team`: `lc_id` and `function_id`, the function's members who are in no team
      (only a breakdown row, never a view of its own);
    - `member`: `membership_id`.
    """

    level: Level
    lc_id: int | None = None
    function_id: int | None = None
    team_id: int | None = None
    membership_id: int | None = None


# --- Goals ------------------------------------------------------------------------


def _month_end(month: date) -> date:
    next_month = date(month.year + month.month // 12, month.month % 12 + 1, 1)
    return next_month - timedelta(days=1)


def _overlaps(start: date, end: date | None, month: date) -> bool:
    """Does `[start, end]` (end None = still going) touch `month`'s month?"""
    return start <= _month_end(month) and (end is None or end >= month)


def _days_in(start: date, end: date | None, month: date) -> int:
    """How many days of `month` fall inside `[start, end]` (end None = still going)."""
    first = max(start, month)
    last = _month_end(month) if end is None else min(end, _month_end(month))
    return max((last - first).days + 1, 0)


@dataclass(frozen=True)
class _Span:
    """Something with dates: a membership, a team (its term's dates) or a team place."""

    id: int
    start: date
    end: date | None


class _GoalBook:
    """Every goal, team and membership of the LCs involved, read once, so the levels
    can be worked out in Python for any month without more queries."""

    def __init__(
        self, session: Session, lc_ids: Sequence[int], metrics: Sequence[Attribute],
        months: Sequence[date],
    ) -> None:  # fmt: skip
        self.aggregation = {m.id: m.aggregation for m in metrics}
        self.lc_goals: dict[tuple[int, int, date], float] = {}
        self.function_goals: dict[tuple[int, int, int, date], float] = {}
        self.team_goals: dict[tuple[int, int, date], float] = {}
        self.member_goals: dict[tuple[int, int, date], float] = {}
        goals = session.execute(
            select(KpiGoal).where(
                KpiGoal.lc_id.in_(lc_ids),
                KpiGoal.attribute_id.in_([m.id for m in metrics]),
                KpiGoal.month.in_(months),
            )
        ).scalars()
        for g in goals:
            if g.membership_id is not None:
                self.member_goals[(g.membership_id, g.attribute_id, g.month)] = g.value
            elif g.team_id is not None:
                self.team_goals[(g.team_id, g.attribute_id, g.month)] = g.value
            elif g.function_id is not None:
                self.function_goals[(g.lc_id, g.function_id, g.attribute_id, g.month)] = g.value
            else:
                self.lc_goals[(g.lc_id, g.attribute_id, g.month)] = g.value

        # Memberships per (lc, function); a team's dates are its term's.
        self.memberships: dict[tuple[int, int | None], list[_Span]] = defaultdict(list)
        for m in session.execute(select(Membership).where(Membership.lc_id.in_(lc_ids))).scalars():
            self.memberships[(m.lc_id, m.function_id)].append(_Span(m.id, m.start_date, m.end_date))
        self.teams: dict[tuple[int, int], list[_Span]] = defaultdict(list)
        team_rows = session.execute(
            select(Team.id, Team.lc_id, Team.function_id, Term.start_date, Term.end_date)
            .join(Term, Term.id == Team.term_id)
            .where(Team.lc_id.in_(lc_ids))
        ).all()
        for team_id, lc_id, function_id, start, end in team_rows:
            self.teams[(lc_id, function_id)].append(_Span(team_id, start, end))
        # Team places: team id -> (membership id, from, to).
        self.places: dict[int, list[tuple[int, date, date | None]]] = defaultdict(list)
        team_ids = [team_id for team_id, *_ in team_rows]
        for place in session.execute(
            select(TeamMember).where(TeamMember.team_id.in_(team_ids))
        ).scalars():
            self.places[place.team_id].append(
                (place.membership_id, place.start_date, place.end_date)
            )
        self._team_of_cache: dict[date, dict[int, int]] = {}

    def combine(self, metric_id: int, values: list[float | None]) -> float | None:
        """The children's goals as one: counts add up, averages take the mean. A
        latest-value metric (a size, a balance) doesn't fall through: only a goal set at
        that level means anything."""
        present = [v for v in values if v is not None]
        aggregation = self.aggregation[metric_id]
        if not present or aggregation == MetricAggregation.LATEST:
            return None
        if aggregation == MetricAggregation.AVERAGE:
            return sum(present) / len(present)
        return sum(present)

    def member(self, membership_id: int, metric_id: int, month: date) -> float | None:
        return self.member_goals.get((membership_id, metric_id, month))

    def _team_of(self, month: date) -> dict[int, int]:
        """Each membership's one team for `month`: the team it spent the most days of
        the month in (a tie goes to the team joined later).

        A member who moves team mid-month has one goal for that month, so it must count
        in one team only: otherwise the function above would add it twice.
        """
        if month in self._team_of_cache:
            return self._team_of_cache[month]
        best: dict[int, tuple[int, date, int]] = {}  # membership -> (days, start, team)
        for team_id, places in self.places.items():
            for membership_id, start, end in places:
                days = _days_in(start, end, month)
                if days == 0:
                    continue
                choice = (days, start, team_id)
                if membership_id not in best or choice > best[membership_id]:
                    best[membership_id] = choice
        result = {membership_id: team_id for membership_id, (_, _, team_id) in best.items()}
        self._team_of_cache[month] = result
        return result

    def team(self, team_id: int, metric_id: int, month: date) -> float | None:
        own = self.team_goals.get((team_id, metric_id, month))
        if own is not None:
            return own
        team_of = self._team_of(month)
        return self.combine(
            metric_id,
            [
                self.member(membership_id, metric_id, month)
                for membership_id, home in team_of.items()
                if home == team_id
            ],
        )

    def _teamless(self, lc_id: int, function_id: int, month: date) -> list[int]:
        """Memberships of (lc, function) active in `month` and in none of its teams then."""
        team_of = self._team_of(month)
        function_teams = {team.id for team in self.teams[(lc_id, function_id)]}
        return [
            m.id
            for m in self.memberships[(lc_id, function_id)]
            if _overlaps(m.start, m.end, month) and team_of.get(m.id) not in function_teams
        ]

    def no_team(self, lc_id: int, function_id: int, metric_id: int, month: date) -> float | None:
        return self.combine(
            metric_id,
            [self.member(m, metric_id, month) for m in self._teamless(lc_id, function_id, month)],
        )

    def function(self, lc_id: int, function_id: int, metric_id: int, month: date) -> float | None:
        own = self.function_goals.get((lc_id, function_id, metric_id, month))
        if own is not None:
            return own
        teams = [
            self.team(t.id, metric_id, month)
            for t in self.teams[(lc_id, function_id)]
            if _overlaps(t.start, t.end, month)
        ]
        teamless = [
            self.member(m, metric_id, month) for m in self._teamless(lc_id, function_id, month)
        ]
        return self.combine(metric_id, teams + teamless)

    def lc(self, lc_id: int, metric_id: int, month: date) -> float | None:
        own = self.lc_goals.get((lc_id, metric_id, month))
        if own is not None:
            return own
        # The functions people held in this LC that month. Members with no function
        # (the LCP) have no function level to add up.
        functions = {
            function_id
            for (lc, function_id), spans in self.memberships.items()
            if lc == lc_id
            and function_id is not None
            and any(_overlaps(s.start, s.end, month) for s in spans)
        }
        return self.combine(
            metric_id, [self.function(lc_id, f, metric_id, month) for f in sorted(functions)]
        )


def _lc_ids(session: Session, target: Target) -> list[int]:
    """The LCs whose goals a target can draw on."""
    if target.level == "australia":
        return list(session.execute(select(LC.id).where(LC.type == LCType.LC)).scalars())
    if target.level == "team":
        team = session.get(Team, target.team_id)
        return [team.lc_id] if team else []
    if target.level == "member":
        membership = session.get(Membership, target.membership_id)
        return [membership.lc_id] if membership else []
    return [target.lc_id] if target.lc_id is not None else []


def monthly_goals(
    session: Session, target: Target, metrics: Sequence[Attribute], months: Sequence[date]
) -> dict[int, dict[date, float]]:
    """The goal that applies to `target`, per metric id and month (1st of the month).

    A month with no goal at the target's level or anywhere below it is left out; so is a
    metric with no goal in any month. `app/core/gva.py::prorate_goal` turns these into a
    goal for any date range.
    """
    lc_ids = _lc_ids(session, target)
    if not lc_ids or not metrics or not months:
        return {}
    book = _GoalBook(session, lc_ids, metrics, months)

    def one(metric_id: int, month: date) -> float | None:
        if target.level == "australia":
            return book.combine(metric_id, [book.lc(lc, metric_id, month) for lc in lc_ids])
        if target.level == "lc":
            return book.lc(lc_ids[0], metric_id, month)
        if target.level == "function":
            assert target.function_id is not None
            return book.function(lc_ids[0], target.function_id, metric_id, month)
        if target.level == "no_team":
            assert target.function_id is not None
            return book.no_team(lc_ids[0], target.function_id, metric_id, month)
        if target.level == "team":
            assert target.team_id is not None
            return book.team(target.team_id, metric_id, month)
        assert target.membership_id is not None
        return book.member(target.membership_id, metric_id, month)

    result: dict[int, dict[date, float]] = {}
    for metric in metrics:
        for month in months:
            value = one(metric.id, month)
            if value is not None:
                result.setdefault(metric.id, {})[month] = value
    return result


# --- Actuals ------------------------------------------------------------------------


def records_for(
    session: Session, target: Target, metric_ids: Collection[int], start: date, end: date
) -> dict[int, list[Recorded]]:
    """The stored numbers that belong to `target` and overlap `[start, end]`, per metric id.

    Who counts (docs/data-page.md, P7):
    - Australia: members of every LC of type LC (not the MC's own entity);
    - an LC: its members; a function: its members in that LC;
    - a team: numbers **recorded while in that team** (`kpi_record.team_id`), so a
      member who moved keeps their old numbers with their old team;
    - not in a team: the function's numbers recorded with no team;
    - a member: their own.

    Returned as plain `Recorded` values so a chart can combine them week by week
    without asking the database again (`app/core/gva.py::combine_actual`).
    """
    if not metric_ids:
        return {}
    query = select(KpiRecord).where(
        KpiRecord.attribute_id.in_(metric_ids),
        KpiRecord.period_start <= end,
        KpiRecord.period_end >= start,
    )
    if target.level == "team":
        query = query.where(KpiRecord.team_id == target.team_id)
    elif target.level == "member":
        query = query.where(KpiRecord.membership_id == target.membership_id)
    else:
        query = query.join(Membership, Membership.id == KpiRecord.membership_id)
        if target.level == "australia":
            query = query.join(LC, LC.id == Membership.lc_id).where(LC.type == LCType.LC)
        else:
            query = query.where(Membership.lc_id == target.lc_id)
        if target.level in ("function", "no_team"):
            query = query.where(Membership.function_id == target.function_id)
        if target.level == "no_team":
            query = query.where(KpiRecord.team_id.is_(None))

    result: dict[int, list[Recorded]] = defaultdict(list)
    for row in session.execute(query).scalars():
        result[row.attribute_id].append(
            Recorded(
                value=row.value_number,
                start=row.period_start,
                end=row.period_end,
                recorded_at=row.recorded_at,
                id=row.id,
            )
        )
    return dict(result)


# --- Viewing rules -------------------------------------------------------------------


@dataclass(frozen=True)
class _Facts:
    """Where a target sits: its LC, function and team (None where it has none)."""

    lc_id: int | None
    function_id: int | None
    team_id: int | None


def _facts(session: Session, target: Target) -> _Facts | None:
    """The target's LC, function and team, or None if it doesn't exist."""
    if target.level == "australia":
        return _Facts(None, None, None)
    if target.level == "team":
        team = session.get(Team, target.team_id) if target.team_id else None
        return _Facts(team.lc_id, team.function_id, team.id) if team else None
    if target.level == "member":
        membership = session.get(Membership, target.membership_id) if target.membership_id else None
        if membership is None:
            return None
        return _Facts(membership.lc_id, membership.function_id, None)
    lc = session.get(LC, target.lc_id) if target.lc_id else None
    if lc is None:
        return None
    if target.level in ("function", "no_team"):
        if target.function_id is None or session.get(Function, target.function_id) is None:
            return None
        return _Facts(lc.id, target.function_id, None)
    return _Facts(lc.id, None, None)


def exists(session: Session, target: Target) -> bool:
    return _facts(session, target) is not None


def _in_team(session: Session, membership_id: int, team_id: int) -> bool:
    found = session.execute(
        select(TeamMember.id).where(
            TeamMember.membership_id == membership_id, TeamMember.team_id == team_id
        )
    ).first()
    return found is not None


def _scope(context: MembershipContext) -> str | None:
    """What this one membership may see on the Data page (`analytics_report` / `view`)."""
    return resolve_widest_scope([context], "analytics_report", "view")


def can_view(session: Session, contexts: Sequence[MembershipContext], target: Target) -> bool:
    """May someone with these memberships see `target` on the Data page?

    Checked per membership, with that membership's own grant (the matrix in
    `app/core/permissions.py`):
    - `all` (MC): anything, Australia included;
    - `lc` (LCP): anything in their LC;
    - `function` (LCVP, TL): their function in their LC, its teams and its members;
    - `team`: their team and its members.
    A target that doesn't exist is only "viewable" with `all` scope, so the API can
    answer 404 to MC and 403 to everyone else: nobody can probe ids in other LCs.

    Everyone may also see their **own** member view, whatever their grant. Home shows
    each person their own numbers against their own goals (step 7, `docs/home-page.md`),
    and seeing your own records is already allowed (`kpi_record` / `view` / `own`). An
    ordinary member still has no Data page: `default_target` gives them no view.
    """
    if target.level == "member" and any(
        context.membership_id == target.membership_id for context in contexts
    ):
        return True
    facts = _facts(session, target)
    for context in contexts:
        scope = _scope(context)
        if scope == "all":
            return True
        if facts is None or target.level == "australia":
            continue
        if scope == "lc" and facts.lc_id == context.lc_id:
            return True
        if (
            scope == "function"
            and target.level in ("function", "no_team", "team", "member")
            and facts.lc_id == context.lc_id
            and facts.function_id is not None
            and facts.function_id == context.function_id
        ):
            return True
        if scope == "team" and context.team_id is not None:
            if target.level == "team" and target.team_id == context.team_id:
                return True
            if target.level == "member" and target.membership_id is not None:
                if _in_team(session, target.membership_id, context.team_id):
                    return True
    return False


def default_target(session: Session, contexts: Sequence[MembershipContext]) -> Target | None:
    """The view the Data page opens on: the widest one the person's grants allow.

    MC: Australia. LCP: their LC. LCVP or TL: their function. Team scope: their team.
    None when no membership may use the Data page (an ordinary member).
    """
    best: tuple[int, int, MembershipContext, str] | None = None
    for context in contexts:
        scope = _scope(context)
        if scope is None or scope == "own":
            continue
        rank = (scope_rank(scope), context.position_rank)  # type: ignore[arg-type]
        if best is None or rank > best[:2]:
            best = (*rank, context, scope)
    if best is None:
        return None
    context, scope = best[2], best[3]
    if scope == "all":
        return Target("australia")
    if scope == "lc" or context.function_id is None:
        return Target("lc", lc_id=context.lc_id)
    if scope == "team" and context.team_id is not None:
        return Target("team", team_id=context.team_id)
    return Target("function", lc_id=context.lc_id, function_id=context.function_id)


def label(session: Session, target: Target) -> str:
    """What a view or breakdown row is called on the page."""
    if target.level == "australia":
        return "Australia"
    if target.level == "no_team":
        return "Not in a team"
    if target.level == "team":
        team = session.get(Team, target.team_id)
        return team.name if team else ""
    if target.level == "member":
        membership = session.get(Membership, target.membership_id)
        person = session.get(Person, membership.person_id) if membership else None
        return person.full_name if person else ""
    if target.level == "function":
        function = session.get(Function, target.function_id)
        return function.label if function else ""
    lc = session.get(LC, target.lc_id)
    return lc.name if lc else ""


def _latest_team(session: Session, membership_id: int) -> int | None:
    return (
        session.execute(
            select(TeamMember.team_id)
            .where(TeamMember.membership_id == membership_id)
            .order_by(TeamMember.start_date.desc(), TeamMember.id.desc())
        )
        .scalars()
        .first()
    )


def path(session: Session, contexts: Sequence[MembershipContext], target: Target) -> list[Target]:
    """The breadcrumb: the target's ancestors, outermost first, then the target.

    Levels the viewer may not see are left out, so an LCVP's breadcrumb starts at their
    function. A member's team is the latest one they joined.
    """
    facts = _facts(session, target)
    chain: list[Target] = [Target("australia")]
    if facts is not None and target.level != "australia":
        assert facts.lc_id is not None
        chain.append(Target("lc", lc_id=facts.lc_id))
        if target.level in ("function", "no_team", "team", "member") and facts.function_id:
            chain.append(Target("function", lc_id=facts.lc_id, function_id=facts.function_id))
        team_id = facts.team_id
        if target.level == "member" and target.membership_id is not None:
            team_id = _latest_team(session, target.membership_id)
        if team_id is not None:
            chain.append(Target("team", team_id=team_id))
        if target.level in ("member", "no_team"):
            chain.append(target)
    return [t for t in chain if t == target or can_view(session, contexts, t)]


# --- The report --------------------------------------------------------------------


@dataclass
class GvaLine:
    """One metric's goal, actual, GvA and GAP for a target and range."""

    metric: Attribute
    goal: float | None
    actual: float | None
    gva: float | None
    gap: float | None


@dataclass
class FunctionGroup:
    """A function's productivity table and its Productivity Score."""

    function: Function
    lines: list[GvaLine]
    score: float | None
    # The metric Home's chart opens on when this function is picked (`home_chart_default`).
    home_metric_key: str | None = None
    # Which other functions' metrics may share a chart with this one's (None: only its own).
    chart_group: ChartGroup | None = None


@dataclass
class Report:
    target: Target
    productivity: list[FunctionGroup]
    performance: list[GvaLine]
    conversions: list[Conversion]
    last_synced_at: datetime | None
    # Performance metric id -> keys of the view's functions that use it (catalog links),
    # so Home's metric picker can file each EXPA or SONA number under its functions.
    performance_functions: dict[int, list[str]] = field(default_factory=dict)


def _line(metric: Attribute, goal: float | None, actual: float | None) -> GvaLine:
    return GvaLine(metric, goal, actual, gva(goal, actual), gap(goal, actual))


def is_performance(metric: Attribute) -> bool:
    """EXPA numbers and numbers nobody types in (SONA) are performance (lag) measures;
    everything active that isn't from EXPA is a tracked productivity measure (S3)."""
    return metric.key in exchange.EXPA_METRIC_SOURCES or not metric.active


def _overlapping(start_col, end_col, start: date, end: date):  # type: ignore[no-untyped-def]
    """SQL: a row's `[start_col, end_col]` (end may be NULL = still going) touches the range."""
    return and_(start_col <= end, or_(end_col.is_(None), end_col >= start))


def _lc_ids_of(session: Session, target: Target) -> list[int]:
    if target.level == "australia":
        return list(session.execute(select(LC.id).where(LC.type == LCType.LC)).scalars())
    facts = _facts(session, target)
    return [facts.lc_id] if facts and facts.lc_id is not None else []


def _functions_present(
    session: Session, lc_ids: Sequence[int], start: date, end: date
) -> list[Function]:
    """The functions people held in these LCs at some point in the range, by label."""
    if not lc_ids:
        return []
    return list(
        session.execute(
            select(Function)
            .where(
                Function.id.in_(
                    select(Membership.function_id).where(
                        Membership.lc_id.in_(lc_ids),
                        _overlapping(Membership.start_date, Membership.end_date, start, end),
                    )
                )
            )
            .order_by(Function.label)
        ).scalars()
    )


def _kpis(session: Session, *conditions) -> list[Attribute]:  # type: ignore[no-untyped-def]
    return list(
        session.execute(
            select(Attribute).where(Attribute.applies_to == AttributeAppliesTo.KPI, *conditions)
        ).scalars()
    )


def _productivity_metrics(session: Session, function_id: int) -> list[Attribute]:
    metrics = [m for m in _kpis(session, metric_available_to(function_id)) if not is_performance(m)]
    return sorted(metrics, key=lambda m: ((m.category or "").lower(), m.label.lower()))


def _performance_metrics(session: Session, function_ids: Sequence[int]) -> list[Attribute]:
    if not function_ids:
        return []
    available = or_(*(metric_available_to(f) for f in function_ids))
    metrics = [m for m in _kpis(session, available) if is_performance(m)]
    return sorted(metrics, key=lambda m: m.id)  # the catalog's own (funnel) order


def _lines(
    session: Session, target: Target, metrics: Sequence[Attribute], start: date, end: date
) -> dict[int, GvaLine]:
    """Goal and actual from goals and records (not EXPA), per metric id."""
    if not metrics:
        return {}
    goals = monthly_goals(session, target, metrics, month_starts(start, end))
    records = records_for(session, target, [m.id for m in metrics], start, end)
    return {
        m.id: _line(
            m,
            prorate_goal(goals.get(m.id, {}), m.aggregation, start, end),
            combine_actual(records.get(m.id, []), m.aggregation, start, end),
        )
        for m in metrics
    }


def _value_target(session: Session, target: Target) -> Target:
    """Where performance numbers come from: EXPA and SONA numbers belong to the LC (P8)."""
    if target.level == "australia":
        return target
    facts = _facts(session, target)
    return Target("lc", lc_id=facts.lc_id if facts else None)


def _expa_values(
    session: Session, target: Target, start: date, end: date
) -> dict[str, float | None]:
    """EXPA numbers of an LC target, or Australia's (the MC office's row)."""
    if target.level == "australia":
        lc = (
            session.execute(
                select(LC)
                .where(LC.type == LCType.MC, LC.expa_office_id.is_not(None))
                .order_by(LC.id)
            )
            .scalars()
            .first()
        )
    else:
        lc = session.get(LC, target.lc_id) if target.lc_id else None
    if lc is None:
        return {}
    return exchange.metric_values(exchange.summary(session, [lc], start, end)[0])


def _performance_lines(
    session: Session, target: Target, metrics: Sequence[Attribute], start: date, end: date
) -> dict[int, GvaLine]:
    """Performance lines for an LC (or Australia) target: EXPA actuals from the sync,
    SONA actuals from records, and goals from the level rule."""
    lines = _lines(session, target, metrics, start, end)
    expa = [m for m in metrics if m.key in exchange.EXPA_METRIC_SOURCES]
    if expa:
        values = _expa_values(session, target, start, end)
        for m in expa:
            lines[m.id] = _line(m, lines[m.id].goal, values.get(m.key))
    return lines


def _group_functions(session: Session, target: Target, start: date, end: date) -> list[Function]:
    if target.level in ("australia", "lc"):
        return _functions_present(session, _lc_ids_of(session, target), start, end)
    facts = _facts(session, target)
    if facts is None or facts.function_id is None:
        return []
    function = session.get(Function, facts.function_id)
    return [function] if function else []


def report(session: Session, target: Target, start: date, end: date) -> Report:
    """Everything the Data page's tables show for one view.

    - **Productivity:** one table per function (the LC's or Australia's functions, or
      the view's own). In an LC or Australia view every row is the LC's (or country's)
      number against its goal, so a metric two functions use shows the same numbers in
      both tables (S5). Each table gets a Productivity Score.
    - **Performance** (Australia, LC and function views): EXPA and SONA numbers, which
      belong to the LC (P8), with conversion rates down the exchange funnel.
    """
    functions = _group_functions(session, target, start, end)
    per_function = {f.id: _productivity_metrics(session, f.id) for f in functions}
    unique = {m.id: m for metrics in per_function.values() for m in metrics}
    lines = _lines(session, target, list(unique.values()), start, end)
    groups = []
    for function in functions:
        group_lines = [lines[m.id] for m in per_function[function.id]]
        rows = [
            Row(line.metric.key, line.goal, line.actual, line.metric.lower_is_better)
            for line in group_lines
        ]
        default = resolve_home_chart_kpi(session, function_id=function.id, kpi_key=None)
        chart_group = (
            session.get(ChartGroup, function.chart_group_id) if function.chart_group_id else None
        )
        groups.append(
            FunctionGroup(
                function,
                group_lines,
                productivity_score(rows),
                home_metric_key=default.key if default is not None else None,
                chart_group=chart_group,
            )
        )

    performance: list[GvaLine] = []
    performance_functions: dict[int, list[str]] = {}
    if target.level in ("australia", "lc", "function"):
        metrics = _performance_metrics(session, [f.id for f in functions])
        by_id = _performance_lines(session, _value_target(session, target), metrics, start, end)
        performance = [by_id[m.id] for m in metrics]
        # One small query per function: an LC has at most ~17, and only Home reads this.
        for function in functions:
            for metric in _performance_metrics(session, [function.id]):
                performance_functions.setdefault(metric.id, []).append(function.key)

    return Report(
        target=target,
        productivity=groups,
        performance=performance,
        conversions=conversions({line.metric.key: line.actual for line in performance}),
        last_synced_at=exchange.last_synced_at(session),
        performance_functions=performance_functions,
    )


# --- The breakdown -----------------------------------------------------------------

# (child target, or None for a row you can't open; its label; headcount; its numbers)
BreakdownRow = tuple[Target | None, str, int, GvaLine]


def _headcount(session: Session, *conditions) -> int:  # type: ignore[no-untyped-def]
    return len(set(session.execute(select(Membership.id).where(*conditions)).scalars()))


def _team_places(session: Session, team_ids: Sequence[int], start: date, end: date) -> set[int]:
    """Memberships with a place in any of these teams at some point in the range."""
    if not team_ids:
        return set()
    return set(
        session.execute(
            select(TeamMember.membership_id).where(
                TeamMember.team_id.in_(team_ids),
                _overlapping(TeamMember.start_date, TeamMember.end_date, start, end),
            )
        ).scalars()
    )


def _children(
    session: Session, target: Target, start: date, end: date
) -> list[tuple[Target | None, Target, str, int]]:
    """(drill target or None, the target whose numbers it shows, label, headcount)."""
    active = _overlapping(Membership.start_date, Membership.end_date, start, end)
    if target.level == "australia":
        lcs = session.execute(
            select(LC).where(LC.type == LCType.LC, LC.active.is_(True)).order_by(LC.name)
        ).scalars()
        return [
            (t := Target("lc", lc_id=lc.id), t, lc.name,
             _headcount(session, Membership.lc_id == lc.id, active))
            for lc in lcs
        ]  # fmt: skip
    if target.level == "lc":
        assert target.lc_id is not None
        return [
            (t := Target("function", lc_id=target.lc_id, function_id=f.id), t, f.label,
             _headcount(session, Membership.lc_id == target.lc_id,
                        Membership.function_id == f.id, active))
            for f in _functions_present(session, [target.lc_id], start, end)
        ]  # fmt: skip
    if target.level == "function":
        assert target.lc_id is not None and target.function_id is not None
        teams = list(
            session.execute(
                select(Team)
                .join(Term, Term.id == Team.term_id)
                .where(
                    Team.lc_id == target.lc_id,
                    Team.function_id == target.function_id,
                    _overlapping(Term.start_date, Term.end_date, start, end),
                )
                .order_by(Team.name)
            ).scalars()
        )
        rows: list[tuple[Target | None, Target, str, int]] = [
            (t := Target("team", team_id=team.id), t, team.name,
             len(_team_places(session, [team.id], start, end)))
            for team in teams
        ]  # fmt: skip
        in_teams = _team_places(session, [team.id for team in teams], start, end)
        members = set(
            session.execute(
                select(Membership.id).where(
                    Membership.lc_id == target.lc_id,
                    Membership.function_id == target.function_id,
                    active,
                )
            ).scalars()
        )
        teamless = Target("no_team", lc_id=target.lc_id, function_id=target.function_id)
        headcount = len(members - in_teams)
        if headcount or records_for(session, teamless, _all_kpi_ids(session), start, end):
            rows.append((None, teamless, "Not in a team", headcount))
        return rows
    if target.level == "team":
        places = session.execute(
            select(Membership.id, Person.full_name)
            .join(TeamMember, TeamMember.membership_id == Membership.id)
            .join(Person, Person.id == Membership.person_id)
            .where(
                TeamMember.team_id == target.team_id,
                _overlapping(TeamMember.start_date, TeamMember.end_date, start, end),
            )
            .order_by(Person.full_name, Membership.id)
        ).all()
        seen: set[int] = set()
        result: list[tuple[Target | None, Target, str, int]] = []
        for membership_id, name in places:
            if membership_id not in seen:
                seen.add(membership_id)
                t = Target("member", membership_id=membership_id)
                result.append((t, t, name, 1))
        return result
    return []


def _all_kpi_ids(session: Session) -> list[int]:
    return list(
        session.execute(
            select(Attribute.id).where(Attribute.applies_to == AttributeAppliesTo.KPI)
        ).scalars()
    )


def breakdown(
    session: Session, target: Target, metric: Attribute, start: date, end: date
) -> list[BreakdownRow]:
    """One metric, one level down from `target` (S1): Australia → LCs, LC → functions,
    function → teams and "Not in a team", team → members, member → nothing.

    Performance numbers (EXPA, SONA) belong to an LC, so they only break down
    Australia → LCs; below that the list is empty.
    """
    if is_performance(metric) and target.level != "australia":
        return []
    rows: list[BreakdownRow] = []
    for drill, values_target, row_label, headcount in _children(session, target, start, end):
        if is_performance(metric):
            line = _performance_lines(session, values_target, [metric], start, end)[metric.id]
        else:
            line = _lines(session, values_target, [metric], start, end)[metric.id]
        rows.append((drill, row_label, headcount, line))
    return rows


# --- The chart ----------------------------------------------------------------------

# (from, to, actual, goal) for one week or month of the chart.
Point = tuple[date, date, float | None, float | None]


def _periods(start: date, end: date, monthly: bool) -> list[tuple[date, date]]:
    """The range cut into Monday-to-Sunday weeks (or calendar months), clipped to it."""
    if monthly:
        return [(max(m, start), min(_month_end(m), end)) for m in month_starts(start, end)]
    return [(max(w.start, start), min(w.end, end)) for w in weeks_between(start, end)]


def series(
    session: Session,
    target: Target,
    metric: Attribute,
    start: date,
    end: date,
    grain: Literal["auto", "month"] = "auto",
) -> tuple[Literal["week", "month"], list[Point]]:
    """One metric week by week (actual and goal) for the chart.

    Each week is clipped to the range and uses the same rules as the tables, so the
    points add up to the range's total. EXPA numbers stored per month (sign-ups,
    process times) come month by month instead.

    `grain="month"` cuts any metric by calendar month (Home's chart, step 7). A week
    that crosses two months is split by days, exactly as the tables split it.
    """
    source = exchange.EXPA_METRIC_SOURCES.get(metric.key)
    monthly = grain == "month" or isinstance(source, exchange.MonthlySource)
    periods = _periods(start, end, monthly)
    values_target = _value_target(session, target) if is_performance(metric) else target

    goals = monthly_goals(session, values_target, [metric], month_starts(start, end)).get(
        metric.id, {}
    )
    records = records_for(session, values_target, [metric.id], start, end).get(metric.id, [])
    points: list[Point] = []
    for first, last in periods:
        if source is not None:
            actual = _expa_values(session, values_target, first, last).get(metric.key)
        else:
            actual = combine_actual(records, metric.aggregation, first, last)
        goal = prorate_goal(goals, metric.aggregation, first, last)
        points.append((first, last, actual, goal))
    return ("month" if monthly else "week"), points


def home_metric_key(session: Session, target: Target) -> str | None:
    """The metric Home's chart opens on for this view (step 7, `docs/home-page.md`).

    Function, team and member views have one function, so they use its default from
    `home_chart_default` (data, not code: an admin can change it). The check that the
    default is still active and usable lives in `resolve_home_chart_kpi`. LC and
    Australia views span every function, so there is no single default: None.
    """
    if target.level not in ("function", "team", "member"):
        return None
    facts = _facts(session, target)
    if facts is None or facts.function_id is None:
        return None
    metric = resolve_home_chart_kpi(session, function_id=facts.function_id, kpi_key=None)
    return metric.key if metric is not None else None


def breakdown_line(
    session: Session, target: Target, metric: Attribute, start: date, end: date
) -> GvaLine:
    """The view's own line for one metric (the row above a breakdown)."""
    if is_performance(metric):
        values = _value_target(session, target)
        return _performance_lines(session, values, [metric], start, end)[metric.id]
    return _lines(session, target, [metric], start, end)[metric.id]

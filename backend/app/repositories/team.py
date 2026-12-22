"""Queries over `team` / `team_member`."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.models.membership import Team, TeamMember
from app.models.org import LC, Function, LCType, Term


def get_current_teams_for_memberships(
    session: Session, membership_ids: Sequence[int], as_of: date | None = None
) -> dict[int, Team]:
    """The team each membership is currently in, keyed by membership id.

    "Current" uses `team_member`'s own dates, the same rule as memberships
    (`start_date <= as_of`, and `end_date` empty or not passed). A membership with no
    current `team_member` row (e.g. an LCVP) is simply absent from the result.
    """
    if not membership_ids:
        return {}
    reference_date = as_of if as_of is not None else date.today()
    stmt = (
        select(TeamMember.membership_id, Team)
        .join(Team, Team.id == TeamMember.team_id)
        .where(
            TeamMember.membership_id.in_(membership_ids),
            TeamMember.start_date <= reference_date,
            or_(TeamMember.end_date.is_(None), TeamMember.end_date >= reference_date),
        )
    )
    return {membership_id: team for membership_id, team in session.execute(stmt).tuples()}


def create_team(
    session: Session,
    *,
    lc_id: int,
    function_id: int,
    term_id: int,
    name: str,
    actor_membership_id: int | None = None,
) -> Team:
    """Create a team in one LC, function and term, and audit it (`team.create`).

    Refuses (ValueError, with a message a person can act on):

    - an LC, function or term that doesn't exist;
    - a term of the wrong level (an MC term for an LC team, or the reverse);
    - a name already used in the same LC, function and term, ignoring case and
      spaces at the ends. The database doesn't enforce this, so it's checked here.

    Flushes but doesn't commit: the caller owns the transaction.
    """
    lc = session.get(LC, lc_id)
    if lc is None:
        raise ValueError(f"There is no LC with id {lc_id}.")
    if session.get(Function, function_id) is None:
        raise ValueError(f"There is no function with id {function_id}.")
    term = session.get(Term, term_id)
    if term is None:
        raise ValueError(f"There is no term with id {term_id}.")

    lc_level = "mc" if lc.type == LCType.MC else "lc"
    if term.level is not None and term.level != lc_level:
        raise ValueError(
            f"{term.name} is an {term.level.upper()} term; "
            f"a team in {lc.name} needs an {lc_level.upper()} term."
        )

    clean_name = name.strip()
    duplicate = session.execute(
        select(Team.id).where(
            Team.lc_id == lc_id,
            Team.function_id == function_id,
            Team.term_id == term_id,
            func.lower(Team.name) == clean_name.lower(),
        )
    ).first()
    if duplicate is not None:
        raise ValueError(f"There is already a team called {clean_name} in that function and term.")

    team = Team(lc_id=lc_id, function_id=function_id, term_id=term_id, name=clean_name)
    session.add(team)
    session.flush()
    record_audit(
        session,
        action="team.create",
        resource_type="team",
        resource_id=team.id,
        summary=f"Created team {clean_name} in {lc.name}",
        actor_membership_id=actor_membership_id,
        diff={"after": {"lc_id": lc_id, "function_id": function_id, "term_id": term_id}},
    )
    return team

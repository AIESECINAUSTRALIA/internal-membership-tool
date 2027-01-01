"""`create_team` (MVP task 1.7: the demo seed makes teams through it)."""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.org import LCType, Term
from app.models.privacy import AuditLog
from app.repositories.team import create_team
from tests.helpers import make_function, make_lc


def _term(db: Session, level: str | None) -> Term:
    term = Term(
        name=f"Test term {level}",
        start_date=date(2026, 6, 1),
        end_date=date(2026, 11, 30),
        level=level,
    )
    db.add(term)
    db.flush()
    return term


def test_create_team(db_session: Session) -> None:
    lc = make_lc(db_session)
    function = make_function(db_session)
    term = _term(db_session, "lc")

    team = create_team(
        db_session, lc_id=lc.id, function_id=function.id, term_id=term.id, name="Test Alpha"
    )

    assert (team.lc_id, team.function_id, team.term_id, team.name) == (
        lc.id,
        function.id,
        term.id,
        "Test Alpha",
    )
    audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "team.create", AuditLog.resource_id == team.id)
    ).scalar_one()
    assert audit.resource_type == "team"


def test_create_team_refuses_duplicate_name(db_session: Session) -> None:
    lc = make_lc(db_session)
    function = make_function(db_session)
    term = _term(db_session, "lc")
    common = {"lc_id": lc.id, "function_id": function.id, "term_id": term.id}
    create_team(db_session, **common, name="Test Alpha")

    with pytest.raises(ValueError, match="already a team called"):
        create_team(db_session, **common, name="test alpha ")


def test_create_team_refuses_mc_term_for_lc(db_session: Session) -> None:
    lc = make_lc(db_session)
    function = make_function(db_session)
    mc_term = _term(db_session, "mc")

    with pytest.raises(ValueError, match="MC term"):
        create_team(
            db_session, lc_id=lc.id, function_id=function.id, term_id=mc_term.id, name="Test A"
        )


def test_create_team_refuses_missing_rows(db_session: Session) -> None:
    lc = make_lc(db_session, lc_type=LCType.LC)
    function = make_function(db_session)
    with pytest.raises(ValueError, match="term"):
        create_team(db_session, lc_id=lc.id, function_id=function.id, term_id=-1, name="Test A")

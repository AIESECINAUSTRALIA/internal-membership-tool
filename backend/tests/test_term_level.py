"""Terms have a level, so an LC member is never put in an MC term (MVP task 1.7).

MC terms run 1 Aug – 31 Jul and overlap the LC terms (1 Dec – 31 May and
1 Jun – 30 Nov). Without a level, the term lookup picked whichever overlapping
term started latest, so an LC member added in September landed in the MC term.
"""

from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permissions import MembershipContext
from app.models.membership import Membership
from app.models.org import LC, LCType, Term
from app.models.person import Person
from app.repositories.membership import add_member
from tests.helpers import make_lc


def _term(db: Session, name: str, start: date, end: date, level: str | None) -> Term:
    term = Term(name=name, start_date=start, end_date=end, level=level)
    db.add(term)
    db.flush()
    return term


def _mcp(mc: LC) -> list[MembershipContext]:
    """An MC President actor: allowed to add anyone below them, anywhere."""
    return [
        MembershipContext(
            membership_id=-1,
            person_id=-1,
            lc_id=mc.id,
            position_key="mcp",
            position_rank=7,
            lc_type="MC",
        )
    ]


def _add(
    db: Session,
    mc: LC,
    *,
    lc: LC,
    position_key: str,
    start: date,
    end: date,
    term_id: int | None = None,
) -> dict[str, object]:
    return add_member(
        db,
        _mcp(mc),
        email="test_term_level@aiesec.net",
        first_name="Test",
        last_name="Person",
        lc_id=lc.id,
        position_key=position_key,
        start_date=start,
        end_date=end,
        term_id=term_id,
    )


def _membership_term(db: Session) -> Term:
    membership = db.execute(
        select(Membership)
        .join(Person, Person.id == Membership.person_id)
        .where(Person.aiesec_email == "test_term_level@aiesec.net")
    ).scalar_one()
    term = db.get(Term, membership.term_id)
    assert term is not None
    return term


@pytest.fixture
def mc(db_session: Session) -> LC:
    return make_lc(db_session, name="Test MC", lc_type=LCType.MC)


@pytest.fixture
def lc(db_session: Session) -> LC:
    return make_lc(db_session, name="Test LC")


def test_lc_membership_gets_lc_term_not_mc_term(db_session: Session, mc: LC, lc: LC) -> None:
    _term(db_session, "Test 26.2", date(2026, 6, 1), date(2026, 11, 30), "lc")
    _term(db_session, "Test MC 2026/27", date(2026, 8, 1), date(2027, 7, 31), "mc")

    result = _add(
        db_session,
        mc,
        lc=lc,
        position_key="member",
        start=date(2026, 9, 1),
        end=date(2026, 11, 30),
    )

    assert result == {"status": "created"}
    assert _membership_term(db_session).name == "Test 26.2"


def test_mc_membership_gets_mc_term(db_session: Session, mc: LC) -> None:
    _term(db_session, "Test 27.1", date(2026, 12, 1), date(2027, 5, 31), "lc")
    _term(db_session, "Test MC 2026/27", date(2026, 8, 1), date(2027, 7, 31), "mc")

    result = _add(
        db_session,
        mc,
        lc=mc,
        position_key="mcd",
        start=date(2026, 12, 15),
        end=date(2027, 7, 31),
    )

    assert result == {"status": "created"}
    assert _membership_term(db_session).name == "Test MC 2026/27"


def test_explicit_term_of_wrong_level_is_rejected(db_session: Session, mc: LC, lc: LC) -> None:
    mc_term = _term(db_session, "Test MC 2026/27", date(2026, 8, 1), date(2027, 7, 31), "mc")

    result = _add(
        db_session,
        mc,
        lc=lc,
        position_key="member",
        start=date(2026, 9, 1),
        end=date(2026, 11, 30),
        term_id=mc_term.id,
    )

    assert result["status"] == "rejected"
    assert result["message"] == "The chosen term is an MC term. Choose an LC term."


def test_term_without_level_matches_both(db_session: Session, mc: LC, lc: LC) -> None:
    _term(db_session, "Test any-level", date(2026, 6, 1), date(2027, 5, 31), None)

    lc_result = _add(
        db_session,
        mc,
        lc=lc,
        position_key="member",
        start=date(2026, 9, 1),
        end=date(2026, 11, 30),
    )
    assert lc_result == {"status": "created"}

    mc_result = add_member(
        db_session,
        _mcp(mc),
        email="test_term_level_mc@aiesec.net",
        first_name="Test",
        last_name="Director",
        lc_id=mc.id,
        position_key="mcd",
        start_date=date(2026, 9, 1),
        end_date=date(2027, 5, 31),
    )
    assert mc_result == {"status": "created"}


def test_term_level_must_be_lc_or_mc(db_session: Session) -> None:
    with pytest.raises(IntegrityError) as exc:
        _term(db_session, "Test bad", date(2026, 6, 1), date(2026, 11, 30), "xx")
    assert "ck_term_level" in str(exc.value)


def test_migration_backfills_levels_from_standard_dates(db_session: Session) -> None:
    """Terms made before 0005 get a level when their dates are AIESEC's standard ones."""
    import importlib

    migration = importlib.import_module("migrations.versions.0005_term_level")
    lc_1 = _term(db_session, "Test .1", date(2025, 12, 1), date(2026, 5, 31), None)
    lc_2 = _term(db_session, "Test .2", date(2026, 6, 1), date(2026, 11, 30), None)
    mc = _term(db_session, "Test MC", date(2026, 8, 1), date(2027, 7, 31), None)
    odd = _term(db_session, "Test odd", date(2026, 1, 15), date(2026, 3, 1), None)

    for statement in migration.BACKFILL_LEVELS:
        db_session.execute(text(statement))
    for term in (lc_1, lc_2, mc, odd):
        db_session.refresh(term)

    assert [t.level for t in (lc_1, lc_2, mc, odd)] == ["lc", "lc", "mc", None]

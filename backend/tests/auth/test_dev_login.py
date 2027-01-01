"""Local dev sign-in: `GET /auth/dev-personas` and `POST /auth/dev-login`.

These exist so features can be tried on a laptop against the real backend without
EXPA. They must follow the same "who may sign in" rules as the EXPA callback, and
must not exist at all unless DEV_LOGIN_ENABLED is on (docs/auth.md).
"""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.sessions import hash_token
from app.models.person import Person, PersonStatus
from app.models.privacy import AuditLog
from app.models.user_session import UserSession
from tests.helpers import (
    YEAR_AGO,
    make_function,
    make_lc,
    make_membership,
    make_person,
    make_position,
    make_term,
)

LOGIN_URL = "/api/v1/auth/dev-login"
PERSONAS_URL = "/api/v1/auth/dev-personas"


@pytest.fixture
def dev_login_on(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Switch the dev sign-in on for one test. Settings are cached per process, so
    the cache is cleared before and after."""
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def dev_login_off(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Switch the dev sign-in off for one test, whatever the developer's .env says
    (the backend container reads .env, where it may well be on)."""
    monkeypatch.setenv("DEV_LOGIN_ENABLED", "false")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _allocated_person(
    db: Session, *, email: str = "test_ada@aiesec.net", full_name: str = "Ada Lovelace"
) -> Person:
    person = make_person(db, email=email, full_name=full_name)
    # LC names and position/function labels are unique, so anyone after Ada gets
    # lookups of their own.
    suffix = "" if full_name == "Ada Lovelace" else f" {person.id}"
    make_membership(
        db,
        person=person,
        lc=make_lc(db, name=f"Test Melbourne Uni{suffix}"),
        position=make_position(db, key=f"test_pos_{person.id}", label=f"Test LCVP{suffix}"),
        function=make_function(db, key=f"test_fn_{person.id}", label=f"Test oGV{suffix}"),
        term=make_term(db),
    )
    return person


def _sessions_for(db: Session, person: Person) -> list[UserSession]:
    return list(db.execute(select(UserSession).where(UserSession.person_id == person.id)).scalars())


def test_flag_off_both_endpoints_404(
    client: TestClient, db_session: Session, dev_login_off: None
) -> None:
    _allocated_person(db_session)

    assert client.get(PERSONAS_URL).status_code == 404
    assert client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"}).status_code == 404


def test_login_sets_cookie_and_me_works(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    _allocated_person(db_session)

    response = client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})

    assert response.status_code == 204
    assert "__session" in response.cookies
    me = client.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["person"]["aiesec_email"] == "test_ada@aiesec.net"


def test_login_keeps_a_real_expa_id(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    """Only people never linked to EXPA get the `dev-` placeholder."""
    person = _allocated_person(db_session)
    person.expa_id = "424242"
    db_session.flush()

    client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})

    assert person.expa_id == "424242"
    assert client.get("/api/v1/me").status_code == 200


def test_login_is_case_insensitive_on_email(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    person = _allocated_person(db_session)

    response = client.post(LOGIN_URL, json={"email": "  TEST_Ada@AIESEC.net "})

    assert response.status_code == 204
    assert len(_sessions_for(db_session, person)) == 1


def test_login_writes_audit_without_email(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    person = _allocated_person(db_session)

    client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})

    entries = list(
        db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "auth.dev_login", AuditLog.actor_person_id == person.id
            )
        ).scalars()
    )
    assert len(entries) == 1
    assert "test_ada" not in entries[0].summary
    assert "test_ada" not in str(entries[0].diff)


def _assert_refused(response_status: int, body: object) -> None:
    assert response_status == 403
    assert body == {"detail": "not_allocated"}


def test_login_refuses_unknown_email(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    response = client.post(LOGIN_URL, json={"email": "test_nobody@aiesec.net"})

    _assert_refused(response.status_code, response.json())


def test_login_refuses_no_active_membership(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    person = make_person(db_session)
    make_membership(
        db_session,
        person=person,
        lc=make_lc(db_session),
        position=make_position(db_session),
        term=make_term(db_session),
        start=YEAR_AGO,
        end=YEAR_AGO,  # ended a year ago
    )

    response = client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})

    _assert_refused(response.status_code, response.json())
    assert _sessions_for(db_session, person) == []


@pytest.mark.parametrize("status", [PersonStatus.ANONYMISED, PersonStatus.INACTIVE])
def test_login_refuses_blocked_person(
    client: TestClient, db_session: Session, dev_login_on: None, status: PersonStatus
) -> None:
    person = _allocated_person(db_session)
    person.status = status
    db_session.flush()

    response = client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})

    _assert_refused(response.status_code, response.json())
    assert _sessions_for(db_session, person) == []


def test_second_login_revokes_first_session(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    _allocated_person(db_session)
    second = _allocated_person(db_session, email="test_grace@aiesec.net", full_name="Grace")

    client.post(LOGIN_URL, json={"email": "test_ada@aiesec.net"})
    first_token = client.cookies.get("__session")
    assert first_token is not None
    client.post(LOGIN_URL, json={"email": "test_grace@aiesec.net"})

    old = db_session.execute(
        select(UserSession).where(UserSession.token_hash == hash_token(first_token))
    ).scalar_one_or_none()
    assert old is None or old.revoked_at is not None
    assert len(_sessions_for(db_session, second)) == 1


def test_personas_lists_only_eligible_people(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    _allocated_person(db_session)
    make_person(db_session, email="test_unallocated@aiesec.net", full_name="Nobody")
    blocked = _allocated_person(db_session, email="test_gone@aiesec.net", full_name="Gone")
    blocked.status = PersonStatus.ANONYMISED
    db_session.flush()

    response = client.get(PERSONAS_URL)

    assert response.status_code == 200
    by_email = {p["email"]: p for p in response.json()}
    assert by_email["test_ada@aiesec.net"] == {
        "email": "test_ada@aiesec.net",
        "full_name": "Ada Lovelace",
        "memberships": ["Test LCVP · Test oGV · Test Melbourne Uni"],
    }
    assert "test_unallocated@aiesec.net" not in by_email
    assert "test_gone@aiesec.net" not in by_email


def test_login_requires_allowed_origin(
    client: TestClient, db_session: Session, dev_login_on: None
) -> None:
    _allocated_person(db_session)

    response = client.post(
        LOGIN_URL,
        json={"email": "test_ada@aiesec.net"},
        headers={"Origin": "https://evil.example"},
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "Invalid request origin"}

"""The database role the deployed app runs as (migration 0012, docs/data-model.md).

On a deployment the app signs in to Postgres as `membership_tool_app_<env>`, which
gets all its rights from the shared role `membership_tool_runtime`. Locally and in CI
the tests connect as a superuser, which ignores grants, so each test first switches to
the runtime role with `SET LOCAL ROLE`. The `db_session` fixture's rollback undoes it.
"""

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.core.audit import record_audit

RUNTIME_ROLE = "membership_tool_runtime"


def _become_the_app(session: Session) -> None:
    session.execute(text(f"SET LOCAL ROLE {RUNTIME_ROLE}"))


def test_runtime_role_can_write_tables(db_session: Session) -> None:
    _become_the_app(db_session)

    # The insert also needs the id sequence, so this covers the sequence grant.
    db_session.execute(
        text(
            "INSERT INTO person (full_name, aiesec_email, join_date, status) "
            "VALUES ('Runtime Role', 'runtime.role@demo.invalid', '2026-12-31', 'ACTIVE')"
        )
    )
    name = db_session.execute(
        text("SELECT full_name FROM person WHERE aiesec_email = 'runtime.role@demo.invalid'")
    ).scalar_one()

    assert name == "Runtime Role"


def test_runtime_role_can_add_to_and_read_the_audit_log(db_session: Session) -> None:
    _become_the_app(db_session)

    entry = record_audit(
        db_session,
        action="test.runtime_role",
        resource_type="person",
        resource_id=1,
        summary="Written as the runtime role",
    )

    assert entry.id is not None


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET summary = 'tampered'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_runtime_role_cannot_change_the_audit_log(db_session: Session, statement: str) -> None:
    _become_the_app(db_session)

    with pytest.raises(ProgrammingError) as error:
        db_session.execute(text(statement))

    # A *permission* error, not the append-only trigger's error: this proves the grants
    # work by themselves, as a second layer (test_audit_log.py covers the triggers).
    assert isinstance(error.value.orig, InsufficientPrivilege)


def test_runtime_role_cannot_change_the_schema(db_session: Session) -> None:
    _become_the_app(db_session)

    with pytest.raises(ProgrammingError) as error:
        db_session.execute(text("CREATE TABLE sneaky (id integer)"))

    assert isinstance(error.value.orig, InsufficientPrivilege)


@pytest.mark.parametrize(
    "statement", ["UPDATE alembic_version SET version_num = 'x'", "DELETE FROM alembic_version"]
)
def test_runtime_role_cannot_change_the_migration_history(
    db_session: Session, statement: str
) -> None:
    """`alembic_version` says which migrations have run. A wrong value blocks deploys."""
    _become_the_app(db_session)

    with pytest.raises(ProgrammingError) as error:
        db_session.execute(text(statement))

    assert isinstance(error.value.orig, InsufficientPrivilege)


def test_future_tables_are_granted(db_session: Session) -> None:
    """A later migration's new table works for the app without its own GRANT."""
    db_session.execute(text("CREATE TABLE added_later (id serial PRIMARY KEY, label text)"))

    _become_the_app(db_session)
    db_session.execute(text("INSERT INTO added_later (label) VALUES ('ok')"))

    assert db_session.execute(text("SELECT label FROM added_later")).scalar_one() == "ok"

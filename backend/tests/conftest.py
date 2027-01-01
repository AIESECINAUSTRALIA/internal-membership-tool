"""Shared pytest fixtures.

Tests run against the real, already-migrated database pointed to by
`DATABASE_URL` (see `docs/local-development.md` and the CI workflow) rather
than a mocked or in-memory one, so they catch anything a mock would hide —
constraint violations, FK behaviour, enum/check constraints.
"""

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
import time_machine
from sqlalchemy.orm import Session

from app.db.session import engine

# Every test runs as if today were Thursday 15 October 2026. The test data has fixed 2026
# dates, so on the real date these tests all broke on 1 January 2027 and blocked a deploy.
# The clock still ticks. It starts here, not in a fixture, so that dates worked out while a
# test file loads match too. A test that needs another day can use `time_machine.travel`.
time_machine.travel(datetime(2026, 10, 15, 2, 0, tzinfo=UTC), tick=True).start()


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """A session bound to a connection-level transaction that's always rolled
    back, so a test can `add`/`flush` freely without leaving data behind or
    depending on any other test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")

    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import QueuePool

from app.db.session import engine
from app.main import app

client = TestClient(app)


def test_health_answers_without_signing_in() -> None:
    # Under /api so Firebase Hosting forwards it, and not called /healthz because
    # Cloud Run reserves some paths ending in "z" (docs/deployment.md).
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_does_not_touch_the_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """A slow or stopped database must not make the API look down."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("the health check opened a database connection")

    monkeypatch.setattr(engine.pool, "connect", refuse)

    assert client.get("/api/v1/health").status_code == 200


def test_the_connection_pool_fits_the_smallest_cloud_sql_instance() -> None:
    # 5 kept open + 2 extra = at most 7 connections per API instance (design §5.2).
    pool = engine.pool
    assert isinstance(pool, QueuePool)
    assert pool.size() == 5
    assert pool._max_overflow == 2


def test_root() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "message" in response.json()

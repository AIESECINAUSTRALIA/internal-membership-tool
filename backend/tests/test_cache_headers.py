"""API responses must never be cached by a shared cache (app/main.py).

On GCP, Firebase Hosting's CDN sits in front of the API. Without
`Cache-Control: private, no-store`, one person's data could be served to another.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_api_responses_are_not_cacheable() -> None:
    # A 401 is still an /api response: it gets the header too.
    response = client.get("/api/v1/me")

    assert response.status_code == 401
    assert response.headers["cache-control"] == "private, no-store"


def test_rejected_writes_are_not_cacheable() -> None:
    # Rejected by the Origin check before any route runs.
    response = client.post("/api/v1/auth/logout")

    assert response.status_code == 403
    assert response.headers["cache-control"] == "private, no-store"


def test_non_api_routes_are_left_alone() -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert "cache-control" not in response.headers

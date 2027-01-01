"""`GET /api/v1/exchange/people`: unique people per stage for any range, asked live.

EXPA counts people uniquely within one call, so stored weeks can't be added up into a
month or a term: the API asks EXPA for exactly the range being viewed (Tech Lead,
2026-12-29). EXPA is replaced by `httpx.MockTransport` serving the fixture; sign-in is
replaced with test-double actors, as in `test_exchange_api.py`.
"""

import json
from collections.abc import Generator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.api.v1 import exchange as exchange_api
from app.main import app
from app.models.membership import Membership
from app.models.org import LC, LCType, Position
from app.models.person import Person
from app.services.exchange_people import CACHE_FOR
from app.services.expa_analytics import ExpaAnalyticsClient
from tests.helpers import make_membership, make_person, make_term

URL = "/api/v1/exchange/people"
TOKEN = "secret-people-token-789"
FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "expa" / "performance_v3_week.json").read_text()
)


def _position(db: Session, key: str, rank: int) -> Position:
    found = db.execute(select(Position).where(Position.key == key)).scalar_one_or_none()
    if found is None:
        found = Position(key=key, label=key.upper(), rank=rank, active=True)
        db.add(found)
        db.flush()
    return found


@dataclass
class PeopleApi:
    client: TestClient
    mc: LC
    mu: LC
    people: dict[str, tuple[Person, Membership]]
    calls: list[dict[str, str]] = field(default_factory=list)
    answer: Any = None  # a callable(request) -> Response, or None for the fixture

    def act_as(self, who: str) -> None:
        person, membership = self.people[who]
        app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
            person=person, active_memberships=[membership], acting_membership=membership
        )

    def get(self, start: str = "2026-11-01", end: str = "2026-11-30") -> httpx.Response:
        return self.client.get(URL, params={"start": start, "end": end})


@pytest.fixture
def api(db_session: Session) -> Generator[PeopleApi, None, None]:
    db_session.execute(update(LC).values(expa_office_id=None))
    mc = LC(name="Test Pp MC", type=LCType.MC, active=True, expa_office_id=1591)
    mu = LC(name="Test Pp MU", type=LCType.LC, active=True, expa_office_id=1496)
    usyd = LC(name="Test Pp A-USYD", type=LCType.LC, active=True, expa_office_id=656)
    db_session.add_all([mc, mu, usyd])
    db_session.flush()
    term = make_term(db_session, name="Test Pp term")
    people = {}
    for who, lc, position in (
        ("mcvp", mc, _position(db_session, "mcvp", 10)),
        ("mu_member", mu, _position(db_session, "member", 1)),
    ):
        person = make_person(db_session, email=f"test-pp-{who}@aiesec.net")
        people[who] = (
            person,
            make_membership(db_session, person=person, lc=lc, position=position, term=term),
        )

    fixture = PeopleApi(client=None, mc=mc, mu=mu, people=people)  # type: ignore[arg-type]

    def handler(request: httpx.Request) -> httpx.Response:
        fixture.calls.append(dict(request.url.params))
        if fixture.answer is not None:
            response: httpx.Response = fixture.answer(request)
            return response
        return httpx.Response(200, json=FIXTURE)

    def client() -> ExpaAnalyticsClient:
        http = httpx.Client(transport=httpx.MockTransport(handler))
        return ExpaAnalyticsClient(TOKEN, "https://analytics.example.org/analyze.json", http)

    exchange_api.people_cache.clear()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[exchange_api.get_expa_client] = client
    with TestClient(app) as test_client:
        fixture.client = test_client
        yield fixture
    app.dependency_overrides.clear()
    exchange_api.people_cache.clear()


def _raise(error: Exception) -> httpx.Response:
    raise error


def _people(office: dict[str, Any], product: str, stage: str) -> int:
    return next(
        c["people"] for c in office["people"] if c["product"] == product and c["stage"] == stage
    )


def test_mc_sees_australia_first_and_every_lc(api: PeopleApi) -> None:
    api.act_as("mcvp")

    response = api.get()

    assert response.status_code == 200
    offices = response.json()["offices"]
    assert [o["name"] for o in offices] == ["Test Pp MC", "Test Pp A-USYD", "Test Pp MU"]
    assert _people(offices[0], "GV", "applied") == 30  # the national block
    # One call for the exact range, on the MC's office.
    assert api.calls[0]["start_date"] == "2026-11-01"
    assert api.calls[0]["end_date"] == "2026-11-30"
    assert api.calls[0]["performance_v3[office_id]"] == "1591"


def test_lc_member_sees_only_their_lc(api: PeopleApi) -> None:
    api.act_as("mu_member")

    offices = api.get().json()["offices"]

    assert [o["lcId"] for o in offices] == [api.mu.id]
    assert _people(offices[0], "GV", "applied") == 10
    assert _people(offices[0], "GTa", "applied") == 2


def test_every_product_and_stage_is_listed_and_missing_cells_are_zero(api: PeopleApi) -> None:
    api.act_as("mu_member")

    office = api.get().json()["offices"][0]

    assert len(office["people"]) == 3 * 8  # no opens: EXPA has no people count for them
    assert _people(office, "GTe", "completed") == 0


def test_the_same_range_is_remembered_for_an_hour(
    api: PeopleApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 12, 29, 9, 0)
    monkeypatch.setattr(exchange_api.people_cache, "now", lambda: now)
    api.act_as("mu_member")

    api.get()
    api.act_as("mcvp")  # another viewer, same range: still one EXPA call
    api.get()
    assert len(api.calls) == 1

    api.get(end="2026-11-29")  # another range
    assert len(api.calls) == 2

    now += CACHE_FOR + timedelta(seconds=1)
    api.get()
    assert len(api.calls) == 3


@pytest.mark.parametrize(
    "answer",
    [
        lambda r: httpx.Response(500, json={}),
        lambda r: httpx.Response(401, json={}),
        lambda r: httpx.Response(200, json={"response": {}}),
        # httpx puts the URL, and so the token, in these exceptions' text.
        lambda r: _raise(httpx.ConnectError(f"could not reach {r.url}", request=r)),
        lambda r: _raise(httpx.ReadTimeout(f"timed out on {r.url}", request=r)),
    ],
)
def test_expa_failing_gives_503_without_the_token(api: PeopleApi, answer: Any) -> None:
    api.answer = answer
    api.act_as("mu_member")

    response = api.get()

    assert response.status_code == 503
    assert "Unique people aren't available" in response.json()["detail"]
    assert TOKEN not in response.text


def test_no_token_configured_gives_503(api: PeopleApi) -> None:
    app.dependency_overrides.pop(exchange_api.get_expa_client)
    app.dependency_overrides[exchange_api.get_expa_client] = lambda: None
    api.act_as("mu_member")

    response = api.get()

    assert response.status_code == 503
    assert "EXPA_ACCESS_TOKEN" in response.json()["detail"]


def test_a_failure_is_not_remembered(api: PeopleApi) -> None:
    api.answer = lambda r: httpx.Response(500, json={})
    api.act_as("mu_member")
    api.get()

    api.answer = None
    response = api.get()

    assert response.status_code == 200
    assert len(api.calls) == 2


@pytest.mark.parametrize(
    ("start", "end"), [("2026-12-31", "2026-12-01"), ("2025-01-01", "2026-12-31")]
)
def test_bad_ranges_are_422_and_ask_nothing(api: PeopleApi, start: str, end: str) -> None:
    api.act_as("mu_member")

    assert api.get(start, end).status_code == 422
    assert api.calls == []


def test_unallocated_is_403(api: PeopleApi) -> None:
    person, _ = api.people["mu_member"]
    app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
        person=person, active_memberships=[], acting_membership=None
    )

    assert api.get().status_code == 403


def test_signed_out_is_401(api: PeopleApi) -> None:
    app.dependency_overrides.pop(get_current_actor, None)

    assert api.get().status_code == 401


def test_an_lc_viewer_after_the_mc_still_sees_only_their_lc(api: PeopleApi) -> None:
    """The cache holds the whole country; scope must be applied after it."""
    api.act_as("mcvp")
    api.get()
    api.act_as("mu_member")

    offices = api.get().json()["offices"]

    assert [o["lcId"] for o in offices] == [api.mu.id]
    assert len(api.calls) == 1


@pytest.mark.parametrize("token", ["", "   "])
def test_the_real_client_is_none_without_a_token(
    monkeypatch: pytest.MonkeyPatch, token: str
) -> None:
    monkeypatch.setenv("EXPA_ACCESS_TOKEN", token)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        dependency = exchange_api.get_expa_client()
        assert next(dependency) is None
    finally:
        get_settings.cache_clear()


def test_no_mc_office_id_gives_503(api: PeopleApi, db_session: Session) -> None:
    db_session.execute(update(LC).where(LC.id == api.mc.id).values(expa_office_id=None))
    api.act_as("mu_member")

    response = api.get()

    assert response.status_code == 503
    assert "no EXPA office id" in response.json()["detail"]
    assert api.calls == []


def test_no_database_transaction_is_open_while_expa_answers(
    api: PeopleApi, db_session: Session
) -> None:
    """EXPA can take seconds. Holding a database connection meanwhile would starve the
    rest of the app on a small database, so the read is finished before the call."""
    seen: list[bool] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(db_session.in_transaction())
        return httpx.Response(200, json=FIXTURE)

    api.answer = answer
    api.act_as("mu_member")

    response = api.get()

    assert response.status_code == 200
    assert seen == [False]
    assert [o["lcId"] for o in response.json()["offices"]] == [api.mu.id]

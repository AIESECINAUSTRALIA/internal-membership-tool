"""`GET /api/v1/exchange/summary`: the synced EXPA numbers for a date range (MVP step 4).

Authentication is replaced with test-double actors, as in `test_home_api.py`. Other
LCs' EXPA office ids are cleared inside each test's transaction, so only the LCs made
here take part whatever the local database holds.
"""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.main import app
from app.models.membership import Membership
from app.models.org import LC, LCType, Position
from app.models.person import Person
from app.repositories.exchange import CountRow, MonthlyRow, replace_counts, replace_monthly
from app.services.expa_analytics import ALL
from tests.helpers import make_membership, make_person, make_term

URL = "/api/v1/exchange/summary"
# After every period the tests store, so each one is complete (see the partial-period tests).
SYNCED = datetime(2027, 2, 1, 1, 0, tzinfo=UTC)
WEEK_28_DEC = date(2026, 12, 28)


def _position(db: Session, key: str, rank: int) -> Position:
    found = db.execute(select(Position).where(Position.key == key)).scalar_one_or_none()
    if found is None:
        found = Position(key=key, label=key.upper(), rank=rank, active=True)
        db.add(found)
        db.flush()
    return found


@dataclass
class ExchangeApi:
    client: TestClient
    db: Session
    mc: LC
    mu: LC
    usyd: LC
    people: dict[str, tuple[Person, Membership]]

    def act_as(self, who: str) -> None:
        person, membership = self.people[who]
        app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
            person=person, active_memberships=[membership], acting_membership=membership
        )

    def get(self, start: str, end: str) -> Any:
        return self.client.get(URL, params={"start": start, "end": end})


@pytest.fixture
def api(db_session: Session) -> Generator[ExchangeApi, None, None]:
    db_session.execute(update(LC).values(expa_office_id=None))
    mc = LC(name="Test Ex MC", type=LCType.MC, active=True, expa_office_id=1591, short_code="TXM")
    mu = LC(name="Test Ex MU", type=LCType.LC, active=True, expa_office_id=1496, short_code="TXU")
    usyd = LC(name="Test Ex A-USYD", type=LCType.LC, active=True, expa_office_id=656)
    db_session.add_all([mc, mu, usyd])
    db_session.flush()

    term = make_term(db_session, name="Test Ex term")
    people = {}
    for who, lc, position in (
        ("mcvp", mc, _position(db_session, "mcvp", 10)),
        ("mu_lcvp", mu, _position(db_session, "lcvp", 6)),
        ("mu_member", mu, _position(db_session, "member", 1)),
    ):
        person = make_person(db_session, email=f"test-ex-{who}@aiesec.net")
        people[who] = (
            person,
            make_membership(db_session, person=person, lc=lc, position=position, term=term),
        )

    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        yield ExchangeApi(client, db_session, mc, mu, usyd, people)
    app.dependency_overrides.clear()


def _counts(api: ExchangeApi, lc: LC, week: date, applied: int, opens: int = 0) -> None:
    replace_counts(
        api.db,
        {lc.id},
        [week],
        [
            CountRow(lc.id, week, "GV", "applied", applied, None),
            CountRow(lc.id, week, ALL, "open", opens, None),
        ],
        SYNCED,
    )


def _cell(office: dict[str, Any], product: str, stage: str) -> int:
    return next(
        c["applications"]
        for c in office["funnel"]
        if c["product"] == product and c["stage"] == stage
    )


def _time(office: dict[str, Any], product: str, measure: str) -> float | None:
    return next(
        t["days"]
        for t in office["processTimes"]
        if t["product"] == product and t["measure"] == measure
    )


def test_mc_sees_every_lc_and_australia_first(api: ExchangeApi) -> None:
    api.act_as("mcvp")

    response = api.get("2026-12-01", "2026-12-31")

    assert response.status_code == 200
    offices = response.json()["offices"]
    assert [o["name"] for o in offices] == ["Test Ex MC", "Test Ex A-USYD", "Test Ex MU"]
    assert [o["isAustralia"] for o in offices] == [True, False, False]


@pytest.mark.parametrize("who", ["mu_lcvp", "mu_member"])
def test_lc_member_sees_only_their_lc(api: ExchangeApi, who: str) -> None:
    _counts(api, api.mu, date(2026, 12, 7), applied=5)
    _counts(api, api.usyd, date(2026, 12, 7), applied=9)
    api.act_as(who)

    offices = api.get("2026-12-01", "2026-12-31").json()["offices"]

    assert [o["lcId"] for o in offices] == [api.mu.id]
    assert _cell(offices[0], "GV", "applied") == 5


def test_funnel_lists_every_product_and_stage(api: ExchangeApi) -> None:
    api.act_as("mu_member")

    office = api.get("2026-12-01", "2026-12-31").json()["offices"][0]

    assert len(office["funnel"]) == 3 * 8
    assert {c["product"] for c in office["funnel"]} == {"GV", "GTa", "GTe"}
    assert _cell(office, "GTe", "completed") == 0


def test_a_crossing_week_is_split_by_days(api: ExchangeApi) -> None:
    """Mon 28 Dec – Sun 3 Jan: 3 of its 7 days fall in January."""
    _counts(api, api.mu, WEEK_28_DEC, applied=14, opens=7)
    api.act_as("mu_member")

    january = api.get("2027-01-01", "2027-01-31").json()["offices"][0]
    december = api.get("2026-12-01", "2026-12-31").json()["offices"][0]

    assert _cell(january, "GV", "applied") == 6
    assert _cell(december, "GV", "applied") == 8
    assert january["opens"] == 3


def test_sign_ups_are_prorated_by_days(api: ExchangeApi) -> None:
    replace_monthly(
        api.db,
        {api.mu.id},
        [date(2026, 11, 1)],
        [MonthlyRow(api.mu.id, date(2026, 11, 1), ALL, "sign_ups", 30)],
        SYNCED,
    )
    api.act_as("mu_member")

    # 16–30 November is half of the month's 30 days.
    office = api.get("2026-11-16", "2026-11-30").json()["offices"][0]

    assert office["signUps"] == 15


def test_process_times_are_day_weighted_and_skip_nulls(api: ExchangeApi) -> None:
    nov, dec = date(2026, 11, 1), date(2026, 12, 1)
    replace_monthly(
        api.db,
        {api.mu.id},
        [nov, dec],
        [
            MonthlyRow(api.mu.id, nov, "GV", "open_to_applied", 10.0),
            MonthlyRow(api.mu.id, dec, "GV", "open_to_applied", 4.0),
            MonthlyRow(api.mu.id, nov, "GTa", "open_to_applied", 8.0),
            MonthlyRow(api.mu.id, dec, "GTa", "open_to_applied", None),
        ],
        SYNCED,
    )
    api.act_as("mu_member")

    # 21 Nov – 31 Dec: 10 days of November, 31 of December.
    office = api.get("2026-11-21", "2026-12-31").json()["offices"][0]

    assert _time(office, "GV", "open_to_applied") == pytest.approx((10 * 10 + 4 * 31) / 41, 0.01)
    assert _time(office, "GTa", "open_to_applied") == pytest.approx(8.0)
    assert _time(office, ALL, "open_to_applied") is None


def test_no_synced_data_gives_zeros_and_null_last_synced(api: ExchangeApi) -> None:
    api.act_as("mu_member")

    body = api.get("2030-01-01", "2030-01-31").json()

    office = body["offices"][0]
    assert all(c["applications"] == 0 for c in office["funnel"])
    assert office["opens"] == 0 and office["signUps"] == 0
    assert body["start"] == "2030-01-01" and body["end"] == "2030-01-31"


def test_last_synced_at_is_reported(api: ExchangeApi) -> None:
    _counts(api, api.mu, date(2026, 12, 7), applied=1)
    api.act_as("mu_member")

    body = api.get("2026-12-01", "2026-12-31").json()

    assert body["lastSyncedAt"] is not None
    assert datetime.fromisoformat(body["lastSyncedAt"]) >= SYNCED


@pytest.mark.parametrize(
    ("start", "end"), [("2026-12-31", "2026-12-01"), ("2025-01-01", "2026-12-31")]
)
def test_bad_ranges_are_422(api: ExchangeApi, start: str, end: str) -> None:
    api.act_as("mu_member")

    assert api.get(start, end).status_code == 422


def test_unallocated_is_403(api: ExchangeApi) -> None:
    person, _ = api.people["mu_member"]
    app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
        person=person, active_memberships=[], acting_membership=None
    )

    assert api.get("2026-12-01", "2026-12-31").status_code == 403


def test_signed_out_is_401(api: ExchangeApi) -> None:
    app.dependency_overrides.pop(get_current_actor, None)

    assert api.get("2026-12-01", "2026-12-31").status_code == 401


def test_a_partial_week_counts_in_full_for_the_days_it_covers(api: ExchangeApi) -> None:
    """Synced on Tue 29 Dec, the week of Mon 28 Dec holds only Monday and Tuesday. A
    range ending that Tuesday must count all of it, not 2/7 of it."""
    tuesday = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)
    replace_counts(
        api.db,
        {api.mu.id},
        [WEEK_28_DEC],
        [CountRow(api.mu.id, WEEK_28_DEC, "GV", "applied", 14, None)],
        tuesday,
    )
    api.act_as("mu_member")

    to_today = api.get("2026-12-01", "2026-12-29").json()["offices"][0]
    to_month_end = api.get("2026-12-01", "2026-12-31").json()["offices"][0]
    monday_only = api.get("2026-12-28", "2026-12-28").json()["offices"][0]

    assert _cell(to_today, "GV", "applied") == 14
    assert _cell(to_month_end, "GV", "applied") == 14
    assert _cell(monday_only, "GV", "applied") == 7


def test_a_partial_month_of_sign_ups_counts_in_full(api: ExchangeApi) -> None:
    """Synced on 10 Dec, December's sign-ups cover 1–10 Dec only."""
    replace_monthly(
        api.db,
        {api.mu.id},
        [date(2026, 12, 1)],
        [MonthlyRow(api.mu.id, date(2026, 12, 1), ALL, "sign_ups", 20)],
        datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
    )
    api.act_as("mu_member")

    office = api.get("2026-12-01", "2026-12-10").json()["offices"][0]

    assert office["signUps"] == 20

"""Tests for "Edit details" on the Members page (spec §2A.5, §3.4; Tech Lead, 2026-12-22).

An LCVP (and anyone above) can fix a mistake in the position, function or dates of a
member or TL in any function of their LC. The rules are the Admin console's Correct
rules (`admin_people.correct_membership`); only the permission check differs. The
Admin console's own tests (`test_admin_people_api.py`) guard the shared code.

The fixture builds a small LC of its own with `test-` names, so the tests pass on an
empty database and on a seeded one alike.
"""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.core.permissions import PRESIDENT_FUNCTION_ONLY
from app.main import app
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, LCType, Position, Term
from app.models.person import Person, PersonStatus
from app.models.privacy import AuditLog
from tests.helpers import api_client_options

START = date(2026, 1, 1)
END = date(2026, 12, 31)


def _lookup[T: (Function, Position)](
    session: Session, model: type[T], *, key: str, **defaults: Any
) -> T:
    """Fetch a seeded lookup row by key (creating it on an empty database)."""
    row = session.execute(select(model).where(model.key == key)).scalar_one_or_none()
    if row is None:
        row = model(key=key, **defaults)
        session.add(row)
    else:
        for field, value in defaults.items():
            setattr(row, field, value)
    session.flush()
    return row


@dataclass
class World:
    lc: LC
    other_lc: LC
    fn_ogv: Function
    fn_bnm: Function
    team_bnm: Team
    team_ogv: Team
    m_lcvp_ogv: Membership
    m_lcp: Membership
    m_lcvp_bnm: Membership
    m_tl_ogv: Membership
    m_bnm_no_team: Membership
    m_bnm_in_team: Membership
    m_ogv_in_tl_team: Membership
    m_other_lc: Membership
    actors: dict[str, CurrentActor]


@pytest.fixture
def world(db_session: Session) -> Generator[tuple[TestClient, World], None, None]:
    term = Term(name="test-details-26", start_date=START, end_date=END)
    lc = LC(name="test-details-lc", type=LCType.LC, active=True)
    other_lc = LC(name="test-details-other", type=LCType.LC, active=True)
    db_session.add_all([term, lc, other_lc])
    db_session.flush()

    fn_ogv = _lookup(db_session, Function, key="ogv", label="oGV", active=True)
    fn_bnm = _lookup(db_session, Function, key="bnm", label="BnM", active=True)
    fn_president = _lookup(db_session, Function, key="president", label="President", active=True)
    positions = {
        key: _lookup(db_session, Position, key=key, label=label, rank=rank, active=True)
        for key, label, rank in [
            ("member", "Member", 1),
            ("team_leader", "Team Leader", 2),
            ("lcvp", "LCVP", 3),
            ("lcp", "LCP", 4),
        ]
    }

    team_bnm = Team(lc_id=lc.id, function_id=fn_bnm.id, term_id=term.id, name="test-BnM A")
    team_ogv = Team(lc_id=lc.id, function_id=fn_ogv.id, term_id=term.id, name="test-oGV A")
    db_session.add_all([team_bnm, team_ogv])
    db_session.flush()

    def member(name: str, where: LC, position: str, function: Function) -> Membership:
        slug = name.lower().replace(" ", "-")
        person = Person(
            full_name=name,
            aiesec_email=f"test-details-{slug}@aiesec.net",
            join_date=START,
            status=PersonStatus.ACTIVE,
        )
        db_session.add(person)
        db_session.flush()
        m = Membership(
            person_id=person.id,
            lc_id=where.id,
            position_id=positions[position].id,
            function_id=function.id,
            term_id=term.id,
            start_date=START,
            end_date=END,
        )
        db_session.add(m)
        db_session.flush()
        return m

    def in_team(m: Membership, team: Team) -> None:
        db_session.add(
            TeamMember(team_id=team.id, membership_id=m.id, start_date=START, end_date=END)
        )
        db_session.flush()

    m_lcvp_ogv = member("Olive Lcvp", lc, "lcvp", fn_ogv)
    m_lcp = member("Pat President", lc, "lcp", fn_president)
    m_lcvp_bnm = member("Bea Lcvp", lc, "lcvp", fn_bnm)
    m_tl_ogv = member("Tom Leader", lc, "team_leader", fn_ogv)
    in_team(m_tl_ogv, team_ogv)
    m_bnm_no_team = member("Nia Noteam", lc, "member", fn_bnm)
    m_bnm_in_team = member("Ian Inteam", lc, "member", fn_bnm)
    in_team(m_bnm_in_team, team_bnm)
    m_ogv_in_tl_team = member("Oli Ogv", lc, "member", fn_ogv)
    in_team(m_ogv_in_tl_team, team_ogv)
    m_other_lc = member("Ola Otherlc", other_lc, "member", fn_bnm)

    def actor(m: Membership) -> CurrentActor:
        person = db_session.get(Person, m.person_id)
        assert person is not None
        return CurrentActor(person=person, active_memberships=[m], acting_membership=m)

    w = World(
        lc=lc,
        other_lc=other_lc,
        fn_ogv=fn_ogv,
        fn_bnm=fn_bnm,
        team_bnm=team_bnm,
        team_ogv=team_ogv,
        m_lcvp_ogv=m_lcvp_ogv,
        m_lcp=m_lcp,
        m_lcvp_bnm=m_lcvp_bnm,
        m_tl_ogv=m_tl_ogv,
        m_bnm_no_team=m_bnm_no_team,
        m_bnm_in_team=m_bnm_in_team,
        m_ogv_in_tl_team=m_ogv_in_tl_team,
        m_other_lc=m_other_lc,
        actors={"lcvp": actor(m_lcvp_ogv), "tl": actor(m_tl_ogv), "lcp": actor(m_lcp)},
    )

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_actor] = lambda: w.actors["lcvp"]
    with TestClient(app, **api_client_options()) as client:
        yield client, w
    app.dependency_overrides.clear()


def _correct_audits(db_session: Session, membership_id: int) -> int:
    return db_session.execute(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.action == "membership.correct", AuditLog.resource_id == membership_id)
    ).scalar_one()


def _snapshot(db_session: Session, m: Membership) -> tuple[object, ...]:
    db_session.refresh(m)
    return (m.position_id, m.function_id, m.start_date, m.end_date)


def test_lcvp_corrects_member_in_another_function(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    m = w.m_bnm_no_team
    resp = client.post(
        f"/api/v1/members/{m.id}/correct",
        json={"positionKey": "team_leader", "endDate": "2027-01-31"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok", resp.json()

    db_session.refresh(m)
    position = db_session.get(Position, m.position_id)
    assert position is not None and position.key == "team_leader"
    assert m.end_date == date(2027, 1, 31)
    assert _correct_audits(db_session, m.id) == 1


def test_lcvp_changes_function_when_no_team_history(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    m = w.m_bnm_no_team
    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"functionKey": "ogv"})
    assert resp.json()["status"] == "ok", resp.json()
    db_session.refresh(m)
    assert m.function_id == w.fn_ogv.id


def test_function_change_with_team_history_is_refused(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    m = w.m_bnm_in_team
    before = _snapshot(db_session, m)
    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"functionKey": "ogv"})
    body = resp.json()
    assert body["status"] == "rejected"
    assert "add them to the other function with Add member" in body["message"]
    assert _snapshot(db_session, m) == before
    assert _correct_audits(db_session, m.id) == 0


def test_person_can_hold_two_functions_at_once(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    """Doing both oGV and BnM work is a second membership (Tech Lead, 2026-12-22)."""
    client, w = world
    person = db_session.get(Person, w.m_bnm_in_team.person_id)
    assert person is not None

    def add(function_key: str) -> dict[str, Any]:
        resp = client.post(
            "/api/v1/members",
            json={
                "email": person.aiesec_email,
                "lcId": w.lc.id,
                "positionKey": "member",
                "functionKey": function_key,
                "startDate": "2026-06-01",
                "endDate": "2026-12-31",
                "confirmedExisting": True,
            },
        )
        result: dict[str, Any] = resp.json()
        return result

    assert add("ogv")["status"] == "created"
    again = add("bnm")
    assert again["status"] == "rejected"
    assert "already holds that function" in again["message"]


@pytest.mark.parametrize("position_key", ["lcvp", "lcp"])
def test_lcvp_cannot_set_a_position_at_or_above_their_own(
    world: tuple[TestClient, World], db_session: Session, position_key: str
) -> None:
    client, w = world
    m = w.m_bnm_no_team
    before = _snapshot(db_session, m)
    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"positionKey": position_key})
    body = resp.json()
    assert body["status"] == "rejected"
    assert "at or above your own" in body["message"]
    assert _snapshot(db_session, m) == before


@pytest.mark.parametrize("target", ["m_lcvp_bnm", "m_lcp", "m_lcvp_ogv", "m_other_lc"])
def test_lcvp_cannot_edit_peers_self_or_other_lcs(
    world: tuple[TestClient, World], db_session: Session, target: str
) -> None:
    client, w = world
    m: Membership = getattr(w, target)
    before = _snapshot(db_session, m)
    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"endDate": "2027-02-28"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"
    if target == "m_other_lc":  # not confirmed to exist (§2A.5)
        assert resp.json()["message"] == "Membership not found."
    assert _snapshot(db_session, m) == before
    assert _correct_audits(db_session, m.id) == 0


def test_team_leader_cannot_edit_details(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    app.dependency_overrides[get_current_actor] = lambda: w.actors["tl"]
    m = w.m_ogv_in_tl_team
    before = _snapshot(db_session, m)

    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"endDate": "2027-02-28"})
    assert resp.json()["status"] == "rejected"
    assert _snapshot(db_session, m) == before

    detail = client.get(f"/api/v1/members/{m.id}").json()
    assert detail["canEditDetails"] is False
    assert detail["editOptions"] == {"positions": [], "functions": []}


def test_detail_offers_only_positions_below_the_actor(world: tuple[TestClient, World]) -> None:
    client, w = world
    detail = client.get(f"/api/v1/members/{w.m_bnm_no_team.id}").json()
    assert detail["canEditDetails"] is True
    assert [p["key"] for p in detail["editOptions"]["positions"]] == ["member", "team_leader"]
    function_keys = {f["key"] for f in detail["editOptions"]["functions"]}
    assert {"bnm", "ogv"} <= function_keys


def test_detail_of_a_peer_offers_no_edit(world: tuple[TestClient, World]) -> None:
    client, w = world
    detail = client.get(f"/api/v1/members/{w.m_lcvp_bnm.id}").json()
    assert detail["canEditDetails"] is False
    assert detail["editOptions"] == {"positions": [], "functions": []}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"endDate": "2026-12-01"}, "ask an admin"),
        ({"startDate": "2027-01-01", "endDate": "2027-06-30"}, "in the future"),
    ],
)
def test_edit_details_cannot_end_or_postpone_a_current_membership(
    world: tuple[TestClient, World],
    db_session: Session,
    changes: dict[str, str],
    message: str,
) -> None:
    """Members page only lists current members: a past end or a future start would
    hide them where the LCVP can't undo it (final review, 2026-12-22). This only holds
    while today is inside the fixture's 2026 dates, as the other tests assume."""
    client, w = world
    m = w.m_bnm_no_team
    before = _snapshot(db_session, m)
    resp = client.post(f"/api/v1/members/{m.id}/correct", json=changes)
    body = resp.json()
    assert body["status"] == "rejected"
    assert message in body["message"]
    assert _snapshot(db_session, m) == before


def test_edit_details_refuses_to_demote_a_team_leader_who_leads_a_team(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    w.team_ogv.leader_membership_id = w.m_tl_ogv.id
    db_session.flush()
    before = _snapshot(db_session, w.m_tl_ogv)
    resp = client.post(f"/api/v1/members/{w.m_tl_ogv.id}/correct", json={"positionKey": "member"})
    body = resp.json()
    assert body["status"] == "rejected"
    assert "leads" in body["message"]
    assert _snapshot(db_session, w.m_tl_ogv) == before


# ---------------------------------------------------------------------------
# Presidents have no function (Tech Lead, 2026-12-24)
# ---------------------------------------------------------------------------


def test_edit_options_never_offer_the_president_function(
    world: tuple[TestClient, World],
) -> None:
    client, w = world
    app.dependency_overrides[get_current_actor] = lambda: w.actors["lcp"]

    detail = client.get(f"/api/v1/members/{w.m_bnm_no_team.id}").json()

    offered = [f["key"] for f in detail["editOptions"]["functions"]]
    assert "bnm" in offered
    assert "president" not in offered


def test_correcting_to_the_president_function_is_refused(
    world: tuple[TestClient, World], db_session: Session
) -> None:
    client, w = world
    app.dependency_overrides[get_current_actor] = lambda: w.actors["lcp"]
    m = w.m_bnm_no_team
    before = _snapshot(db_session, m)

    resp = client.post(f"/api/v1/members/{m.id}/correct", json={"functionKey": "president"})

    assert resp.json() == {"status": "rejected", "message": PRESIDENT_FUNCTION_ONLY}
    assert _snapshot(db_session, m) == before

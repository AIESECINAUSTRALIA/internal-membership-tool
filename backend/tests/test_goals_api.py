"""Goals API (MVP task 3.4, section 11): what you may set goals for, reading a goal
sheet and saving it. The rules themselves are tested in test_goal_setting.py and
test_permissions.py; these tests cover the HTTP layer."""

from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db, get_today
from app.main import app
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, Position
from app.models.person import Person
from app.models.reporting import KpiGoal
from app.repositories.kpi import set_metric_functions
from tests.helpers import (
    api_client_options,
    make_function,
    make_kpi_attribute,
    make_lc,
    make_membership,
    make_person,
    make_team,
    make_term,
)

START = date(2026, 6, 1)
TODAY = date(2026, 12, 20)


def seeded_position(session: Session, key: str) -> Position:
    return session.execute(select(Position).where(Position.key == key)).scalar_one()


@dataclass
class World:
    lc: LC
    ogv: Function
    bnm: Function
    team: Team
    bnm_team: Team
    member: Membership
    peer: Membership
    tl: Membership
    lcvp: Membership
    far_member: Membership


Client = tuple[TestClient, World, Callable[[Membership], None]]


@pytest.fixture
def world(db_session: Session) -> Generator[Client, None, None]:
    lc = make_lc(db_session, name="Test Goals API LC")
    other_lc = make_lc(db_session, name="Test Goals API LC 2")
    ogv = make_function(db_session, key="test_ga_ogv", label="Test GA oGV")
    bnm = make_function(db_session, key="test_ga_bnm", label="Test GA BnM")
    term = make_term(db_session, start=START, end=date(2027, 5, 31))
    team = make_team(db_session, lc=lc, function=ogv, term=term, name="Test GA oGV 1")
    bnm_team = make_team(db_session, lc=lc, function=bnm, term=term, name="Test GA BnM 1")

    def membership(key: str, name: str, at: LC = lc) -> Membership:
        return make_membership(
            db_session,
            person=make_person(db_session, full_name=name, email=f"test_ga_{name}@aiesec.net"),
            lc=at,
            position=seeded_position(db_session, key),
            term=term,
            function=ogv,
            start=START,
        )

    w = World(
        lc=lc,
        ogv=ogv,
        bnm=bnm,
        team=team,
        bnm_team=bnm_team,
        member=membership("member", "member"),
        peer=membership("member", "peer"),
        tl=membership("team_leader", "tl"),
        lcvp=membership("lcvp", "lcvp"),
        far_member=membership("member", "far", other_lc),
    )
    for m in (w.member, w.peer, w.tl):
        db_session.add(TeamMember(membership_id=m.id, team_id=team.id, start_date=START))
    contacts = make_kpi_attribute(
        db_session, key="test_ga_contacts", label="Test GA Contacts", category="Outreach"
    )
    eois = make_kpi_attribute(db_session, key="test_ga_eois", label="Test GA EOIs")
    db_session.flush()
    set_metric_functions(db_session, contacts, [ogv.id, bnm.id])
    set_metric_functions(db_session, eois, [ogv.id, bnm.id], owner_ids=[bnm.id])
    db_session.flush()

    def as_actor(m: Membership) -> None:
        person = db_session.get_one(Person, m.person_id)
        actor = CurrentActor(person=person, active_memberships=[m], acting_membership=m)
        app.dependency_overrides[get_current_actor] = lambda: actor

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_today] = lambda: TODAY
    as_actor(w.lcvp)
    with TestClient(app, **api_client_options()) as client:
        yield client, w, as_actor
    app.dependency_overrides.clear()


def put(client: TestClient, target: dict, *changes: dict) -> dict:  # type: ignore[type-arg]
    response = client.put("/api/v1/goals", json={"target": target, "changes": list(changes)})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def stored(db: Session, **level: int) -> list[tuple[date, float]]:
    stmt = select(KpiGoal.month, KpiGoal.value)
    for column, value in level.items():
        stmt = stmt.where(getattr(KpiGoal, column) == value)
    return [(m, v) for m, v in db.execute(stmt)]


def test_targets_for_tl_is_own_team_only(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    body = client.get("/api/v1/goals/targets").json()
    assert body["functions"] == []
    assert [t["teamId"] for t in body["teams"]] == [w.team.id]


def test_targets_for_lcvp_own_function_and_all_lc_teams(world: Client) -> None:
    client, w, _ = world
    body = client.get("/api/v1/goals/targets").json()
    assert body["functions"] == [{"lcId": w.lc.id, "functionId": w.ogv.id, "label": "Test GA oGV"}]
    assert {w.team.id, w.bnm_team.id} <= {t["teamId"] for t in body["teams"]}


def test_get_function_goals_for_lcvp(world: Client) -> None:
    client, w, _ = world
    params = {
        "level": "function",
        "lcId": w.lc.id,
        "functionId": w.ogv.id,
        "start": "2026-12-01",
        "end": "2027-01-31",
    }
    body = client.get("/api/v1/goals", params=params).json()
    assert body["canEdit"] is True
    assert body["months"] == ["2026-12-01", "2027-01-01"]
    metrics = {m["key"]: m for m in body["metrics"] if m["key"].startswith("test_ga_")}
    assert metrics["test_ga_contacts"]["owned"] is True
    assert metrics["test_ga_contacts"]["category"] == "Outreach"
    assert metrics["test_ga_eois"]["category"] is None
    assert metrics["test_ga_eois"]["owned"] is False
    assert metrics["test_ga_eois"]["ownerLabel"] == "Test GA BnM"


def test_get_goals_default_range_is_current_term(world: Client) -> None:
    client, w, _ = world
    params = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    months = client.get("/api/v1/goals", params=params).json()["months"]
    assert months[0] <= "2026-12-01" <= months[-1]


def test_get_peer_member_goals_is_404(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.peer)
    params = {"level": "member", "lcId": w.lc.id, "membershipId": w.member.id}
    assert client.get("/api/v1/goals", params=params).status_code == 404


def test_get_goals_other_lc_404_for_lc_user(world: Client) -> None:
    client, w, _ = world
    params = {"level": "member", "lcId": w.far_member.lc_id, "membershipId": w.far_member.id}
    assert client.get("/api/v1/goals", params=params).status_code == 404


def test_put_weekly_goal_stored_as_monthly(world: Client, db_session: Session) -> None:
    client, w, _ = world
    target = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    change = {"metric": "test_ga_contacts", "month": "2026-12-01", "value": 10, "per": "week"}
    assert put(client, target, change) == {"status": "ok", "message": None}
    assert stored(db_session, function_id=w.ogv.id) == [(date(2026, 12, 1), 44)]  # 44.29, whole


def test_put_peer_member_goal_rejected(world: Client, db_session: Session) -> None:
    client, w, as_actor = world
    as_actor(w.peer)
    target = {"level": "member", "lcId": w.lc.id, "membershipId": w.member.id}
    change = {"metric": "test_ga_contacts", "month": "2026-12-01", "value": 5}
    assert put(client, target, change)["status"] == "rejected"
    assert stored(db_session, membership_id=w.member.id) == []


def test_put_function_goal_on_non_owned_metric_rejected(world: Client) -> None:
    client, w, _ = world
    target = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    change = {"metric": "test_ga_eois", "month": "2026-12-01", "value": 5}
    result = put(client, target, change)
    assert result["status"] == "rejected"
    assert "Only Test GA BnM" in result["message"]


def test_put_more_than_200_changes_is_422(world: Client) -> None:
    client, w, _ = world
    target = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    change = {"metric": "test_ga_contacts", "month": "2026-12-01", "value": 5}
    response = client.put("/api/v1/goals", json={"target": target, "changes": [change] * 201})
    assert response.status_code == 422


# --- Goals for one week ------------------------------------------------------------


def test_put_and_get_a_week_goal(world: Client) -> None:
    client, w, _ = world
    target = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    week = {"metric": "test_ga_contacts", "week": "2026-12-07", "value": 3}
    response = client.put(
        "/api/v1/goals", json={"target": target, "changes": [], "weekChanges": [week]}
    )
    assert response.json() == {"status": "ok", "message": None}

    params = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    body = client.get("/api/v1/goals", params=params).json()
    assert {"metric": "test_ga_contacts", "week": "2026-12-07", "value": 3} in body["weekGoals"]


def test_put_a_week_goal_not_on_a_monday_is_rejected(world: Client) -> None:
    client, w, _ = world
    target = {"level": "function", "lcId": w.lc.id, "functionId": w.ogv.id}
    week = {"metric": "test_ga_contacts", "week": "2026-12-08", "value": 3}
    response = client.put(
        "/api/v1/goals", json={"target": target, "changes": [], "weekChanges": [week]}
    )
    assert response.json()["status"] == "rejected"
    assert "Monday" in response.json()["message"]

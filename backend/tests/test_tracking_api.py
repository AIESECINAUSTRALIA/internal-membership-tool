"""Tracking API (MVP step 3.1, spec §2A.6): one person's grid and a team's week.

The fixture builds a small LC with `test_` names, so the tests pass on an empty
database and on a seeded one alike. The actor is swapped with `as_actor`, and the
date with `get_today`.
"""

from collections.abc import Callable, Generator
from dataclasses import dataclass
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db, get_today
from app.main import app
from app.models.kpi import KpiRecord
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, LCType, Position, Term
from app.models.person import Person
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
TODAY = date(2026, 12, 20)  # a Sunday
WEEK = date(2026, 12, 14)


def seeded_position(session: Session, key: str) -> Position:
    return session.execute(select(Position).where(Position.key == key)).scalar_one()


@dataclass
class World:
    lc: LC
    team: Team
    other_team: Team
    member: Membership
    joined_midweek: Membership
    left_before: Membership
    peer: Membership
    tl: Membership
    other_tl: Membership
    lcvp: Membership
    other_lcvp: Membership
    far_member: Membership
    mcvp: Membership


Client = tuple[TestClient, World, Callable[[Membership], None]]


@pytest.fixture
def world(db_session: Session) -> Generator[Client, None, None]:
    lc = make_lc(db_session, name="Test Tracking LC")
    other_lc = make_lc(db_session, name="Test Tracking LC 2")
    mc = make_lc(db_session, name="Test Tracking MC", lc_type=LCType.MC)
    ogv = make_function(db_session, key="test_t_ogv", label="Test T oGV")
    bnm = make_function(db_session, key="test_t_bnm", label="Test T BnM")
    term = make_term(db_session, start=START, end=date(2027, 5, 31))
    team = make_team(db_session, lc=lc, function=ogv, term=term, name="Test T Team 1")
    other_team = make_team(db_session, lc=lc, function=ogv, term=term, name="Test T Team 2")

    def membership(key: str, name: str, fn: object = ogv, at: LC = lc) -> Membership:
        return make_membership(
            db_session,
            person=make_person(
                db_session, full_name=f"Test {name}", email=f"test_t_{name}@aiesec.net"
            ),
            lc=at,
            position=seeded_position(db_session, key),
            term=term,
            function=fn,  # type: ignore[arg-type]
            start=START,
        )

    w = World(
        lc=lc,
        team=team,
        other_team=other_team,
        member=membership("member", "member"),
        joined_midweek=membership("member", "joiner"),
        left_before=membership("member", "leaver"),
        peer=membership("member", "peer"),
        tl=membership("team_leader", "tl"),
        other_tl=membership("team_leader", "other_tl"),
        lcvp=membership("lcvp", "lcvp"),
        other_lcvp=membership("lcvp", "other_lcvp", bnm),
        far_member=membership("member", "far", ogv, other_lc),
        mcvp=membership("mcvp", "mcvp", bnm, mc),
    )
    links = [
        (w.member, team, START, None),
        (w.peer, team, START, None),
        (w.tl, team, START, None),
        (w.joined_midweek, team, date(2026, 12, 17), None),
        (w.left_before, team, START, date(2026, 12, 13)),
        (w.other_tl, other_team, START, None),
    ]
    for m, t, start, end in links:
        db_session.add(TeamMember(membership_id=m.id, team_id=t.id, start_date=start, end_date=end))
    make_kpi_attribute(
        db_session,
        key="test_t_contacts",
        label="Test T Contacts",
        function=ogv,
        category="Outreach",
    )
    db_session.flush()

    def as_actor(m: Membership) -> None:
        person = db_session.get_one(Person, m.person_id)
        actor = CurrentActor(person=person, active_memberships=[m], acting_membership=m)
        app.dependency_overrides[get_current_actor] = lambda: actor

    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_today] = lambda: TODAY
    as_actor(w.member)
    with TestClient(app, **api_client_options()) as client:
        yield client, w, as_actor
    app.dependency_overrides.clear()


def put_cells(client: TestClient, m: Membership, value: float | None, week: date = WEEK) -> dict:  # type: ignore[type-arg]
    body = {"changes": [{"week": week.isoformat(), "metric": "test_t_contacts", "value": value}]}
    response = client.put(f"/api/v1/tracking/{m.id}", json=body)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def stored(db: Session, m: Membership) -> list[tuple[float, str]]:
    rows = db.execute(select(KpiRecord).where(KpiRecord.membership_id == m.id)).scalars()
    return [(r.value_number, r.source.value) for r in rows]


# --- One person's grid -------------------------------------------------------------


def test_get_own_grid_returns_metrics_weeks_and_cells(world: Client) -> None:
    client, w, _ = world
    put_cells(client, w.member, 3)

    response = client.get(f"/api/v1/tracking/{w.member.id}", params={"weeks": 6})
    assert response.status_code == 200
    body = response.json()
    assert body["access"] == "self"
    assert [m["key"] for m in body["metrics"]] == ["test_t_contacts"]
    assert body["metrics"][0]["min"] == 0
    # The heading the grid groups it under.
    assert body["metrics"][0]["category"] == "Outreach"
    assert len(body["weeks"]) == 6
    assert body["weeks"][-1] == {
        "start": "2026-12-14",
        "end": "2026-12-20",
        "label": "14–20 Dec 2026",
        "editable": True,
        "lockReason": None,
    }
    assert body["cells"] == [
        {
            "metric": "test_t_contacts",
            "week": "2026-12-14",
            "value": 3,
            "source": "self",
            "locked": False,
        }
    ]


def test_get_other_lc_membership_is_404(world: Client) -> None:
    client, w, _ = world
    assert client.get(f"/api/v1/tracking/{w.far_member.id}").status_code == 404
    assert client.get("/api/v1/tracking/999999999").status_code == 404


def test_put_own_week_then_get_shows_value(world: Client, db_session: Session) -> None:
    client, w, _ = world
    assert put_cells(client, w.member, 0) == {"status": "ok", "message": None}
    assert stored(db_session, w.member) == [(0, "self")]


def test_put_as_member_for_peer_rejected(world: Client, db_session: Session) -> None:
    client, w, _ = world
    result = put_cells(client, w.peer, 2)
    assert result["status"] == "rejected"
    assert stored(db_session, w.peer) == []


def test_put_tl_on_own_team_member_source_leader(world: Client, db_session: Session) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    assert put_cells(client, w.member, 5)["status"] == "ok"
    assert stored(db_session, w.member) == [(5, "leader")]


def test_put_lcvp_on_other_lcvp_rejected(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.lcvp)
    assert put_cells(client, w.other_lcvp, 1)["status"] == "rejected"


def test_put_after_own_deadline_rejected_with_message(world: Client) -> None:
    client, w, _ = world
    october = date(2026, 10, 5)  # week ends 11 Oct: closed after 30 Nov
    result = put_cells(client, w.member, 1, october)
    assert result["status"] == "rejected"
    assert "closed for changes on 30 Nov 2026" in result["message"]


def test_put_more_than_200_changes_is_422(world: Client) -> None:
    client, w, _ = world
    change = {"week": WEEK.isoformat(), "metric": "test_t_contacts", "value": 1}
    response = client.put(f"/api/v1/tracking/{w.member.id}", json={"changes": [change] * 201})
    assert response.status_code == 422


# --- Teams ---------------------------------------------------------------------------


def test_team_list_route_not_shadowed_by_membership_id(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    assert client.get("/api/v1/tracking/teams").status_code == 200


def test_team_list_tl_sees_only_own_team(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    teams = client.get("/api/v1/tracking/teams").json()
    assert [t["teamId"] for t in teams] == [w.team.id]
    assert teams[0]["name"] == "Test T Team 1"
    assert teams[0]["functionLabel"] == "Test T oGV"


def test_team_list_lcvp_sees_lc_teams(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.lcvp)
    ids = {t["teamId"] for t in client.get("/api/v1/tracking/teams").json()}
    assert {w.team.id, w.other_team.id} <= ids


def test_team_list_member_sees_none(world: Client) -> None:
    client, _, _ = world
    assert client.get("/api/v1/tracking/teams").json() == []


def test_team_list_mc_requires_lc_id(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.mcvp)
    assert client.get("/api/v1/tracking/teams").status_code == 422
    ids = {
        t["teamId"] for t in client.get("/api/v1/tracking/teams", params={"lcId": w.lc.id}).json()
    }
    assert ids == {w.team.id, w.other_team.id}


def team_week(client: TestClient, team: Team, week: date = WEEK) -> dict:  # type: ignore[type-arg]
    response = client.get(f"/api/v1/tracking/teams/{team.id}", params={"week": week.isoformat()})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_team_week_rows_include_member_joined_midweek(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    body = team_week(client, w.team)
    ids = [r["membershipId"] for r in body["rows"]]
    assert w.joined_midweek.id in ids
    assert body["week"]["label"] == "14–20 Dec 2026"
    assert [m["key"] for m in body["metrics"]] == ["test_t_contacts"]


def test_team_week_excludes_member_who_left_before_week(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    ids = [r["membershipId"] for r in team_week(client, w.team)["rows"]]
    assert w.left_before.id not in ids
    assert w.left_before.id in [
        r["membershipId"] for r in team_week(client, w.team, date(2026, 12, 7))["rows"]
    ]


def test_team_week_other_team_is_404_for_tl(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    response = client.get(
        f"/api/v1/tracking/teams/{w.other_team.id}", params={"week": WEEK.isoformat()}
    )
    assert response.status_code == 404


def put_team(client: TestClient, team: Team, rows: list[tuple[Membership, float | None]]) -> dict:  # type: ignore[type-arg]
    body = {
        "week": WEEK.isoformat(),
        "rows": [{"membershipId": m.id, "values": {"test_t_contacts": v}} for m, v in rows],
    }
    response = client.put(f"/api/v1/tracking/teams/{team.id}", json=body)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_team_put_tl_own_row_is_self_and_others_leader(world: Client, db_session: Session) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    assert put_team(client, w.team, [(w.tl, 2), (w.member, 4)])["status"] == "ok"
    assert stored(db_session, w.tl) == [(2, "self")]
    assert stored(db_session, w.member) == [(4, "leader")]


def test_team_put_membership_not_in_team_rejected(world: Client, db_session: Session) -> None:
    client, w, as_actor = world
    as_actor(w.lcvp)
    result = put_team(client, w.team, [(w.other_tl, 1)])
    assert result["status"] == "rejected"
    assert result["membershipId"] == w.other_tl.id
    assert stored(db_session, w.other_tl) == []


def test_team_put_one_bad_row_rolls_back_all(world: Client, db_session: Session) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    result = put_team(client, w.team, [(w.member, 4), (w.peer, -1)])
    assert result["status"] == "rejected"
    assert result["membershipId"] == w.peer.id
    assert "Test T Contacts" in result["message"]
    assert stored(db_session, w.member) == []


def test_team_put_more_than_60_rows_is_422(world: Client) -> None:
    client, w, as_actor = world
    as_actor(w.tl)
    row = {"membershipId": w.member.id, "values": {"test_t_contacts": 1}}
    response = client.put(
        f"/api/v1/tracking/teams/{w.team.id}", json={"week": WEEK.isoformat(), "rows": [row] * 61}
    )
    assert response.status_code == 422


# --- Your own memberships, including ones that just ended -------------------------


def test_mine_lists_active_and_recently_ended_own_memberships(
    world: Client, db_session: Session
) -> None:
    """A renewal (oGV Jun–Nov, then oGV Dec–May) leaves the old membership's last weeks
    open until the end of the following month (D3). My tracking lists it so they can
    still be fixed (Tech Lead, 2026-12-29). One that ended long ago isn't listed."""
    client, w, _ = world
    person = db_session.get_one(Person, w.member.person_id)
    term = db_session.get_one(Term, w.member.term_id)
    function = db_session.get_one(Function, w.member.function_id)
    position = seeded_position(db_session, "member")

    def own(start: date, end: date) -> Membership:
        return make_membership(
            db_session,
            person=person,
            lc=w.lc,
            position=position,
            term=term,
            function=function,
            start=start,
            end=end,
        )

    just_ended = own(date(2026, 1, 1), date(2026, 11, 30))  # last week 30 Nov–6 Dec: open
    long_ago = own(date(2025, 6, 1), date(2025, 11, 30))
    db_session.flush()

    response = client.get("/api/v1/tracking/mine")

    assert response.status_code == 200
    rows = {r["membershipId"]: r for r in response.json()}
    assert w.member.id in rows and rows[w.member.id]["ended"] is False
    assert rows[just_ended.id]["ended"] is True
    assert rows[just_ended.id]["endDate"] == "2026-11-30"
    assert long_ago.id not in rows

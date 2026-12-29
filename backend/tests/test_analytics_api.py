"""`/api/v1/analytics/{gva,breakdown,series}`: the Data page's endpoints (MVP step 5).

Sign-in is replaced by test-double actors (as in `test_exchange_api.py`); the LC is
`tests/analytics_builder.py` with a few November 2026 numbers.
"""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.main import app
from app.models.membership import Membership
from app.models.person import Person
from tests.analytics_builder import Builder, build

WEEK = date(2026, 11, 2)
RANGE = {"start": "2026-11-01", "end": "2026-11-30"}


@dataclass
class Api:
    client: TestClient
    b: Builder
    viewers: dict[str, Membership]

    def act_as(self, who: str) -> None:
        membership = self.viewers[who]
        person = self.b.db.get(Person, membership.person_id)
        app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
            person=person,  # type: ignore[arg-type]
            active_memberships=[membership],
            acting_membership=membership,
        )

    def get(self, endpoint: str, **params: Any) -> httpx.Response:
        query = {**RANGE, **{k: v for k, v in params.items() if v is not None}}
        return self.client.get(f"/api/v1/analytics/{endpoint}", params=query)


@pytest.fixture
def api(db_session: Session) -> Generator[Api, None, None]:
    b = build(db_session)
    b.goal(b.ic, 20, function=b.ogv)
    b.goal(b.ic, 10, lc=b.usyd)
    b.record(b.ic, b.m1, 7, WEEK)
    b.record(b.ic, b.m5, 4, WEEK)
    usyd_team_lc_member = b.member("U1", b.usyd, b.ogv)
    viewers = {
        "mc": b.member("Vmc", b.mc, None, position_key="mcvp", rank=8),
        "lcp": b.member("Vlcp", b.mu, None, position_key="lcp", rank=6),
        "lcvp": b.member("Vlcvp", b.mu, b.ogv, position_key="lcvp", rank=5),
        "member": b.m1,
        "usyd_member": usyd_team_lc_member,
    }
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        yield Api(client, b, viewers)
    app.dependency_overrides.clear()


def test_mc_default_is_australia(api: Api) -> None:
    api.act_as("mc")
    body = api.get("gva").json()
    assert body["target"]["level"] == "australia"
    assert body["target"]["label"] == "Australia"
    assert body["path"] == [body["target"]]


def test_lcp_gets_their_lc_and_its_function_groups(api: Api) -> None:
    api.act_as("lcp")
    body = api.get("gva").json()
    assert body["target"] == {
        "level": "lc", "lcId": api.b.mu.id, "functionId": None, "teamId": None,
        "membershipId": None, "label": "Test An MU",
    }  # fmt: skip
    labels = [g["label"] for g in body["productivity"]]
    assert labels == ["Test An oGTa", "Test An oGV"]
    line = next(x for x in body["productivity"][1]["lines"] if x["metricKey"] == "test_an_ic")
    assert line == {
        "metricKey": "test_an_ic", "label": "Test An Initial Contact", "unit": "count",
        "aggregation": "sum", "lowerIsBetter": False, "goal": 20.0, "actual": 11.0,
        "gva": 0.55, "gap": -9.0,
    }  # fmt: skip


def test_lcvp_cannot_open_another_function_or_lc(api: Api) -> None:
    api.act_as("lcvp")
    b = api.b
    assert api.get("gva").json()["target"]["level"] == "function"
    assert api.get("gva", level="function", lcId=b.mu.id, functionId=b.ogta.id).status_code == 403
    assert api.get("gva", level="lc", lcId=b.mu.id).status_code == 403
    assert api.get("gva", level="lc", lcId=b.usyd.id).status_code == 403
    assert api.get("gva", level="australia").status_code == 403


def test_guessed_ids_in_another_lc_are_403_not_404(api: Api) -> None:
    """Review Focus 2: an LC viewer can't tell another LC's ids from made-up ones."""
    api.act_as("lcp")
    usyd_member = api.viewers["usyd_member"].id
    assert api.get("gva", level="member", membershipId=usyd_member).status_code == 403
    assert api.get("gva", level="member", membershipId=999_999_999).status_code == 403
    assert api.get("gva", level="team", teamId=999_999_999).status_code == 403
    api.act_as("mc")
    assert api.get("gva", level="team", teamId=999_999_999).status_code == 404


def test_missing_ids_for_the_level_is_422(api: Api) -> None:
    api.act_as("mc")
    assert api.get("gva", level="team").status_code == 422
    assert api.get("gva", level="function", lcId=api.b.mu.id).status_code == 422
    assert api.get("gva", level="no_team", lcId=1, functionId=1).status_code == 422


@pytest.mark.parametrize(
    ("start", "end"), [("2026-12-31", "2026-12-01"), ("2025-01-01", "2026-12-31")]
)
def test_bad_ranges_are_422(api: Api, start: str, end: str) -> None:
    api.act_as("mc")
    response = api.client.get("/api/v1/analytics/gva", params={"start": start, "end": end})
    assert response.status_code == 422


def test_breakdown_rows_and_drill_targets(api: Api) -> None:
    api.act_as("lcp")
    b = api.b
    body = api.get(
        "breakdown", level="function", lcId=b.mu.id, functionId=b.ogta.id, metric="test_an_ic"
    ).json()
    assert body["level"] == "team"
    assert body["metric"]["metricKey"] == "test_an_ic"
    assert [(r["label"], r["headcount"], r["actual"]) for r in body["rows"]] == [
        ("Test An T1", 0, 0.0),
        ("Test An T2", 2, 0.0),
        ("Not in a team", 1, 4.0),
    ]
    assert body["rows"][0]["target"]["teamId"] == b.t1.id
    assert body["rows"][2]["target"] is None


def test_series_points(api: Api) -> None:
    api.act_as("lcp")
    body = api.get("series", level="lc", lcId=api.b.mu.id, metric="test_an_ic").json()
    assert body["grain"] == "week"
    assert body["points"][0] == {"start": "2026-11-01", "end": "2026-11-01", "actual": 0.0,
                                 "goal": pytest.approx(0.67, abs=0.01)}  # fmt: skip
    assert len(body["points"]) == 6


def test_unknown_metric_is_404(api: Api) -> None:
    api.act_as("lcp")
    assert api.get("series", metric="test_an_nothing").status_code == 404
    assert api.get("breakdown", metric="test_an_nothing").status_code == 404


def test_a_member_and_unallocated_are_403_and_signed_out_401(api: Api) -> None:
    api.act_as("member")
    assert api.get("gva").status_code == 403
    person = api.b.db.get(Person, api.b.m1.person_id)
    app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
        person=person,  # type: ignore[arg-type]
        active_memberships=[],
        acting_membership=None,
    )
    assert api.get("gva").status_code == 403
    app.dependency_overrides.pop(get_current_actor)
    assert api.get("gva").status_code == 401


def test_response_has_no_emails(api: Api) -> None:
    """Member rows carry names (shown, never exported), never AIESEC emails."""
    api.act_as("lcp")
    response = api.get("breakdown", level="team", teamId=api.b.t2.id, metric="test_an_ic")
    assert [r["label"] for r in response.json()["rows"]] == ["Test An M3", "Test An M4"]
    assert "@aiesec.net" not in response.text

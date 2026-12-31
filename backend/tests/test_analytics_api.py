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
from app.models.membership import Membership, Team
from app.models.person import Person
from tests.analytics_builder import Builder, build
from tests.helpers import make_kpi_attribute, make_team

WEEK = date(2026, 11, 2)
RANGE = {"start": "2026-11-01", "end": "2026-11-30"}


@dataclass
class Api:
    client: TestClient
    b: Builder
    viewers: dict[str, Membership]
    tl_team: Team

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
    # An oGV TL in an oGV team of their own, so oGTa's breakdown rows don't change.
    tl = b.member("Vtl", b.mu, b.ogv, position_key="team_leader", rank=3)
    tl_team = make_team(b.db, lc=b.mu, function=b.ogv, term=b.term, name="Test An TL team")
    b.join(tl_team, tl)
    viewers = {
        "mc": b.member("Vmc", b.mc, None, position_key="mcvp", rank=8),
        "lcp": b.member("Vlcp", b.mu, None, position_key="lcp", rank=6),
        "lcvp": b.member("Vlcvp", b.mu, b.ogv, position_key="lcvp", rank=5),
        "member": b.m1,
        "teammate": b.m3,
        "tl": tl,
        "usyd_member": usyd_team_lc_member,
    }
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        yield Api(client, b, viewers, tl_team)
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
        "gva": 0.55, "gap": -9.0, "category": "Test An", "functionKeys": [],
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
    assert api.get("gva").status_code == 403  # no default view: members have no Data page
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


# --- A member's own view (Home, step 7) ----------------------------------------------


def test_member_may_open_own_member_view(api: Api) -> None:
    api.act_as("member")
    response = api.get("gva", level="member", membershipId=api.b.m1.id)
    assert response.status_code == 200
    assert response.json()["target"]["membershipId"] == api.b.m1.id


def test_member_may_not_open_a_teammates_view(api: Api) -> None:
    api.act_as("teammate")
    assert api.get("gva", level="member", membershipId=api.b.m1.id).status_code == 403


def _lc_number(api: Api) -> str:
    """A SONA-style LC number (inactive, so a performance metric), with a value."""
    metric = make_kpi_attribute(api.b.db, key="test_an_revenue", label="Test An Revenue")
    metric.active = False
    api.b.record(metric, api.viewers["lcp"], 5000, WEEK)
    return metric.key


def test_member_view_series_refuses_performance_metric(api: Api) -> None:
    key = _lc_number(api)
    api.act_as("member")
    own = {"level": "member", "membershipId": api.b.m1.id}
    assert api.get("series", metric=key, **own).status_code == 404
    assert api.get("breakdown", metric=key, **own).status_code == 404


def test_team_view_refuses_performance_metric(api: Api) -> None:
    key = _lc_number(api)
    api.act_as("tl")
    team = {"level": "team", "teamId": api.tl_team.id}
    assert api.get("series", metric=key, **team).status_code == 404
    assert api.get("breakdown", metric=key, **team).status_code == 404


def test_member_view_series_allows_tracked_metric(api: Api) -> None:
    api.act_as("member")
    response = api.get("series", metric=api.b.ic.key, level="member", membershipId=api.b.m1.id)
    assert response.status_code == 200


# --- Month-by-month series (Home, step 7) ---------------------------------------------


def test_series_grain_month(api: Api) -> None:
    api.act_as("lcp")
    body = api.get("series", level="lc", lcId=api.b.mu.id, metric="test_an_ic", grain="month")
    assert body.status_code == 200
    assert body.json()["grain"] == "month"
    assert len(body.json()["points"]) == 1


def test_series_unknown_grain_is_422(api: Api) -> None:
    api.act_as("lcp")
    response = api.get("series", level="lc", lcId=api.b.mu.id, metric="test_an_ic", grain="year")
    assert response.status_code == 422


def test_gva_names_the_home_metric(api: Api) -> None:
    api.act_as("lcvp")
    body = api.get("gva").json()
    assert "homeMetricKey" in body


def test_home_chart_endpoint_is_gone(api: Api) -> None:
    """Home reads these endpoints now (step 7); the old `/home/chart` was retired."""
    api.act_as("member")
    assert api.client.get("/api/v1/home/chart").status_code == 404


def test_lines_carry_category_and_function_keys(api: Api) -> None:
    """Home's metric picker groups by category and files EXPA numbers by function."""
    api.act_as("lcp")
    body = api.get("gva").json()
    line = body["productivity"][0]["lines"][0]
    assert line["category"] == "Test An"
    assert line["functionKeys"] == []  # a tracked line sits in its function's group
    assert "homeMetricKey" in body["productivity"][0]


def test_groups_carry_their_chart_group(api: Api) -> None:
    api.act_as("lcp")
    body = api.get("gva").json()
    assert all("chartGroup" in group for group in body["productivity"])
    assert body["productivity"][0]["chartGroup"] is None  # the test functions have none

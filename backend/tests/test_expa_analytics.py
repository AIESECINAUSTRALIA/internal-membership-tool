"""Tests for the EXPA Analytics client (MVP step 4).

The responses are served by `httpx.MockTransport` from fixtures copied from EXPA's
real shape (checked live 2026-12-29, docs/expa-api.md) with made-up numbers.
"""

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.services.expa_analytics import (
    ALL,
    ExpaAnalyticsClient,
    ExpaAnalyticsError,
    StageCount,
)

FIXTURES = Path(__file__).parent / "fixtures" / "expa"
TOKEN = "secret-test-token-123"
URL = "https://analytics.example.org/analyze.json"
WEEK = (date(2026, 12, 14), date(2026, 12, 20))


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def client_serving(handler: Any) -> ExpaAnalyticsClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return ExpaAnalyticsClient(TOKEN, URL, http)


def serve(body: Any, status: int = 200, seen: list[httpx.Request] | None = None) -> Any:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return handler


def find(counts: list[StageCount], product: str, stage: str) -> StageCount:
    return next(c for c in counts if c.product == product and c.stage == stage)


def test_funnel_reads_every_product_and_office() -> None:
    funnel = client_serving(serve(fixture("performance_v3_week"))).funnel(1591, *WEEK)

    assert set(funnel) == {1591, 1496, 656, 2460}
    mu = funnel[1496]
    assert find(mu, "GV", "applied") == StageCount("GV", "applied", 12, 10)
    assert find(mu, "GTa", "applied").applications == 2
    assert find(mu, "GTe", "applied").applications == 1
    # Accepted is EXPA's `o_an_accepted`, not `o_matched` (5 in the fixture).
    assert find(mu, "GV", "accepted").applications == 4
    # Opens are one number for all products, with no unique-people count.
    assert find(mu, ALL, "open") == StageCount(ALL, "open", 7, None)
    # The requested office's own block (the national total) is keyed by its id.
    assert find(funnel[1591], "GV", "applied").applications == 40


def test_funnel_lists_every_product_and_stage_once() -> None:
    mu = client_serving(serve(fixture("performance_v3_week"))).funnel(1591, *WEEK)[1496]

    # 3 products × 8 stages after open, plus the one shared opens number.
    assert len(mu) == 3 * 8 + 1
    assert len({(c.product, c.stage) for c in mu}) == len(mu)


def test_funnel_accepts_an_unwrapped_body() -> None:
    unwrapped = fixture("performance_v3_week")["response"]
    funnel = client_serving(serve(unwrapped)).funnel(1591, *WEEK)

    assert find(funnel[1496], "GV", "applied").applications == 12


def test_a_missing_cell_counts_as_zero() -> None:
    usyd = client_serving(serve(fixture("performance_v3_week"))).funnel(1591, *WEEK)[656]

    assert find(usyd, "GTa", "completed") == StageCount("GTa", "completed", 0, None)


def test_funnel_sends_the_dates_and_office() -> None:
    seen: list[httpx.Request] = []
    client_serving(serve(fixture("performance_v3_week"), seen=seen)).funnel(1591, *WEEK)

    params = seen[0].url.params
    assert params["start_date"] == "2026-12-14"
    assert params["end_date"] == "2026-12-20"
    assert params["performance_v3[office_id]"] == "1591"
    assert params["access_token"] == TOKEN


def test_month_reads_sign_ups_and_times() -> None:
    figures = client_serving(serve(fixture("conversion_v2_month"))).month(
        1496, date(2026, 11, 1), date(2026, 11, 30), product_id=7
    )

    assert figures.sign_ups == 14
    assert figures.times == {
        "open_to_applied": 3.5,
        # EXPA sends 0.0 when nobody reached the step: no data, not "instant".
        "applied_to_accepted": None,
        "accepted_to_approved": 13.5,
    }


@pytest.mark.parametrize(("product_id", "expected"), [(8, ["8"]), (None, [])])
def test_month_sends_programmes_only_when_given(
    product_id: int | None, expected: list[str]
) -> None:
    seen: list[httpx.Request] = []
    client_serving(serve(fixture("conversion_v2_month"), seen=seen)).month(
        1496, date(2026, 11, 1), date(2026, 11, 30), product_id=product_id
    )

    params = seen[0].url.params
    assert params.get_list("programmes[]") == expected
    assert params["conversion_v2[office_id]"] == "1496"
    assert params["conversion_v2[status]"] == "sign_up"
    assert params["conversion_v2[type]"] == "person"


def _connect_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"could not reach {request.url}", request=request)


def _not_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=f"<html>oops {request.url}</html>")


@pytest.mark.parametrize(
    ("handler", "call"),
    [
        (serve({"error": "unauthorised"}, status=401), "funnel"),
        (serve({"error": "boom"}, status=500), "funnel"),
        (_connect_error, "funnel"),
        (_not_json, "funnel"),
        (serve({"response": ["not", "a", "dict"]}), "funnel"),
        (serve({"something": "else"}), "month"),
        (serve({"error": "boom"}, status=500), "month"),
    ],
)
def test_bad_responses_raise_a_safe_error(handler: Any, call: str) -> None:
    client = client_serving(handler)

    with pytest.raises(ExpaAnalyticsError) as raised:
        if call == "funnel":
            client.funnel(1591, *WEEK)
        else:
            client.month(1496, date(2026, 11, 1), date(2026, 11, 30), product_id=None)

    message = str(raised.value)
    assert TOKEN not in message
    assert "access_token" not in message


def test_httpx_logs_no_token(caplog: pytest.LogCaptureFixture) -> None:
    # A real transport would log the request URL (token included) at INFO.
    caplog.set_level(logging.DEBUG)
    http = httpx.Client(transport=httpx.MockTransport(serve(fixture("performance_v3_week"))))
    logging.getLogger("httpx").info("HTTP Request: GET %s", f"{URL}?access_token={TOKEN}")
    ExpaAnalyticsClient(TOKEN, URL, http).funnel(1591, *WEEK)

    assert TOKEN not in caplog.text


@pytest.mark.parametrize(
    "body",
    [
        {"response": {}},
        {"response": {"error": "not allowed for this office"}},
        {"response": {"1496": {"o_applied_7": {"doc_count": 3}}}},  # no national block
    ],
)
def test_a_funnel_answer_without_counts_is_refused(body: Any) -> None:
    """A 200 with nothing we recognise must stop the sync, not store zeros everywhere."""
    with pytest.raises(ExpaAnalyticsError, match="expected"):
        client_serving(serve(body)).funnel(1591, *WEEK)


def test_a_month_answer_without_figures_is_refused() -> None:
    with pytest.raises(ExpaAnalyticsError, match="expected"):
        client_serving(serve({"analytics": {"error": "x"}})).month(
            1496, date(2026, 11, 1), date(2026, 11, 30), product_id=None
        )

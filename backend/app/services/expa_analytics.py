"""A small client for EXPA's Analytics API (MVP step 4).

It makes the two calls the exchange sync needs and turns EXPA's nested JSON into plain
dataclasses, so the rest of the code never has to know EXPA's key names:

- `funnel`: `performance_v3`, the outgoing exchange funnel for a date range. One call on
  MC Australia returns every LC below it.
- `month`: `conversion_v2`, sign-ups and process times for one office.

Everything we know about these calls (key names, quirks, live findings) is in
`docs/expa-api.md`. Read it before changing this file.

**The token is a URL query parameter** (EXPA's choice, not ours). So:
- error messages here never include the URL or an httpx exception's text;
- the `httpx` and `httpcore` loggers are set to WARNING below, because httpx logs every
  request URL at INFO.
"""

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

# httpx logs "HTTP Request: GET <url>" at INFO, and our URL carries the token.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

# EXPA's product codes. 1, 2 and 5 are old products and always 0, so they're left out.
PRODUCTS: dict[int, str] = {7: "GV", 8: "GTa", 9: "GTe"}

# Opens aren't split by product in EXPA (docs/expa-api.md), so they're stored as ALL.
ALL = "ALL"

# Our stage names, in funnel order.
STAGES: tuple[str, ...] = (
    "open",
    "applied",
    "accepted",
    "approved",
    "approval_broken",
    "realised",
    "realisation_broken",
    "finished",
    "completed",
)

# Our stage name → the middle of EXPA's key `o_<name>_<product>`. "Accepted" is EXPA's
# `an_accepted` (what the national sheet uses), not `matched`.
_STAGE_KEYS: dict[str, str] = {
    "applied": "applied",
    "accepted": "an_accepted",
    "approved": "approved",
    "approval_broken": "approval_broken",
    "realised": "realized",
    "realisation_broken": "realization_broken",
    "finished": "finished",
    "completed": "completed",
}

# Opens for all outgoing products. (`open_o_programme_<p>` counts something else.)
_OPENS_KEY = "open_ogx"

# Our process-time names → EXPA's keys in `conversion_v2`, as the national sheet uses
# them ("App→Acc" is EXPA's applied-to-matched time).
PROCESS_MEASURES: tuple[str, ...] = (
    "open_to_applied",
    "applied_to_accepted",
    "accepted_to_approved",
)
_TIME_KEYS: dict[str, str] = {
    "open_to_applied": "sign_up_to_applied_time",
    "applied_to_accepted": "applied_to_matched_time",
    "accepted_to_approved": "matched_to_approved_time",
}


@dataclass(frozen=True)
class StageCount:
    """How many applications reached one stage of one product in the date range.

    `people` is the number of unique people, and is only true for this one call: adding
    two weeks' `people` together would count someone who applied in both twice.
    """

    product: str
    stage: str
    applications: int
    people: int | None


@dataclass(frozen=True)
class MonthFigures:
    """Sign-ups and process times (in days) for one office and date range.

    A time is None when EXPA has no data: it sends 0.0 for that, which isn't "instant".
    """

    sign_ups: int | None
    times: dict[str, float | None]


class ExpaAnalyticsError(Exception):
    """EXPA gave no usable answer. The message is always safe to print or log."""


class ExpaAnalyticsClient:
    """Calls EXPA's Analytics API with one dev token.

    The `http` client is passed in so tests can serve fixtures with
    `httpx.MockTransport`, and so the sync can reuse one connection for every call.
    """

    def __init__(self, token: str, base_url: str, http: httpx.Client) -> None:
        self._token = token
        self._base_url = base_url
        self._http = http

    def funnel(self, office_id: int, start: date, end: date) -> dict[int, list[StageCount]]:
        """Every product's funnel for `office_id` and each office below it.

        Returns {office id: counts}. The requested office's own block (for MC Australia,
        the national total) is keyed by its id too. `end` is inclusive.
        """
        body = self._get(
            {
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "performance_v3[office_id]": office_id,
            }
        )
        # The live API wraps the counts in "response"; the 2024 guide didn't. Accept both.
        data = body.get("response", body)
        if not isinstance(data, dict):
            raise ExpaAnalyticsError("EXPA's funnel answer was not in the expected shape.")
        # Every real answer has the opens and applications keys (docs/expa-api.md, P1). A 200
        # without them (an error object, an empty body, renamed keys) must stop the sync:
        # read as "nothing happened", it would overwrite every LC's numbers with zeros.
        if not _looks_like_a_funnel(data):
            raise ExpaAnalyticsError(
                "EXPA's funnel answer didn't have the expected counts; nothing was saved. "
                "Check docs/expa-api.md in case EXPA changed its format."
            )

        offices = {office_id: _stage_counts(data)}
        for key, block in data.items():
            # Keys made only of digits are the offices below this one.
            if key.isdigit() and isinstance(block, dict):
                offices[int(key)] = _stage_counts(block)
        return offices

    def month(
        self, office_id: int, start: date, end: date, *, product_id: int | None
    ) -> MonthFigures:
        """Sign-ups and process times for one office. `product_id` None = all products."""
        params: dict[str, Any] = {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "conversion_v2[office_id]": office_id,
            "conversion_v2[status]": "sign_up",
            "conversion_v2[type]": "person",
        }
        if product_id is not None:
            params["programmes[]"] = product_id
        analytics = self._get(params).get("analytics")
        if not isinstance(analytics, dict):
            raise ExpaAnalyticsError("EXPA's process-time answer had no 'analytics' block.")

        # Same reason as in `funnel`: no recognisable figure means a broken answer.
        if "sign_up_count" not in analytics and not any(
            k in analytics for k in _TIME_KEYS.values()
        ):
            raise ExpaAnalyticsError(
                "EXPA's process-time answer didn't have the expected figures; nothing was saved."
            )
        sign_ups = _number(_dig(analytics, "sign_up_count", "applicants", "value"))
        times: dict[str, float | None] = {}
        for measure, key in _TIME_KEYS.items():
            value = _number(analytics.get(key))
            times[measure] = float(value) if value else None
        return MonthFigures(sign_ups=int(sign_ups) if sign_ups is not None else None, times=times)

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        """One call, returning the JSON object. Never lets the URL into an error."""
        try:
            response = self._http.get(
                self._base_url, params={"access_token": self._token, **params}
            )
        except httpx.HTTPError as exc:
            # Not str(exc): httpx puts the URL, and so the token, in its messages.
            raise ExpaAnalyticsError(
                f"Could not reach EXPA's Analytics API ({type(exc).__name__})."
            ) from None
        if response.status_code != 200:
            hint = " Check the token." if response.status_code in (401, 403) else ""
            raise ExpaAnalyticsError(
                f"EXPA's Analytics API answered HTTP {response.status_code}.{hint}"
            )
        try:
            body = response.json()
        except ValueError:
            raise ExpaAnalyticsError("EXPA's Analytics API did not answer with JSON.") from None
        if not isinstance(body, dict):
            raise ExpaAnalyticsError("EXPA's Analytics API answer was not a JSON object.")
        return body


def _looks_like_a_funnel(block: dict[str, Any]) -> bool:
    """True if the block has the opens key or any product's applications key."""
    keys = [_OPENS_KEY, *(f"o_applied_{product_id}" for product_id in PRODUCTS)]
    return any(isinstance(block.get(key), dict) for key in keys)


def _stage_counts(block: dict[str, Any]) -> list[StageCount]:
    """One office's counts: the shared opens, then every product's stages."""
    counts = [StageCount(ALL, "open", _applications(block.get(_OPENS_KEY)), None)]
    for product_id, product in PRODUCTS.items():
        for stage, key in _STAGE_KEYS.items():
            cell = block.get(f"o_{key}_{product_id}")
            people = _number(_dig(cell, "applicants", "value"))
            counts.append(
                StageCount(
                    product,
                    stage,
                    _applications(cell),
                    int(people) if people is not None else None,
                )
            )
    return counts


def _applications(cell: Any) -> int:
    """A cell's `doc_count`; a missing cell means nobody reached that stage."""
    value = _number(_dig(cell, "doc_count"))
    return int(value) if value is not None else 0


def _dig(value: Any, *keys: str) -> Any:
    """value[k1][k2]…, or None as soon as a level is missing or isn't a dict."""
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _number(value: Any) -> int | float | None:
    """A JSON number, or None (bool is excluded: it's an int in Python)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value

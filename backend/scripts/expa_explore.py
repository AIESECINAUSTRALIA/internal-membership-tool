"""Explore what EXPA can give the membership tool. Read-only, prints counts only.

This is a throwaway exploration script for the MVP (docs/mvp-definition.md, part 3).
It answers four questions against EXPA production:

1. Does the token work, and whose access does it carry?
2. Which offices sit under MC Australia, and what are their office ids?
3. What exchange numbers does the Analytics API return for a date range?
4. Is member-position data reachable (totals only, no names)?

It never prints names, emails or any per-person row, and never prints the token.

How to run (from the repo root):

    # 1. Put your EXPA dev token in .env (never commit it, never paste it in a chat):
    #    EXPA_ACCESS_TOKEN=...
    #    The client id and secret are for sign-in only; this script needs a dev token.
    #    It sees what the token's owner sees in EXPA: step 1 below prints which
    #    offices that is. An LC-level token will only show that LC.
    # 2. Run:
    make expa-explore
    # or with a date range:
    docker compose run --rm backend uv run python scripts/expa_explore.py \
        --start 2026-07-01 --end 2026-12-07
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from typing import Any

import httpx

GRAPHQL_URL = os.environ.get("EXPA_GRAPHQL_URL", "https://gis-api.aiesec.org/graphql")

# Not formally documented by EXPA: copied from the request EXPA's own analytics page
# makes (guide deck 03, steps 2-4). If this fails, open expa.aiesec.org/analytics with
# the browser's Network tab, find `analyze.json`, and set EXPA_ANALYTICS_URL to match.
ANALYTICS_URL = os.environ.get(
    "EXPA_ANALYTICS_URL",
    "https://analytics.api.aiesec.org/v2/applications/analyze.json",
)

# From "List of Office IDs.xlsx" in the EXPA dev guides (2024). The script checks them live.
MC_AUSTRALIA_ID = 1591
MELBOURNE_UNI_ID = 1496

# Outgoing products and funnel stages, as named in the analytics response (deck 03).
PRODUCTS = {7: "GV", 8: "GTa", 9: "GTe"}
STAGES = ["applied", "an_accepted", "approved", "realized", "finished", "completed"]


def graphql(client: httpx.Client, token: str, query: str, variables: dict[str, Any]) -> Any:
    response = client.post(
        GRAPHQL_URL,
        json={"query": query, "variables": variables},
        headers={"Authorization": token},
    )
    response.raise_for_status()
    body = response.json()
    if body.get("errors"):
        messages = [error.get("message") for error in body["errors"]]
        raise RuntimeError(f"GraphQL errors: {messages}")
    return body["data"]


def check_token(client: httpx.Client, token: str) -> None:
    print("\n== 1. Token check ==")
    query = """
    query {
      currentPerson {
        id
        current_offices { id name tag }
      }
    }
    """
    data = graphql(client, token, query, {})
    person = data["currentPerson"]
    offices = [f"{o['name']} ({o['tag']}, id {o['id']})" for o in person["current_offices"] or []]
    print(f"Token belongs to EXPA person id {person['id']}")
    print(f"Their current offices: {', '.join(offices) or 'none'}")
    print("The token can read what that person can read (an MC account = all of Australia).")


def list_offices(client: httpx.Client, token: str) -> dict[str, str]:
    print("\n== 2. Offices under MC Australia ==")
    query = """
    query($id: ID!) {
      committee(id: $id) {
        id
        name
        tag
        suboffices { id name tag }
      }
    }
    """
    data = graphql(client, token, query, {"id": str(MC_AUSTRALIA_ID)})
    mc = data["committee"]
    print(f"{mc['name']} ({mc['tag']}, id {mc['id']})")

    names = {str(mc["id"]): mc["name"]}
    for office in sorted(mc["suboffices"] or [], key=lambda o: o["name"]):
        names[str(office["id"])] = office["name"]
        marker = "  <- demo LC" if int(office["id"]) == MELBOURNE_UNI_ID else ""
        print(f"  {office['id']:>6}  {office['name']} ({office['tag']}){marker}")
    return names


def count(node: Any) -> tuple[int, int | None]:
    """(applications, unique people) from one analytics bucket, or (0, None)."""
    if not isinstance(node, dict):
        return 0, None
    applicants = node.get("applicants")
    people = applicants.get("value") if isinstance(applicants, dict) else None
    return int(node.get("doc_count", 0)), (int(people) if people is not None else None)


def print_funnel(title: str, bucket: dict[str, Any]) -> None:
    print(f"\n{title}")
    print(f"  {'stage':<14}" + "".join(f"{name:>14}" for name in PRODUCTS.values()))
    for stage in STAGES:
        cells = []
        for product_id in PRODUCTS:
            apps, people = count(bucket.get(f"o_{stage}_{product_id}"))
            cells.append(f"{apps} ({people if people is not None else '-'})")
        print(f"  {stage:<14}" + "".join(f"{cell:>14}" for cell in cells))
    opens = [str(bucket.get(f"open_o_programme_{p}", {}).get("doc_count", 0)) for p in PRODUCTS]
    print(f"  {'opens':<14}" + "".join(f"{value:>14}" for value in opens))


def exchange_numbers(
    client: httpx.Client, token: str, names: dict[str, str], start: date, end: date
) -> None:
    print(f"\n== 3. Analytics API: outgoing exchange, {start} to {end} ==")
    print("Cells are: applications (unique people).")
    response = client.get(
        ANALYTICS_URL,
        params={
            "access_token": token,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "performance_v3[office_id]": MC_AUSTRALIA_ID,
        },
    )
    if response.status_code != 200:
        # Don't print the URL: it contains the token as a query parameter.
        print(f"Analytics request failed with HTTP {response.status_code}.")
        print("Check EXPA_ANALYTICS_URL against the browser's analyze.json request.")
        return

    body = response.json()
    # The live API wraps the counts as {"response": {...}, "cached_at", "is_cached_response"}.
    # The 2024 guide (deck 03) shows them unwrapped, so accept both.
    data = body.get("response", body) if isinstance(body, dict) else {}
    print_funnel("MC Australia total", data)

    sub_ids = [key for key in data if key.isdigit()]
    print(f"\nSub-offices in the response: {len(sub_ids)}")
    if str(MELBOURNE_UNI_ID) in data:
        print_funnel(
            f"{names.get(str(MELBOURNE_UNI_ID), 'Melbourne Uni')}", data[str(MELBOURNE_UNI_ID)]
        )

    print("\nApproved, all outgoing products, per LC:")
    for office_id in sorted(sub_ids, key=lambda i: names.get(i, i)):
        approved = sum(count(data[office_id].get(f"o_approved_{p}"))[0] for p in PRODUCTS)
        print(f"  {names.get(office_id, '(unknown id ' + office_id + ')'):<45}{approved:>6}")

    other_keys = sorted(k for k in data if not k.isdigit() and not k.startswith(("o_", "i_")))
    print(f"\nOther top-level keys returned: {', '.join(other_keys)}")


def member_position_totals(client: httpx.Client, token: str) -> None:
    print("\n== 4. Member positions (totals only, no names) ==")
    query = """
    query($office: Int) {
      memberPositions(filters: { office_id: $office }, pagination: { per_page: 1 }) {
        paging { total_items }
      }
    }
    """
    for office_id, label in [
        (MC_AUSTRALIA_ID, "MC Australia"),
        (MELBOURNE_UNI_ID, "Melbourne Uni"),
    ]:
        try:
            data = graphql(client, token, query, {"office": office_id})
            total = data["memberPositions"]["paging"]["total_items"]
            print(f"  {label:<15} {total} member positions on record")
        except (httpx.HTTPError, RuntimeError) as error:
            print(f"  {label:<15} not readable: {error}")
    print("If these are non-zero, EXPA could later feed real memberships (post-demo idea).")


def analytics(client: httpx.Client, token: str, params: dict[str, Any]) -> dict[str, Any] | None:
    """One Analytics API call, unwrapped. None (with the status printed) if it failed.

    Never prints the URL or the exception text: the token is a query parameter.
    """
    response = client.get(ANALYTICS_URL, params={"access_token": token, **params})
    if response.status_code != 200:
        print(f"  HTTP {response.status_code}")
        return None
    body = response.json()
    data = body.get("response", body) if isinstance(body, dict) else None
    return data if isinstance(data, dict) else None


def sync_probe(client: httpx.Client, token: str, today: date) -> None:
    """Questions the EXPA sync (MVP step 4) needs answered. Counts and key names only."""
    monday = today - timedelta(days=today.weekday())
    week_b = (monday - timedelta(days=7), monday - timedelta(days=1))
    week_a = (week_b[0] - timedelta(days=7), week_b[0] - timedelta(days=1))
    eight_weeks = (monday - timedelta(days=56), monday - timedelta(days=1))

    def national(start: date, end: date) -> dict[str, Any] | None:
        return analytics(
            client,
            token,
            {
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "performance_v3[office_id]": MC_AUSTRALIA_ID,
            },
        )

    print(f"\n== A. Keys and national counts, {eight_weeks[0]} to {eight_weeks[1]} ==")
    data = national(*eight_weeks)
    if data is not None:
        top = {k: v for k, v in data.items() if not k.isdigit()}
        for key in sorted(top):
            value = top[key]
            if isinstance(value, dict):
                apps, people = count(value)
                extra = sorted(k for k in value if k not in ("doc_count", "applicants"))
                print(
                    f"  {key:<40} doc_count={apps:<6} applicants="
                    f"{people if people is not None else '-':<6} other keys={extra}"
                )
            else:
                print(f"  {key:<40} ({type(value).__name__})")
        mu = data.get(str(MELBOURNE_UNI_ID))
        if isinstance(mu, dict):
            missing = sorted(set(top) - set(mu))
            print(f"\n  MU block has {len(mu)} keys; national keys missing from it: {missing}")

    print("\n== B. Is end_date inclusive? (national o_applied_7 and opens) ==")
    totals = {}
    for label, (start, end) in (
        ("week A", week_a),
        ("week B", week_b),
        ("A+B as one call", (week_a[0], week_b[1])),
    ):
        data = national(start, end)
        if data is None:
            continue
        applied = count(data.get("o_applied_7"))[0]
        opens = {p: count(data.get(f"open_o_programme_{p}"))[0] for p in PRODUCTS}
        totals[label] = applied
        print(f"  {label:<16} {start}..{end}  o_applied_7={applied}  opens by product={opens}")
    if len(totals) == 3:
        same = totals["week A"] + totals["week B"] == totals["A+B as one call"]
        print(f"  Two weeks add up to the 14-day call: {same}")

    month_end = today.replace(day=1) - timedelta(days=1)
    month_start = month_end.replace(day=1)
    print(f"\n== C. conversion_v2 for MU, {month_start} to {month_end} ==")
    for product_id, product in PRODUCTS.items():
        data = analytics(
            client,
            token,
            {
                "start_date": month_start.isoformat(),
                "end_date": month_end.isoformat(),
                "conversion_v2[office_id]": MELBOURNE_UNI_ID,
                "conversion_v2[status]": "sign_up",
                "conversion_v2[type]": "person",
                "programmes[]": product_id,
            },
        )
        if data is None:
            print(f"  {product}: no data")
            continue
        print(f"  {product}: top-level keys {sorted(data)}")
        inner = data.get("analytics")
        if isinstance(inner, dict):
            for key in sorted(inner):
                value = inner[key]
                shown = (
                    value
                    if isinstance(value, (int, float)) or value is None
                    else (
                        f"<{type(value).__name__} keys={sorted(value)[:8]}>"
                        if isinstance(value, dict)
                        else f"<{type(value).__name__}>"
                    )
                )
                print(f"    analytics.{key} = {shown}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--sync-probe",
        action="store_true",
        help="Only answer the EXPA sync's questions (MVP step 4), counts and keys only",
    )
    parser.add_argument(
        "--start", type=date.fromisoformat, default=date.today() - timedelta(days=180)
    )
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    token = os.environ.get("EXPA_ACCESS_TOKEN", "").strip()
    if not token:
        print("EXPA_ACCESS_TOKEN is not set. See the instructions at the top of this file.")
        return 1

    with httpx.Client(timeout=30) as client:
        if args.sync_probe:
            try:
                sync_probe(client, token, args.end)
            except (httpx.HTTPError, ValueError) as error:
                # The exception's own text can hold the URL, and so the token.
                print(f"EXPA call failed: {type(error).__name__}")
                return 1
            return 0
        try:
            check_token(client, token)
        except (httpx.HTTPError, RuntimeError) as error:
            print(f"The token was rejected or EXPA is unreachable: {error}")
            return 1

        # Office names only label the analytics output, so carry on without them.
        try:
            names = list_offices(client, token)
        except (httpx.HTTPError, RuntimeError) as error:
            print(f"Could not list offices: {error}")
            names = {}
        exchange_numbers(client, token, names, args.start, args.end)
        member_position_totals(client, token)
    return 0


if __name__ == "__main__":
    sys.exit(main())

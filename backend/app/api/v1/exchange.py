"""Exchange numbers from EXPA (MVP step 4, docs/exchange-data.md).

- `GET /api/v1/exchange/summary?start=&end=` reads what `make expa-sync` stored
  (applications, opens, sign-ups, process times). It never calls EXPA itself.
- `GET /api/v1/exchange/people?start=&end=` gives unique people per stage. Those can't be
  added up from stored weeks, so it **asks EXPA live** for exactly this range, and keeps
  the answer for an hour (`app/services/exchange_people.py`). If EXPA can't answer it is
  a 503; the summary keeps working.

Who sees what comes from the viewer's acting membership, never from the request (there
is no LC parameter to widen it):
- someone in the MC sees Australia (first) and every LC with an EXPA office id;
- anyone else sees their own LC only.
These are LC totals with no personal data, so every allocated member may see theirs.
"""

from collections.abc import Generator
from datetime import date

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentActor, get_current_actor, get_db
from app.config import get_settings
from app.models.org import LC, LCType
from app.repositories import exchange as repo
from app.schemas.exchange import (
    ExchangeOfficeOut,
    ExchangePeopleOfficeOut,
    ExchangePeopleOut,
    ExchangeSummaryOut,
    FunnelCellOut,
    PeopleCellOut,
    ProcessTimeOut,
)
from app.services.exchange_people import PeopleCache, people_by_office
from app.services.expa_analytics import PRODUCTS, STAGES, ExpaAnalyticsClient, ExpaAnalyticsError

router = APIRouter(prefix="/exchange", tags=["exchange"])

# A year (plus a leap day): longer ranges are what reports are for, not this view.
MAX_RANGE_DAYS = 366


def _visible_lcs(db: Session, actor: CurrentActor) -> list[LC]:
    acting = actor.acting_membership
    if acting is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You have not been allocated yet, please contact someone in your EB or MC",
        )
    own = db.get(LC, acting.lc_id)
    if own is None or own.type != LCType.MC:
        return [own] if own is not None else []
    lcs = db.execute(
        select(LC).where(LC.type == LCType.LC, LC.expa_office_id.is_not(None)).order_by(LC.name)
    ).scalars()
    return [own, *lcs]


def _check_range(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(status_code=422, detail="The range ends before it starts.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail="Pick a range of at most a year.")


@router.get("/summary", response_model=ExchangeSummaryOut)
def get_exchange_summary(
    start: date = Query(description="First day, YYYY-MM-DD"),
    end: date = Query(description="Last day (inclusive), YYYY-MM-DD"),
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
) -> ExchangeSummaryOut:
    """The synced EXPA numbers for `[start, end]`, scoped to the viewer."""
    _check_range(start, end)

    lcs = _visible_lcs(db, actor)
    offices = [
        ExchangeOfficeOut(
            lcId=office.lc.id,
            name=office.lc.name,
            shortCode=office.lc.short_code,
            isAustralia=office.lc.type == LCType.MC,
            opens=office.opens,
            signUps=office.sign_ups,
            funnel=[
                FunnelCellOut(product=product, stage=stage, applications=applications)
                for (product, stage), applications in office.funnel.items()
            ],
            processTimes=[
                ProcessTimeOut(product=product, measure=measure, days=days)
                for (product, measure), days in office.process_times.items()
            ],
        )
        for office in repo.summary(db, lcs, start, end)
    ]
    return ExchangeSummaryOut(
        start=start, end=end, lastSyncedAt=repo.last_synced_at(db), offices=offices
    )


# --- Unique people, asked live --------------------------------------------------------

# One cache for the API process (see app/services/exchange_people.py).
people_cache = PeopleCache()


def get_expa_client() -> Generator[ExpaAnalyticsClient | None, None, None]:
    """An EXPA client for this request, or None if no token is configured.

    A dependency so tests can serve EXPA from fixtures instead.
    """
    settings = get_settings()
    token = settings.expa_access_token.get_secret_value().strip()
    if not token:
        yield None
        return
    with httpx.Client(timeout=15) as http:
        yield ExpaAnalyticsClient(token, settings.expa_analytics_url, http)


def _unavailable(reason: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=f"Unique people aren't available right now: {reason}",
    )


@router.get("/people", response_model=ExchangePeopleOut)
def get_exchange_people(
    start: date = Query(description="First day, YYYY-MM-DD"),
    end: date = Query(description="Last day (inclusive), YYYY-MM-DD"),
    actor: CurrentActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
    client: ExpaAnalyticsClient | None = Depends(get_expa_client),
) -> ExchangePeopleOut:
    """Unique people per product and stage for exactly `[start, end]`, scoped to the viewer."""
    _check_range(start, end)
    # Everything needed from the database, as plain values, before EXPA is asked (below).
    offices = [
        (lc.id, lc.name, lc.short_code, lc.type == LCType.MC, lc.expa_office_id)
        for lc in _visible_lcs(db, actor)
    ]
    national = db.execute(
        select(LC.expa_office_id).where(LC.type == LCType.MC, LC.expa_office_id.is_not(None))
    ).scalar_one_or_none()
    # End the read-only transaction now: EXPA can take seconds to answer, and holding a
    # database connection meanwhile would leave the rest of the app waiting for one.
    db.commit()

    cached = people_cache.get(start, end)
    if cached is None:
        if client is None:
            raise _unavailable("EXPA_ACCESS_TOKEN isn't set on the server.")
        if national is None:
            raise _unavailable("the MC has no EXPA office id.")
        try:
            answer = people_by_office(client, national, start, end)
        except ExpaAnalyticsError as error:
            # The message is safe by design: never the token or the URL.
            raise _unavailable(str(error)) from None
        fetched_at = people_cache.put(start, end, answer)
    else:
        fetched_at, answer = cached

    cells = [
        (product, stage) for product in PRODUCTS.values() for stage in STAGES if stage != "open"
    ]
    return ExchangePeopleOut(
        start=start,
        end=end,
        fetchedAt=fetched_at,
        offices=[
            ExchangePeopleOfficeOut(
                lcId=lc_id,
                name=name,
                shortCode=short_code,
                isAustralia=is_mc,
                people=[
                    PeopleCellOut(
                        product=product,
                        stage=stage,
                        # An LC EXPA left out had nobody at any stage.
                        people=answer.get(office_id or -1, {}).get((product, stage), 0),
                    )
                    for product, stage in cells
                ],
            )
            for lc_id, name, short_code, is_mc, office_id in offices
        ],
    )

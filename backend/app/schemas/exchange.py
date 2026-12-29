"""Pydantic schemas for the exchange summary (MVP step 4). Field names are camelCase,
matching the frontend's types. Counts and days only: no personal data."""

from datetime import date, datetime

from pydantic import BaseModel


class FunnelCellOut(BaseModel):
    """Applications of one product that reached one stage in the range."""

    product: str  # GV, GTa or GTe
    stage: str  # applied, accepted, approved, approval_broken, realised, ...
    applications: int


class ProcessTimeOut(BaseModel):
    """Average days for one step. `product` ALL is EXPA's all-products figure (what an
    oGX function reads). `days` is None when EXPA had no data in the range."""

    product: str
    measure: str  # open_to_applied, applied_to_accepted, accepted_to_approved
    days: float | None


class ExchangeOfficeOut(BaseModel):
    """One LC's numbers, or Australia's (`isAustralia`: EXPA's national total, which
    includes closed offices, so it can be a little more than the LCs added up)."""

    lcId: int
    name: str
    shortCode: str | None
    isAustralia: bool
    opens: int
    signUps: int
    funnel: list[FunnelCellOut]
    processTimes: list[ProcessTimeOut]


class ExchangeSummaryOut(BaseModel):
    start: date
    end: date
    # When EXPA numbers were last synced (`make expa-sync`); None if never.
    lastSyncedAt: datetime | None
    offices: list[ExchangeOfficeOut]


class PeopleCellOut(BaseModel):
    """Unique people of one product who reached one stage in the range (counted by EXPA
    for exactly this range, so each person once)."""

    product: str
    stage: str
    people: int


class ExchangePeopleOfficeOut(BaseModel):
    lcId: int
    name: str
    shortCode: str | None
    isAustralia: bool
    people: list[PeopleCellOut]


class ExchangePeopleOut(BaseModel):
    start: date
    end: date
    # When EXPA was asked (answers are reused for up to an hour).
    fetchedAt: datetime
    offices: list[ExchangePeopleOfficeOut]

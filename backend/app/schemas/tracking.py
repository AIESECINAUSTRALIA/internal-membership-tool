"""Pydantic schemas for Tracking (spec §2A.6, MVP step 3), matching the tracking types
in frontend/src/api/types.ts. Field names are camelCase, as the frontend uses them."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Access = Literal["self", "leader"]
Source = Literal["self", "leader", "import", "system"]


class MetricOut(BaseModel):
    key: str
    label: str
    unit: str | None
    description: str | None
    aggregation: Literal["sum", "average", "latest"]
    # The heading the grid groups it under; None = no heading.
    category: str | None = None
    # The metric's own limits (None = no limit), so the grid can check a cell as it's
    # typed. The server checks them again on save.
    min: float | None
    max: float | None


class WeekOut(BaseModel):
    start: date  # the Monday
    end: date  # the Sunday
    label: str  # e.g. "14–20 Dec 2026"
    editable: bool
    # Why it can't be changed: not_started, outside_membership, closed, no_permission.
    lockReason: str | None = None  # noqa: N815 - JSON field name


class CellOut(BaseModel):
    metric: str
    week: date
    value: float
    source: Source
    # True when the value came from an import or SONA: shown, never changed here.
    locked: bool


class WeeklyGoalOut(BaseModel):
    metric: str
    week: date
    value: float


class TrackingGridOut(BaseModel):
    membershipId: int
    access: Access
    metrics: list[MetricOut]
    weeks: list[WeekOut]
    # Only cells with a value. A missing cell is a blank: "not reported".
    cells: list[CellOut]
    weeklyGoals: list[WeeklyGoalOut]


class CellChangeIn(BaseModel):
    week: date
    metric: str
    # None clears the cell (removes the number).
    value: float | None


class SaveTrackingIn(BaseModel):
    changes: list[CellChangeIn] = Field(max_length=200)


class MyTrackingMembershipOut(BaseModel):
    """One of your own memberships offered in My tracking (active, or ended recently)."""

    membershipId: int
    positionLabel: str
    functionLabel: str | None
    lcName: str
    startDate: date
    endDate: date | None
    isPrimary: bool
    # Ended, but its last weeks can still be changed (D3).
    ended: bool


class TrackableTeamOut(BaseModel):
    teamId: int
    name: str
    functionLabel: str
    lcShortCode: str | None


class TeamRowOut(BaseModel):
    membershipId: int
    name: str
    positionLabel: str
    access: Access
    editable: bool
    # metric key -> value; a missing key is a blank.
    cells: dict[str, float]
    lockedMetrics: list[str]


class TeamWeekOut(BaseModel):
    teamId: int
    teamName: str
    week: WeekOut
    metrics: list[MetricOut]
    rows: list[TeamRowOut]


class TeamRowIn(BaseModel):
    membershipId: int
    # metric key -> value; None clears the cell.
    values: dict[str, float | None]


class SaveTeamWeekIn(BaseModel):
    week: date
    rows: list[TeamRowIn] = Field(max_length=60)


class TeamSaveResult(BaseModel):
    status: Literal["ok", "rejected"]
    message: str | None = None
    # The row that was refused, so the table can point at it. Nothing was saved.
    membershipId: int | None = None

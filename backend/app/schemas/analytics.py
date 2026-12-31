"""JSON shapes of the Data page's endpoints (`app/api/v1/analytics.py`, docs/data-page.md).

Field names are camelCase, like the other schemas the frontend reads. Numbers are None
("–" on the page) when there is nothing to show: no goal, no data, or a GvA that can't
be worked out (a goal of 0 or below).
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class TargetOut(BaseModel):
    """A view (or a breakdown row you can open): its level, ids and name."""

    level: Literal["australia", "lc", "function", "team", "no_team", "member"]
    lcId: int | None
    functionId: int | None
    teamId: int | None
    membershipId: int | None
    label: str


class LineOut(BaseModel):
    """One metric's goal vs actual. `gva` is a ratio (1.3 = 130%)."""

    metricKey: str
    label: str
    unit: str | None
    aggregation: str
    lowerIsBetter: bool
    goal: float | None
    actual: float | None
    gva: float | None
    gap: float | None
    # The catalog heading (Outreach, Exchange, Process times…), for Home's metric picker.
    category: str | None
    # EXPA and SONA lines: the view's functions that use the number. Empty for tracked
    # lines, which already sit in their function's group.
    functionKeys: list[str]


class ChartGroupOut(BaseModel):
    key: str
    # True for Marketing: it may join either sales funnel (Exchange or Partnerships).
    joinsAny: bool


class GroupOut(BaseModel):
    """One function's productivity table; `score` is the Productivity Score (a ratio)."""

    functionId: int
    functionKey: str
    label: str
    score: float | None
    lines: list[LineOut]
    # The metric Home's chart opens on when this function is picked, or None.
    homeMetricKey: str | None
    # Which metrics may share a chart with this function's (docs/data-page.md), or None.
    chartGroup: ChartGroupOut | None


class ConversionOut(BaseModel):
    product: str
    fromStage: str
    toStage: str
    rate: float | None


class GvaReportOut(BaseModel):
    start: date
    end: date
    target: TargetOut
    # The breadcrumb, outermost first, ending with `target`; only levels the viewer may open.
    path: list[TargetOut]
    productivity: list[GroupOut]
    performance: list[LineOut]
    conversions: list[ConversionOut]
    # When EXPA numbers were last synced; None if never.
    lastSyncedAt: datetime | None
    # The metric Home's chart opens on (step 7): the view's function default, or None.
    homeMetricKey: str | None


class BreakdownRowOut(BaseModel):
    # None for a row that can't be opened ("Not in a team").
    target: TargetOut | None
    label: str
    headcount: int
    goal: float | None
    actual: float | None
    gva: float | None
    gap: float | None


class BreakdownOut(BaseModel):
    # The level of the rows: one below the view's.
    level: Literal["lc", "function", "team", "member", "none"]
    metric: LineOut
    rows: list[BreakdownRowOut]


class PointOut(BaseModel):
    start: date
    end: date
    actual: float | None
    goal: float | None


class SeriesOut(BaseModel):
    grain: Literal["week", "month"]
    points: list[PointOut]

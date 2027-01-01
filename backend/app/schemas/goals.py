"""Pydantic schemas for goal setting (MVP task 3.4, section 11), matching the goal
types in frontend/src/api/types.ts. Field names are camelCase."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Level = Literal["function", "team", "member"]


class GoalTargetIn(BaseModel):
    """Whose goal. `lcId` plus the one id for the level."""

    level: Level
    lcId: int
    functionId: int | None = None
    teamId: int | None = None
    membershipId: int | None = None


class GoalFunctionTarget(BaseModel):
    lcId: int
    functionId: int
    label: str


class GoalTeamTarget(BaseModel):
    teamId: int
    lcId: int
    label: str


class GoalTargetsOut(BaseModel):
    """What the signed-in person may set goals for. People are picked with the Track
    someone search instead, so they aren't listed here."""

    functions: list[GoalFunctionTarget]
    teams: list[GoalTeamTarget]


class GoalMetricOut(BaseModel):
    key: str
    label: str
    unit: str | None
    aggregation: Literal["sum", "average", "latest"]
    # The heading the goal editor groups it under; None = no heading.
    category: str | None = None
    min: float | None
    max: float | None
    # False when the target is a function that doesn't own this number: only the
    # owner's function goal counts (section 11, "Owned numbers").
    owned: bool
    ownerLabel: str | None


class GoalCellOut(BaseModel):
    metric: str
    month: date
    value: float


class GoalWeekCellOut(BaseModel):
    metric: str
    week: date  # the Monday
    value: float


class GoalSheetOut(BaseModel):
    level: Level
    metrics: list[GoalMetricOut]
    months: list[date]
    goals: list[GoalCellOut]
    # Goals set for one specific week, for weeks whose Monday is in `months`.
    weekGoals: list[GoalWeekCellOut] = []
    canEdit: bool


class GoalChangeIn(BaseModel):
    metric: str
    month: date
    # None or 0 removes the goal.
    value: float | None
    # "week": the value is per week and is stored per month (count metrics only).
    per: Literal["month", "week"] = "month"


class WeekGoalChangeIn(BaseModel):
    metric: str
    week: date  # the Monday
    # None removes the week's own goal (back to the month's); 0 means "no goal this week".
    value: float | None


class SaveGoalsIn(BaseModel):
    target: GoalTargetIn
    changes: list[GoalChangeIn] = Field(max_length=200)
    # Optional, so a client that only sends monthly changes keeps working.
    weekChanges: list[WeekGoalChangeIn] = Field(default=[], max_length=200)

"""KPI goals (MVP task 1.4, docs/data-model.md "kpi_goal").

`kpi_goal` is the "G" in goal vs actual: one goal per level (LC, function, team or
member), metric and month (MVP doc, section 11). Weeks have no table: they run
Monday to Sunday and are calculated in `app/core/weeks.py`.
"""

from datetime import date

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KpiGoal(Base):
    """A goal for one metric in one month, at one level (MVP doc, section 11).

    The level is set by which optional column is filled in:

    - none of `function_id`, `team_id`, `membership_id`: an **LC** goal (from MC's
      goal sheet, `make import-goals`);
    - exactly one of them: a **function**, **team** or **member** goal (set in the
      app by a VP or TL for people below them).

    `month` is always the 1st of the month. Goals are stored per month even when
    entered per week; a range that covers part of a month is prorated by days when
    goals are compared with actuals (task 5.1), not here.

    One goal per level, metric and month. The unique constraint uses NULLS NOT
    DISTINCT: without it, Postgres treats NULLs as all different, and two LC-level
    goals for the same metric and month would both be allowed.

    Checks a foreign key can't make (the metric is a KPI the function can use, a
    team or member belongs to `lc_id`) are in
    `app/repositories/reporting.py::set_goal`, the write path.
    """

    __tablename__ = "kpi_goal"
    __table_args__ = (
        UniqueConstraint(
            "lc_id",
            "function_id",
            "team_id",
            "membership_id",
            "attribute_id",
            "month",
            name="uq_kpi_goal_level_metric_month",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "num_nonnulls(function_id, team_id, membership_id) <= 1",
            name="ck_kpi_goal_one_level",
        ),
        CheckConstraint("EXTRACT(day FROM month) = 1", name="ck_kpi_goal_first_of_month"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lc_id: Mapped[int] = mapped_column(ForeignKey("lc.id"))
    function_id: Mapped[int | None] = mapped_column(ForeignKey("function.id"), nullable=True)
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"), nullable=True)
    membership_id: Mapped[int | None] = mapped_column(ForeignKey("membership.id"), nullable=True)
    attribute_id: Mapped[int] = mapped_column(ForeignKey("attribute.id"))
    month: Mapped[date] = mapped_column(Date)
    # No sign CHECK on purpose: NPS goals can be negative.
    value: Mapped[float] = mapped_column(Numeric(12, 2, asdecimal=False))

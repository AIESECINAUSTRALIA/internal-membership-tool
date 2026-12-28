"""kpi_week_goal

Adds `kpi_week_goal`: goals set for one specific week, at function, team or member
level (Tech Lead, 2026-12-29). A row replaces the month's spread-out figure for that
week only; `kpi_goal` and everything that reads it are unchanged. Add-only, so the
previous release keeps working (it never reads the table).

See `app/models/reporting.py::KpiWeekGoal` for the rules.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK_COLUMNS = ("function_id", "team_id", "membership_id", "attribute_id")


def upgrade() -> None:
    op.create_table(
        "kpi_week_goal",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lc_id", sa.Integer(), sa.ForeignKey("lc.id"), nullable=False),
        sa.Column("function_id", sa.Integer(), sa.ForeignKey("function.id"), nullable=True),
        sa.Column("team_id", sa.Integer(), sa.ForeignKey("team.id"), nullable=True),
        sa.Column("membership_id", sa.Integer(), sa.ForeignKey("membership.id"), nullable=True),
        sa.Column("attribute_id", sa.Integer(), sa.ForeignKey("attribute.id"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint(
            "lc_id",
            "function_id",
            "team_id",
            "membership_id",
            "attribute_id",
            "week_start",
            name="uq_kpi_week_goal_level_metric_week",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(
            "num_nonnulls(function_id, team_id, membership_id) = 1",
            name="ck_kpi_week_goal_one_level",
        ),
        sa.CheckConstraint("EXTRACT(isodow FROM week_start) = 1", name="ck_kpi_week_goal_monday"),
    )
    for column in FK_COLUMNS:
        op.create_index(f"ix_kpi_week_goal_{column}", "kpi_week_goal", [column])


def downgrade() -> None:
    op.drop_table("kpi_week_goal")

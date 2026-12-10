"""goals_lc_codes

MVP tasks 1.4 and 1.5. All add-only: the previous release ignores the new table and
columns.

- **`kpi_goal`**: one goal per level (LC, function, team or member), metric and
  month (MVP doc, section 11). The unique constraint is NULLS NOT DISTINCT
  (Postgres 15+), so two LC-level goals for the same metric and month are refused.
- **`lc.expa_office_id`** and **`lc.short_code`**: optional and unique. Short codes
  are uppercase (`ck_lc_short_code_upper`). The demo seed fills them in.

There is no week table: weeks run Monday to Sunday and are calculated
(`app/core/weeks.py`, Tech Lead decision 2026-12-10). An earlier draft of this
migration, never committed, held a month-bound `reporting_week` calendar.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kpi_goal",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lc_id", sa.Integer(), nullable=False),
        sa.Column("function_id", sa.Integer(), nullable=True),
        sa.Column("team_id", sa.Integer(), nullable=True),
        sa.Column("membership_id", sa.Integer(), nullable=True),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("value", sa.Numeric(12, 2), nullable=False),
        sa.ForeignKeyConstraint(["lc_id"], ["lc.id"]),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.ForeignKeyConstraint(["membership_id"], ["membership.id"]),
        sa.ForeignKeyConstraint(["attribute_id"], ["attribute.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "lc_id",
            "function_id",
            "team_id",
            "membership_id",
            "attribute_id",
            "month",
            name="uq_kpi_goal_level_metric_month",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint(
            "num_nonnulls(function_id, team_id, membership_id) <= 1",
            name="ck_kpi_goal_one_level",
        ),
        sa.CheckConstraint("EXTRACT(day FROM month) = 1", name="ck_kpi_goal_first_of_month"),
    )

    op.add_column("lc", sa.Column("expa_office_id", sa.Integer(), nullable=True))
    op.add_column("lc", sa.Column("short_code", sa.String(length=10), nullable=True))
    op.create_unique_constraint("uq_lc_expa_office_id", "lc", ["expa_office_id"])
    op.create_unique_constraint("uq_lc_short_code", "lc", ["short_code"])
    op.create_check_constraint("ck_lc_short_code_upper", "lc", "short_code = upper(short_code)")


def downgrade() -> None:
    op.drop_constraint("ck_lc_short_code_upper", "lc", type_="check")
    op.drop_constraint("uq_lc_short_code", "lc", type_="unique")
    op.drop_constraint("uq_lc_expa_office_id", "lc", type_="unique")
    op.drop_column("lc", "short_code")
    op.drop_column("lc", "expa_office_id")
    op.drop_table("kpi_goal")

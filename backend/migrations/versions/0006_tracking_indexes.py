"""tracking_indexes

MVP step 3 (tracking and goal setting). Add-only, so the previous release keeps
working:

- **`uq_kpi_record_tracked_week`**: at most one `kpi_record` row per membership,
  metric and week for numbers entered in Tracking (`source` self or leader, 7-day
  periods). Imports, SONA (`system`) and event-based rows of other lengths are left
  out, so they keep their own grain.
- **Indexes on `kpi_goal`'s foreign keys** (`function_id`, `team_id`,
  `membership_id`, `attribute_id`), for the goal sheets and for deleting a team or
  membership. `lc_id` already leads the unique constraint.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-28 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Copied, not imported: a migration must not change when the model does later.
TRACKED_WEEK_ROWS = "source IN ('SELF', 'LEADER') AND period_end = period_start + 6"
GOAL_FK_COLUMNS = ("function_id", "team_id", "membership_id", "attribute_id")


def upgrade() -> None:
    op.create_index(
        "uq_kpi_record_tracked_week",
        "kpi_record",
        ["membership_id", "attribute_id", "period_start", "period_end"],
        unique=True,
        postgresql_where=sa.text(TRACKED_WEEK_ROWS),
    )
    for column in GOAL_FK_COLUMNS:
        op.create_index(f"ix_kpi_goal_{column}", "kpi_goal", [column])


def downgrade() -> None:
    for column in GOAL_FK_COLUMNS:
        op.drop_index(f"ix_kpi_goal_{column}", table_name="kpi_goal")
    op.drop_index("uq_kpi_record_tracked_week", table_name="kpi_record")

"""metric_lower_is_better

`attribute.lower_is_better`: true for metrics where a smaller number is better, the
EXPA process times and the broken approval / realisation counts (MVP step 5,
docs/data-page.md). The Data page flips the "on track" label for them and leaves them out
of the Productivity Score.

Add-only: a new column with a default, which the previous release ignores. The seed is
insert-only, so the data step flags the metrics an existing database already has.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-29 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Every product's process times and broken counts (keys from app/seeds/seed_metrics.py).
FLAG_LOWER_IS_BETTER = (
    "UPDATE attribute SET lower_is_better = true "
    "WHERE key ~ '^expa_(ogv|ogta|ogte|ogx)_(pt_|approval_broken$|realisation_broken$)'"
)


def upgrade() -> None:
    op.add_column(
        "attribute",
        sa.Column("lower_is_better", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute(FLAG_LOWER_IS_BETTER)


def downgrade() -> None:
    op.drop_column("attribute", "lower_is_better")

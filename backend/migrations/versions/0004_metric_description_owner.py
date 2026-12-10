"""metric_description_owner

MVP task 1.6. Two add-only columns (the previous release ignores both):

- **`attribute.description`**: "what counts" for a metric, shown to whoever records
  it (e.g. what an exchange chat is). Optional.
- **`function_metric.owner`**: true on the links of the role that owns a number
  several functions see (marketing owns EOIs; oGX or oGV own OPENs onward). Only the
  owners' goals count. The rule is on the `FunctionMetric` model. Existing links get
  false: no metric has an owner until the catalog seed sets one.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("attribute", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "function_metric",
        sa.Column("owner", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("function_metric", "owner")
    op.drop_column("attribute", "description")

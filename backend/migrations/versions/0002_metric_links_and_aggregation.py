"""metric_links_and_aggregation

MVP task 1.2. Two additions, both add-only (the previous release ignores them):

- **`function_metric`**: which functions use a KPI, so one metric can belong to
  several functions (e.g. every marketing naming variant). The rule for using it is
  on the `FunctionMetric` model and in `app/repositories/kpi.py::metric_available_to`.
  No cascades: deleting a linked function or KPI fails rather than dropping links.
- **`attribute.aggregation`**: how a KPI's values combine in rollups, `SUM`,
  `AVERAGE` or `LATEST` (stored by name, like the other enums). Existing rows get
  `SUM`, which is what every rollup did before.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "function_metric",
        sa.Column("function_id", sa.Integer(), nullable=False),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.ForeignKeyConstraint(["attribute_id"], ["attribute.id"]),
        sa.PrimaryKeyConstraint("function_id", "attribute_id"),
    )
    op.create_index("ix_function_metric_attribute_id", "function_metric", ["attribute_id"])

    op.add_column(
        "attribute",
        sa.Column(
            "aggregation",
            sa.Enum(
                "SUM",
                "AVERAGE",
                "LATEST",
                name="metricaggregation",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            server_default="SUM",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("attribute", "aggregation")
    op.drop_index("ix_function_metric_attribute_id", table_name="function_metric")
    op.drop_table("function_metric")

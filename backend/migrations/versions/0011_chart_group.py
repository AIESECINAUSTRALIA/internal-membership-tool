"""chart_group

Which functions' metrics may share one chart (Home and the Data page, the Metrics field;
docs/data-page.md). Exchange and Partnerships are separate sales funnels; Marketing may
join either. Functions with no group compare only within themselves (Tech Lead,
2026-12-31).

Add-only: a new lookup table and a nullable column, which the previous release ignores.
The groups and each function's group are filled here, like the other lookups (migrations
can't import app code, so `seed_lookups.py` repeats them and `tests/test_chart_group.py`
checks the copies agree).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-31 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# key, label, joins_any
GROUPS = [
    ("exchange", "Exchange", False),
    ("partnerships", "Partnerships", False),
    ("marketing", "Marketing", True),
]
# function key -> group key
MEMBERS = {
    "ogx": "exchange",
    "ogv": "exchange",
    "ogta": "exchange",
    "ogte": "exchange",
    "bd": "partnerships",
    "er": "partnerships",
    "ewa": "partnerships",
    "bnm": "marketing",
    "mac": "marketing",
    "mkt": "marketing",
    "events": "marketing",
    "pm": "marketing",
    "dm": "marketing",
}


def upgrade() -> None:
    chart_group = op.create_table(
        "chart_group",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(), nullable=False, unique=True),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("joins_any", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.bulk_insert(
        chart_group,
        [{"key": key, "label": label, "joins_any": joins} for key, label, joins in GROUPS],
    )
    op.add_column(
        "function",
        sa.Column("chart_group_id", sa.Integer(), sa.ForeignKey("chart_group.id"), nullable=True),
    )
    for function_key, group_key in MEMBERS.items():
        op.execute(
            sa.text(
                "UPDATE function SET chart_group_id = "
                "(SELECT id FROM chart_group WHERE key = :group) WHERE key = :function"
            ).bindparams(group=group_key, function=function_key)
        )


def downgrade() -> None:
    op.drop_column("function", "chart_group_id")
    op.drop_table("chart_group")

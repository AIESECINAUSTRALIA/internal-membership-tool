"""expa_exchange

EXPA's exchange numbers, split by product (MVP step 4, docs/expa-api.md).

**New tables** `expa_count` (weekly funnel counts per LC and product) and `expa_monthly`
(sign-ups and process times per LC and month). Counts and days only, no personal data.
Add-only: the previous release never reads them. See `app/models/exchange.py`.

**Data step: re-link the exchange metrics.** Until now oGX and oGV both saw (and owned)
the GV numbers. EXPA splits its funnel by product, so now:
- `expa_ogv_*` stages and process times belong to oGV only;
- oGX gets its own `expa_ogx_*` numbers (all products combined), and oGTa and oGTe get
  theirs. The seed adds those new metrics (`make seed`): it is insert-only, so it can't
  remove the old oGX links itself, which is why that happens here;
- opens (`expa_ogv_open`) and EOIs (`expa_eoi`) are one number for all products, so every
  exchange function is linked to them; every exchange function owns opens.
- `expa_ogv_open` is relabelled "Opens", and the oGV process times get an "oGV " prefix,
  but only where they still have the seed's old label (an admin's label is kept).

Each statement only touches databases that have those functions and metrics, so a fresh
database (seeded after this migration) is unaffected. A function goal oGX had already
set on a GV-only number stays stored but no longer counts: oGX can't use that metric
any more. The downgrade doesn't put the old links back.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Copied from app/seeds/seed_metrics.py on 2026-12-29, not imported: a migration must
# not change when the seed does later.
_GV_ONLY = ", ".join(
    f"'expa_ogv_{suffix}'"
    for suffix in (
        "applied",
        "accepted",
        "approved",
        "approval_broken",
        "realised",
        "realisation_broken",
        "finished",
        "completed",
        "pt_open_app",
        "pt_app_acc",
        "pt_acc_apd",
    )
)

# Plain SQL so a test can run the same statements (tests/test_seed_metrics.py).
RELINK_EXCHANGE: list[str] = [
    # oGX no longer sees the GV-only numbers: it has its own combined ones.
    f"""
    DELETE FROM function_metric
    WHERE function_id IN (SELECT id FROM function WHERE key = 'ogx')
      AND attribute_id IN (SELECT id FROM attribute WHERE key IN ({_GV_ONLY}))
    """,
    # Opens: every exchange function sees and owns them.
    """
    INSERT INTO function_metric (function_id, attribute_id, owner)
    SELECT f.id, a.id, true
    FROM function f CROSS JOIN attribute a
    WHERE f.key IN ('ogx', 'ogv', 'ogta', 'ogte') AND a.key = 'expa_ogv_open'
    ON CONFLICT (function_id, attribute_id) DO UPDATE SET owner = true
    """,
    # EOIs: every exchange function sees them; marketing still owns them.
    """
    INSERT INTO function_metric (function_id, attribute_id, owner)
    SELECT f.id, a.id, false
    FROM function f CROSS JOIN attribute a
    WHERE f.key IN ('ogx', 'ogv', 'ogta', 'ogte') AND a.key = 'expa_eoi'
    ON CONFLICT (function_id, attribute_id) DO NOTHING
    """,
    """
    UPDATE attribute
    SET label = 'Opens',
        description = 'All products: EXPA doesn''t split opens by product. '
                      || 'From EXPA, synced automatically. Not typed in.'
    WHERE key = 'expa_ogv_open' AND label = 'oGV Opens'
    """,
    # Each product now has its own process times, so the oGV ones name their product
    # (only where the seed's old label is still there).
    """
    UPDATE attribute SET label = 'oGV ' || label
    WHERE key IN ('expa_ogv_pt_open_app', 'expa_ogv_pt_app_acc', 'expa_ogv_pt_acc_apd')
      AND label IN ('Process Time Open→App', 'Process Time App→Acc', 'Process Time Acc→Apd')
    """,
]


# Copied from app/models/exchange.py on 2026-12-29 (same reason as above).
_PRODUCTS = "('GV', 'GTa', 'GTe', 'ALL')"
_STAGES = (
    "('open', 'applied', 'accepted', 'approved', 'approval_broken', 'realised', "
    "'realisation_broken', 'finished', 'completed')"
)
_MEASURES = "('sign_ups', 'open_to_applied', 'applied_to_accepted', 'accepted_to_approved')"


def upgrade() -> None:
    op.create_table(
        "expa_count",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lc_id", sa.Integer(), sa.ForeignKey("lc.id"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("product", sa.String(3), nullable=False),
        sa.Column("stage", sa.String(20), nullable=False),
        sa.Column("applications", sa.Integer(), nullable=False),
        sa.Column("people", sa.Integer(), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "lc_id", "week_start", "product", "stage", name="uq_expa_count_lc_week_product_stage"
        ),
        sa.CheckConstraint("EXTRACT(isodow FROM week_start) = 1", name="ck_expa_count_monday"),
        sa.CheckConstraint(f"product IN {_PRODUCTS}", name="ck_expa_count_product"),
        sa.CheckConstraint(f"stage IN {_STAGES}", name="ck_expa_count_stage"),
        sa.CheckConstraint(
            "applications >= 0 AND (people IS NULL OR people >= 0)",
            name="ck_expa_count_not_negative",
        ),
    )
    op.create_index("ix_expa_count_week_start", "expa_count", ["week_start"])

    op.create_table(
        "expa_monthly",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lc_id", sa.Integer(), sa.ForeignKey("lc.id"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("product", sa.String(3), nullable=False),
        sa.Column("measure", sa.String(30), nullable=False),
        sa.Column("value", sa.Numeric(10, 2), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "lc_id", "month", "product", "measure", name="uq_expa_monthly_lc_month_product_measure"
        ),
        sa.CheckConstraint("EXTRACT(day FROM month) = 1", name="ck_expa_monthly_first_of_month"),
        sa.CheckConstraint(f"product IN {_PRODUCTS}", name="ck_expa_monthly_product"),
        sa.CheckConstraint(f"measure IN {_MEASURES}", name="ck_expa_monthly_measure"),
    )

    for statement in RELINK_EXCHANGE:
        op.execute(statement)


def downgrade() -> None:
    # The re-link is a data change and isn't reversed (see the docstring).
    op.drop_table("expa_monthly")
    op.drop_index("ix_expa_count_week_start", table_name="expa_count")
    op.drop_table("expa_count")

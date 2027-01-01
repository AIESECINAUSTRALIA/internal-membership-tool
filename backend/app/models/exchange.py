"""EXPA's exchange numbers, copied in by `make expa-sync` (MVP step 4).

Two tables that mirror what EXPA's Analytics API gives (docs/expa-api.md), holding
**counts and days only**: no person, no application. Which of these cells a metric such
as `expa_ogx_approved` reads is decided in one place,
`app/repositories/exchange.py::EXPA_METRIC_SOURCES`.

They are a copy, not a cache: a sync replaces a week's (or month's) rows for every LC it
covers, so a number EXPA corrects later is corrected here on the next sync. `synced_at`
says when each row last came from EXPA. The MC's row holds EXPA's national total.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Copied into the CHECK constraints below and in migration 0009. "ALL" is for numbers
# EXPA doesn't split by product (opens, sign-ups) and for all-products process times.
PRODUCT_VALUES = "('GV', 'GTa', 'GTe', 'ALL')"
STAGE_VALUES = (
    "('open', 'applied', 'accepted', 'approved', 'approval_broken', 'realised', "
    "'realisation_broken', 'finished', 'completed')"
)
MEASURE_VALUES = "('sign_ups', 'open_to_applied', 'applied_to_accepted', 'accepted_to_approved')"


class ExpaCount(Base):
    """How many applications of one product reached one stage, in one LC and week.

    - `week_start` is the week's Monday; one EXPA call per Monday–Sunday week.
    - `applications` is EXPA's `doc_count`. `people` is unique people **in that week
      only**: adding weeks' `people` together counts someone twice, so reports sum
      `applications`. Opens have no `people`.
    - Product `ALL` is only used for opens (EXPA has no per-product opens).
    """

    __tablename__ = "expa_count"
    __table_args__ = (
        UniqueConstraint(
            "lc_id", "week_start", "product", "stage", name="uq_expa_count_lc_week_product_stage"
        ),
        CheckConstraint("EXTRACT(isodow FROM week_start) = 1", name="ck_expa_count_monday"),
        CheckConstraint(f"product IN {PRODUCT_VALUES}", name="ck_expa_count_product"),
        CheckConstraint(f"stage IN {STAGE_VALUES}", name="ck_expa_count_stage"),
        CheckConstraint(
            "applications >= 0 AND (people IS NULL OR people >= 0)",
            name="ck_expa_count_not_negative",
        ),
        Index("ix_expa_count_week_start", "week_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lc_id: Mapped[int] = mapped_column(ForeignKey("lc.id"))
    week_start: Mapped[date] = mapped_column(Date)
    product: Mapped[str] = mapped_column(String(3))
    stage: Mapped[str] = mapped_column(String(20))
    applications: Mapped[int] = mapped_column(Integer)
    people: Mapped[int | None] = mapped_column(Integer, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ExpaMonthly(Base):
    """A monthly EXPA figure for one LC: sign-ups, or a process time in days.

    - `month` is the 1st of the month.
    - `sign_ups` (the EOIs) are only stored with product `ALL`: a person signs up to
      AIESEC, not to a product. Process times are stored per product and for `ALL`.
    - `value` NULL means EXPA had no data (it sends 0.0 for "nobody reached this step").
    """

    __tablename__ = "expa_monthly"
    __table_args__ = (
        UniqueConstraint(
            "lc_id", "month", "product", "measure", name="uq_expa_monthly_lc_month_product_measure"
        ),
        CheckConstraint("EXTRACT(day FROM month) = 1", name="ck_expa_monthly_first_of_month"),
        CheckConstraint(f"product IN {PRODUCT_VALUES}", name="ck_expa_monthly_product"),
        CheckConstraint(f"measure IN {MEASURE_VALUES}", name="ck_expa_monthly_measure"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lc_id: Mapped[int] = mapped_column(ForeignKey("lc.id"))
    month: Mapped[date] = mapped_column(Date)
    product: Mapped[str] = mapped_column(String(3))
    measure: Mapped[str] = mapped_column(String(30))
    value: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

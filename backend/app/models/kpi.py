"""KPI / productivity records (spec §4.3).

KPIs are catalogued in `attribute` (`applies_to = 'kpi'`, spec §4.2) like any
other attribute, but a KPI's *values* live in their own time-series table
here rather than in `attribute_value` — a KPI is recorded once per member per
reporting period, not once ever, so it doesn't fit `attribute_value`'s
one-row-per-entity shape.

**Grain rule**: one `kpi_record` row per member (`membership_id`) per KPI
(`attribute_id`) per reporting period (`period_start`/`period_end`), or per
discrete event for functions that track events instead of periods. Never
store a pre-summed total — every LC/function/team/date-range rollup is a
rollup computed at query time (sum, average or latest, per the KPI's
`aggregation`) (see
`app/repositories/kpi.py::rollup_by_function`). This rule is not a DB
constraint (a function might legitimately log more than one event-based
record in the same window) — it's enforced by convention and by
`app/repositories/kpi.py::record_kpi` being the only write path.
"""

import enum
from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Which rows the Tracking index covers: a person's or leader's numbers for one
# Monday-to-Sunday week. The enum is stored by name, hence the capitals.
TRACKED_WEEK_ROWS = "source IN ('SELF', 'LEADER') AND period_end = period_start + 6"


class KpiSource(enum.StrEnum):
    """Where a `kpi_record` came from — structural to how the record was
    produced, so a constrained column rather than an admin-editable lookup."""

    SELF = "self"
    LEADER = "leader"
    IMPORT = "import"
    SYSTEM = "system"


class KpiRecord(Base):
    __tablename__ = "kpi_record"
    __table_args__ = (
        # spec §10: the index dashboards/reports need for a date-range rollup
        # of one KPI, scoped to a member (and, transitively via membership, an
        # LC/function/team).
        Index(
            "ix_kpi_record_attribute_membership_period",
            "attribute_id",
            "membership_id",
            "period_start",
        ),
        # One row per membership, metric and week for numbers entered in Tracking
        # (MVP step 3, docs/design/tracking-and-goals.md). Only 7-day `self` and
        # `leader` rows: imports, SONA (`system`) and event-based rows keep their
        # own grain (see the module docstring).
        Index(
            "uq_kpi_record_tracked_week",
            "membership_id",
            "attribute_id",
            "period_start",
            "period_end",
            unique=True,
            postgresql_where=text(TRACKED_WEEK_ROWS),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Which KPI. Must reference an attribute row with applies_to = 'kpi' —
    # a plain FK can't express that condition, so it's enforced by
    # app/repositories/kpi.py::record_kpi on write (see docs/data-model.md).
    attribute_id: Mapped[int] = mapped_column(ForeignKey("attribute.id"))
    # Whose contribution. Gives person, LC, function, and term transitively
    # through membership — this table does not duplicate those columns.
    membership_id: Mapped[int] = mapped_column(ForeignKey("membership.id"))
    # Denormalised for fast team rollups (spec §4.3) — the team the member
    # belonged to as of period_start, resolved once at write time by
    # app/repositories/kpi.py::record_kpi. Not kept in sync afterwards: a
    # later team move doesn't rewrite past kpi_record rows, matching the
    # append-only history convention used by membership/team_member.
    team_id: Mapped[int | None] = mapped_column(ForeignKey("team.id"), nullable=True)
    value_number: Mapped[float] = mapped_column(Numeric(12, 2, asdecimal=False))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    source: Mapped[KpiSource] = mapped_column(
        Enum(KpiSource, name="kpisource", native_enum=False, length=10, create_constraint=True)
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("membership.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class HomeChartDefault(Base):
    """Which KPI the homepage chart shows for a function when the viewer doesn't
    pick one (spec §2A.4, decision in docs/home-chart.md). One row per
    function; a function with no row has no default, and the chart shows
    "No data exists".

    A lookup table rather than a `default_kpi_id` column on `function`, so
    `function` and `attribute` don't reference each other
    (`attribute.function_id` already points at `function`).

    `attribute_id` must be an active KPI attribute the function can use (the
    rule on `FunctionMetric` below). A plain FK can't express that, so
    `app/repositories/kpi.py::set_home_chart_default` checks it and is the
    only write path.
    """

    __tablename__ = "home_chart_default"

    # The PK is the function: at most one default per function, enforced by
    # the database rather than by convention.
    function_id: Mapped[int] = mapped_column(ForeignKey("function.id"), primary_key=True)
    attribute_id: Mapped[int] = mapped_column(ForeignKey("attribute.id"))


class FunctionMetric(Base):
    """Which functions use a KPI (MVP task 1.2, docs/data-model.md).

    One metric can belong to several functions: `initial_contact` to every exchange
    function, `accounts_engaged` to every marketing function (BnM, MaC, DM, MKT),
    since LCs name the same work differently. One row per (function, KPI) pair.

    The rule for "can function F use KPI M", in `app/repositories/kpi.py::
    metric_available_to` and nowhere else:

    1. M has rows here -> only the functions linked here.
    2. M has no rows -> the older single `attribute.function_id` (NULL = every
       function). Kept so KPIs created before this table keep working.
    3. A membership with no function (a president) -> only KPIs with no rows here
       and `attribute.function_id` NULL.

    **Owners** (`owner`, MVP task 1.6). Some numbers are produced by one role and
    only looked at by others: marketing produces EOIs, which oGX also watches;
    exchange produces OPENs onward, which marketing also watches. The goal sheet
    lists such a number under both portfolios, but only the producing role's goal
    should count. `owner` marks the links of that role. Because LCs name roles
    differently, the owner is flagged on **every naming variant** of the role
    (bnm, mac, mkt, events, pm, dm for marketing; ogx, ogv for exchange), and in an
    LC the owner is whichever of them it has. Ownership affects goals only: the
    goal import (task 1.8) loads the owner's row, and the goals API (task 3.4) lets
    only an owner set a function-level goal. Non-owners still see the metric.

    Shared lead measures (`ec_sat` across the exchange functions, the marketing
    metrics) have **no owner**: each function tracks its own members' work and sets
    its own goals for it.

    No cascades: deleting a function or KPI that is still linked fails instead of
    quietly dropping the link. `set_metric_functions` is the write path.
    """

    __tablename__ = "function_metric"
    __table_args__ = (Index("ix_function_metric_attribute_id", "attribute_id"),)

    function_id: Mapped[int] = mapped_column(ForeignKey("function.id"), primary_key=True)
    attribute_id: Mapped[int] = mapped_column(ForeignKey("attribute.id"), primary_key=True)
    # True on the links of the role that owns the number (see above).
    owner: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())

"""Org-structural lookup tables: `lc`, `term`, `position`, `function`.

See `docs/data-model.md` for the full explanation of each table. In short:
`position` and `function` are plain data-driven lookup tables (not a hardcoded
enum) so a non-technical admin can add, rename, or deactivate a value at
runtime without a developer touching code (spec §1.5).
"""

import enum
from datetime import date

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LCType(enum.StrEnum):
    LC = "LC"
    MC = "MC"


class LC(Base):
    """One row per AIESEC entity — a Local Committee, or the MC (`type = MC`)."""

    __tablename__ = "lc"
    # Short codes are uppercase, so "usyd" and "USYD" can't both exist.
    __table_args__ = (
        CheckConstraint("short_code = upper(short_code)", name="ck_lc_short_code_upper"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, index=True)
    type: Mapped[LCType] = mapped_column(
        Enum(LCType, name="lctype", native_enum=False, length=10, create_constraint=True)
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Australian state/territory; drives members' timezone via `state_timezone`.
    state: Mapped[str | None] = mapped_column(ForeignKey("state_timezone.state"), nullable=True)
    # The LC's office id in EXPA, used by the EXPA sync (MVP step 4). Optional:
    # the MC and a new LC may not have one yet.
    expa_office_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    # Short name for tables and CSV files, as on the national sheet (USYD, MU...).
    short_code: Mapped[str | None] = mapped_column(String(10), nullable=True, unique=True)


class StateTimezone(Base):
    """Lookup: Australian state/territory abbreviation → IANA timezone.

    Config data seeded in its migration — not runtime-editable by admins.
    The default for rows with no state (e.g. the MC) is Australia/Melbourne,
    defined as LC_DEFAULT_TIMEZONE in app/repositories/lc.py.
    """

    __tablename__ = "state_timezone"

    state: Mapped[str] = mapped_column(String, primary_key=True)
    timezone: Mapped[str] = mapped_column(String, nullable=False)


class Term(Base):
    """A cycle (e.g. a semester or year) used to time-scope memberships."""

    __tablename__ = "term"
    __table_args__ = (CheckConstraint("level IN ('lc', 'mc')", name="ck_term_level"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    # 'lc' or 'mc': which kind of entity the term is for. MC terms (1 Aug – 31 Jul)
    # overlap LC terms (1 Dec – 31 May, 1 Jun – 30 Nov), so a new membership only
    # looks at terms of its own level. NULL means "any level", for terms made
    # before this column existed.
    level: Mapped[str | None] = mapped_column(String(5), nullable=True)


class Position(Base):
    """Lookup: "what role" a membership represents (LCP, Team Leader, Member, ...)."""

    __tablename__ = "position"
    # Names are unique ignoring case, so "Member" and "member" can't both exist.
    __table_args__ = (Index("uq_position_label_lower", text("lower(label)"), unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True, index=True)
    label: Mapped[str] = mapped_column(String)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 'lc' or 'mc' — which kind of entity this position belongs to (spec §3.6).
    # Nullable so rows added before this column existed are not broken.
    level: Mapped[str | None] = mapped_column(String(5), nullable=True)
    # President exception (spec §3.4): LCP/MCP may add another holder of the same position.
    can_add_same_rank: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ChartGroup(Base):
    """Lookup: which functions' metrics may share one chart (docs/data-page.md).

    Exchange and Partnerships are separate sales funnels, so their metrics are never
    drawn together. A group that `joins_any` (Marketing) may join either one. Functions
    with no group compare only within themselves (Tech Lead, 2026-12-31).
    """

    __tablename__ = "chart_group"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True)
    label: Mapped[str] = mapped_column(String)
    joins_any: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Function(Base):
    """Lookup: "which function" a membership represents (BD, MKT, oGV, ...)."""

    __tablename__ = "function"
    # Names are unique ignoring case, so "oGV" and "OGV" can't both exist.
    __table_args__ = (Index("uq_function_label_lower", text("lower(label)"), unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String, unique=True, index=True)
    label: Mapped[str] = mapped_column(String)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Which metrics this function's may be charted with (`ChartGroup`). None: only its own.
    chart_group_id: Mapped[int | None] = mapped_column(ForeignKey("chart_group.id"), nullable=True)

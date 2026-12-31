"""Seed `position` and `function` with the agreed lists.

- **Positions:** the seven in spec §2.
- **Functions:** the seventeen the Tech Lead chose on 2026-12-09: spec §2's list with
  MX replacing TM, plus MKT and EwA (names some LCs use). See spec §2.

Both tables stay editable in the Admin console (spec §1.5): these lists are where a
fresh database starts, not a ceiling.

How this relates to the migration: `0001_initial_schema` already inserts these rows,
and migrations run before seeds. So on any migrated database this script adds
nothing: it's a safety net. It only INSERTS missing keys, never updates or deletes,
so it can't undo an admin's edits. To change existing rows across every database,
write a data migration. `tests/test_seed_alignment.py` checks the two lists agree.

Idempotent: running it more than once (`make seed`) is safe.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.org import ChartGroup, Function, Position

# Spec §2: a HIGHER `rank` is a HIGHER position (Member = 1 ... MCP = 7). The
# permission code compares ranks (§3.4), so this order matters.
# `can_add_same_rank` is the president exception: an LCP may add another LCP, an MCP
# another MCP (§3.4).
POSITIONS: list[dict[str, object]] = [
    {"key": "member", "label": "Member", "level": "lc", "rank": 1},
    {"key": "team_leader", "label": "Team Leader (TL)", "level": "lc", "rank": 2},
    {"key": "lcvp", "label": "LC Vice President (LCVP)", "level": "lc", "rank": 3},
    {
        "key": "lcp",
        "label": "LC President (LCP)",
        "level": "lc",
        "rank": 4,
        "can_add_same_rank": True,
    },
    {"key": "mcd", "label": "MC Director (MCD)", "level": "mc", "rank": 5},
    {"key": "mcvp", "label": "MC Vice President (MCVP)", "level": "mc", "rank": 6},
    {
        "key": "mcp",
        "label": "MC President (MCP)",
        "level": "mc",
        "rank": 7,
        "can_add_same_rank": True,
    },
]

# A flat list: functions have no rank. Some LCs name the same work differently
# (one "BnM", or Events/PM plus MaC/DM/MKT), so those are all separate functions.
FUNCTIONS: list[dict[str, object]] = [
    {"key": "president", "label": "President"},
    {"key": "mx", "label": "Membership Experience (MX)"},
    {"key": "fng", "label": "Finance and Governance (FnG)"},
    {"key": "od", "label": "Organisational Development (OD)"},
    {"key": "ogx", "label": "Outgoing Exchange (oGX)"},
    {"key": "ogv", "label": "Outgoing Global Volunteer (oGV)"},
    {"key": "ogta", "label": "Outgoing Global Talent (oGTa)"},
    {"key": "ogte", "label": "Outgoing Global Teacher (oGTe)"},
    {"key": "bnm", "label": "Brand and Marketing (BnM)"},
    {"key": "mac", "label": "Marketing and Communications (MaC)"},
    {"key": "mkt", "label": "Marketing (MKT)"},
    {"key": "events", "label": "Events"},
    {"key": "pm", "label": "Physical Marketing (PM)"},
    {"key": "dm", "label": "Digital Marketing (DM)"},
    {"key": "bd", "label": "Business Development (BD)"},
    {"key": "er", "label": "External Relations (ER)"},
    {"key": "ewa", "label": "Engage with AIESEC (EwA)"},
]


# Which functions' metrics may share a chart (docs/data-page.md, Tech Lead 2026-12-31).
# Migration 0011 inserts the same lists.
CHART_GROUPS: list[dict[str, object]] = [
    {"key": "exchange", "label": "Exchange", "joins_any": False},
    {"key": "partnerships", "label": "Partnerships", "joins_any": False},
    # Marketing may be compared with either sales funnel.
    {"key": "marketing", "label": "Marketing", "joins_any": True},
]
# function key -> chart group key. Functions not listed compare only within themselves.
FUNCTION_CHART_GROUPS: dict[str, str] = {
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


def seed_positions(session: Session) -> None:
    existing_keys = set(session.execute(select(Position.key)).scalars())
    for row in POSITIONS:
        if row["key"] not in existing_keys:
            session.add(Position(**row))


def seed_functions(session: Session) -> None:
    existing_keys = set(session.execute(select(Function.key)).scalars())
    for row in FUNCTIONS:
        if row["key"] not in existing_keys:
            session.add(Function(**row))


def seed_chart_groups(session: Session) -> None:
    """Adds missing chart groups, and sets a function's group only where none is set,
    so a change made in the database survives a re-seed."""
    groups = {g.key: g for g in session.execute(select(ChartGroup)).scalars()}
    for row in CHART_GROUPS:
        if row["key"] not in groups:
            group = ChartGroup(**row)
            session.add(group)
            groups[str(row["key"])] = group
    session.flush()
    functions = session.execute(
        select(Function).where(Function.key.in_(FUNCTION_CHART_GROUPS))
    ).scalars()
    for function in functions:
        if function.chart_group_id is None:
            function.chart_group_id = groups[FUNCTION_CHART_GROUPS[function.key]].id


def main() -> None:
    with SessionLocal() as session:
        seed_positions(session)
        seed_functions(session)
        seed_chart_groups(session)
        session.commit()


if __name__ == "__main__":
    main()

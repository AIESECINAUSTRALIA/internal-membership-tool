"""Positions and functions match the agreed lists (spec §2, Tech Lead decision 2026-12-09).

The lists live in three places on purpose: this test (the reference), the data
migration `5c2f8a1d9e34` (which fixes existing databases) and `seed_lookups.py` (a
safety net for fresh ones). Migrations must not import app code, so they can't share
one constant. These tests make sure the three never drift apart.
"""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.org import Function, Position
from app.seeds import seed_lookups

# key -> (label, level, rank, can_add_same_rank). Higher rank = higher position.
SPEC_POSITIONS: dict[str, tuple[str, str, int, bool]] = {
    "member": ("Member", "lc", 1, False),
    "team_leader": ("Team Leader (TL)", "lc", 2, False),
    "lcvp": ("LC Vice President (LCVP)", "lc", 3, False),
    "lcp": ("LC President (LCP)", "lc", 4, True),
    "mcd": ("MC Director (MCD)", "mc", 5, False),
    "mcvp": ("MC Vice President (MCVP)", "mc", 6, False),
    "mcp": ("MC President (MCP)", "mc", 7, True),
}

SPEC_FUNCTIONS: dict[str, str] = {
    "president": "President",
    "mx": "Membership Experience (MX)",
    "fng": "Finance and Governance (FnG)",
    "od": "Organisational Development (OD)",
    "ogx": "Outgoing Exchange (oGX)",
    "ogv": "Outgoing Global Volunteer (oGV)",
    "ogta": "Outgoing Global Talent (oGTa)",
    "ogte": "Outgoing Global Teacher (oGTe)",
    "bnm": "Brand and Marketing (BnM)",
    "mac": "Marketing and Communications (MaC)",
    "mkt": "Marketing (MKT)",
    "events": "Events",
    "pm": "Physical Marketing (PM)",
    "dm": "Digital Marketing (DM)",
    "bd": "Business Development (BD)",
    "er": "External Relations (ER)",
    "ewa": "Engage with AIESEC (EwA)",
}

# The old placeholder functions the migration deletes. `tm` was never created.
DELETED = ("igv", "igte", "ogta_oget", "fnl", "pmim_digital", "mxp", "tm")


def test_spec_positions_are_in_the_database(db_session: Session) -> None:
    rows = db_session.execute(select(Position).where(Position.key.in_(SPEC_POSITIONS))).scalars()

    found = {p.key: (p.label, p.level, p.rank, p.can_add_same_rank) for p in rows if p.active}

    assert found == SPEC_POSITIONS


def test_spec_functions_are_in_the_database(db_session: Session) -> None:
    rows = db_session.execute(select(Function).where(Function.key.in_(SPEC_FUNCTIONS))).scalars()

    assert {f.key: f.label for f in rows if f.active} == SPEC_FUNCTIONS


def test_deleted_functions_are_gone(db_session: Session) -> None:
    left = db_session.execute(select(Function.key).where(Function.key.in_(DELETED))).scalars()

    assert list(left) == []


def test_seed_lists_match_the_spec() -> None:
    positions = {
        p["key"]: (p["label"], p["level"], p["rank"], p.get("can_add_same_rank", False))
        for p in seed_lookups.POSITIONS
    }
    functions = {f["key"]: f["label"] for f in seed_lookups.FUNCTIONS}

    assert positions == SPEC_POSITIONS
    assert functions == SPEC_FUNCTIONS


def test_seed_lookups_adds_nothing_after_migration(db_session: Session) -> None:
    seed_lookups.seed_positions(db_session)
    seed_lookups.seed_functions(db_session)

    assert list(db_session.new) == []


def test_no_function_foreign_key_cascades(db_session: Session) -> None:
    """Deleting a function someone still uses must fail, never take their
    memberships, teams or metrics with it."""
    rules = (
        db_session.execute(
            text(
                """
                SELECT rc.delete_rule
                FROM information_schema.referential_constraints rc
                JOIN information_schema.constraint_column_usage u
                  ON u.constraint_name = rc.unique_constraint_name
                WHERE u.table_name = 'function'
                """
            )
        )
        .scalars()
        .all()
    )

    assert rules
    assert "CASCADE" not in rules

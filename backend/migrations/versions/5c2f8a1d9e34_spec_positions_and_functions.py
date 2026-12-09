"""spec_positions_and_functions

Bring `position` and `function` in line with the agreed lists (MVP task 1.1):

- **Positions:** the seven in spec §2 (Member ... MC President), with the spec's
  labels, level, rank and president exception. Adds `mcd`, `mcvp`, `mcp`.
- **Functions:** the seventeen the Tech Lead chose on 2026-12-09. Spec §2's fifteen,
  with MX (Membership Experience) replacing TM, plus MKT and EwA, which some LCs use
  as names for their marketing / engagement functions.
- **Deletes** the six placeholder functions from the very first seed (`igv`, `igte`,
  `ogta_oget`, `fnl`, `pmim_digital`, `mxp`). Normally a retired lookup is set
  inactive, never deleted (spec §1.5), so history keeps pointing at it. This is a
  one-off exception: no database holds real data yet (Tech Lead, 2026-12-09).

How it behaves:

- Rows are matched by `key`. A position or function an admin added is left alone.
  Matching rows get the label below, overwriting any rename.
- If anything (a membership, team, metric or home-chart default) still points at a
  deleted function, the DELETE fails on the foreign key and the whole migration rolls
  back. Nothing is lost: re-assign those rows first, then re-run.
- If an admin-made row already uses one of the new labels (say "Events"), the
  insert fails on `uq_function_label_lower`. Rename that row first.

See docs/data-model.md ("Seed data") and docs/mvp-definition.md (task 1.1).

Revision ID: 5c2f8a1d9e34
Revises: b4e81d2c9a07
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5c2f8a1d9e34"
down_revision: str | Sequence[str] | None = "b4e81d2c9a07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# A copy, not an import: a migration must keep working however the app code changes.
# tests/test_seed_alignment.py checks this list, the database and seed_lookups.py agree.

# key -> (label, level, rank, can_add_same_rank). Higher rank = higher position.
POSITIONS: dict[str, tuple[str, str, int, bool]] = {
    "member": ("Member", "lc", 1, False),
    "team_leader": ("Team Leader (TL)", "lc", 2, False),
    "lcvp": ("LC Vice President (LCVP)", "lc", 3, False),
    "lcp": ("LC President (LCP)", "lc", 4, True),
    "mcd": ("MC Director (MCD)", "mc", 5, False),
    "mcvp": ("MC Vice President (MCVP)", "mc", 6, False),
    "mcp": ("MC President (MCP)", "mc", 7, True),
}

FUNCTIONS: dict[str, str] = {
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

DELETED_FUNCTIONS: tuple[str, ...] = ("igv", "igte", "ogta_oget", "fnl", "pmim_digital", "mxp")


def upgrade() -> None:
    # 1. Delete first, so the old rows' labels are free for the new ones.
    op.execute(
        sa.text("DELETE FROM function WHERE key IN :keys").bindparams(
            sa.bindparam("keys", value=list(DELETED_FUNCTIONS), expanding=True)
        )
    )

    # 2. Positions: insert the missing ones, update the existing ones.
    upsert_position = sa.text(
        """
        INSERT INTO position (key, label, level, rank, can_add_same_rank, active)
        VALUES (:key, :label, :level, :rank, :can_add_same_rank, true)
        ON CONFLICT (key) DO UPDATE SET
            label = EXCLUDED.label,
            level = EXCLUDED.level,
            rank = EXCLUDED.rank,
            can_add_same_rank = EXCLUDED.can_add_same_rank,
            active = true
        """
    )
    for key, (label, level, rank, can_add_same_rank) in POSITIONS.items():
        op.execute(
            upsert_position.bindparams(
                key=key,
                label=label,
                level=level,
                rank=rank,
                can_add_same_rank=can_add_same_rank,
            )
        )

    # 3. Functions: the same, by key.
    upsert_function = sa.text(
        """
        INSERT INTO function (key, label, active)
        VALUES (:key, :label, true)
        ON CONFLICT (key) DO UPDATE SET label = EXCLUDED.label, active = true
        """
    )
    for key, label in FUNCTIONS.items():
        op.execute(upsert_function.bindparams(key=key, label=label))


def downgrade() -> None:
    # Deliberately no data change. The deleted placeholders were never real functions,
    # and putting old labels back would only reintroduce the mismatch with the spec.
    # (Never run a downgrade on prod anyway: see CLAUDE.md.)
    pass

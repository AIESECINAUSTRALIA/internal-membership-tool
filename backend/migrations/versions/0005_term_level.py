"""term_level

MVP task 1.7. An add-only column (the previous release ignores it):

- **`term.level`**: 'lc' or 'mc'. MC terms run 1 Aug – 31 Jul and overlap the LC
  terms, so a new membership only looks at terms of its own level. Existing terms
  with AIESEC's standard dates get a level (`BACKFILL_LEVELS`): 1 Dec – 31 May and
  1 Jun – 30 Nov are LC terms, 1 Aug – 31 Jul is an MC term. Any other term keeps
  NULL, meaning "any level", so nothing that worked before breaks; set those by hand.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Month and day of the standard term dates (MVP doc section 11). Only terms with no
# level yet are touched, so re-running these is harmless.
BACKFILL_LEVELS = (
    """
    UPDATE term SET level = 'lc'
    WHERE level IS NULL
      AND ((to_char(start_date, 'MM-DD') = '12-01' AND to_char(end_date, 'MM-DD') = '05-31')
        OR (to_char(start_date, 'MM-DD') = '06-01' AND to_char(end_date, 'MM-DD') = '11-30'))
    """,
    """
    UPDATE term SET level = 'mc'
    WHERE level IS NULL
      AND to_char(start_date, 'MM-DD') = '08-01' AND to_char(end_date, 'MM-DD') = '07-31'
    """,
)


def upgrade() -> None:
    op.add_column("term", sa.Column("level", sa.String(length=5), nullable=True))
    op.create_check_constraint("ck_term_level", "term", "level IN ('lc', 'mc')")
    for statement in BACKFILL_LEVELS:
        op.execute(statement)


def downgrade() -> None:
    op.drop_constraint("ck_term_level", "term", type_="check")
    op.drop_column("term", "level")

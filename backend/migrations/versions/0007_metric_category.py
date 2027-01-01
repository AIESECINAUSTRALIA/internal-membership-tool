"""metric_category

Adds `attribute.category`: the heading Tracking and Set goals group a metric under
("Events", "Outreach", "Social", ...). Add-only and nullable, so the previous release
keeps working (it never reads the column).

The seed is insert-only, so databases seeded before this migration get the headings
here: each listed key is given its heading **only where it has none yet**, never
overwriting one an admin set. A key the database doesn't have is simply skipped.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Copied from app/seeds/seed_metrics.py on 2026-12-29, not imported: a migration must
# not change when the seed does later.
CATEGORIES: dict[str, tuple[str, ...]] = {
    "Outreach": (
        "initial_contact",
        "final_contact",
        "ec_booked",
        "ec_sat",
        "ir_calls",
        "faculty_contacts",
        "lecturers_contacted",
        "lecture_bashes",
        "hours_stalling",
        "stalls",
    ),
    "Social": (
        "accounts_engaged",
        "national_socials_contribution",
        "posts_created",
        "instagram_followers",
    ),
    "Email": ("newsletters_sent", "brevo_emails"),
    "Events": ("event_su", "event_attendance", "event_nps", "events_run"),
    "Leads": (
        "bd_lead_gen",
        "bd_lead_gen_fu",
        "bd_lead_con",
        "er_lead_gen",
        "er_lead_gen_fu",
        "er_lead_con",
    ),
    "Partners": (
        "bd_meeting",
        "bd_meeting_fu",
        "bd_partner_showcase",
        "er_meeting",
        "er_meeting_fu",
        "er_partner_showcase",
        "new_contracts",
        "bd_reraise_contracts",
        "er_new_mous",
        "er_reraise_mous",
    ),
    "Revenue": ("total_revenue", "bd_revenue"),
    "People": ("hr_size",),
    "Satisfaction": ("bd_partner_nps", "bd_delegate_nps", "er_partner_nps", "er_delegate_nps"),
    "Exchange": (
        "expa_eoi",
        "expa_ogv_open",
        "expa_ogv_applied",
        "expa_ogv_accepted",
        "expa_ogv_approved",
        "expa_ogv_approval_broken",
        "expa_ogv_realised",
        "expa_ogv_realisation_broken",
        "expa_ogv_finished",
        "expa_ogv_completed",
    ),
    "Process times": ("expa_ogv_pt_open_app", "expa_ogv_pt_app_acc", "expa_ogv_pt_acc_apd"),
}


def upgrade() -> None:
    op.add_column("attribute", sa.Column("category", sa.String(), nullable=True))
    attribute = sa.table("attribute", sa.column("key", sa.String), sa.column("category", sa.String))
    for name, keys in CATEGORIES.items():
        op.execute(
            attribute.update()
            .where(attribute.c.key.in_(keys), attribute.c.category.is_(None))
            .values(category=name)
        )


def downgrade() -> None:
    op.drop_column("attribute", "category")

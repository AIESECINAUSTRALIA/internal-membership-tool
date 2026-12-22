"""Retire the placeholder custom fields (person and membership attributes).

This file used to seed three **placeholder** custom fields (shirt size, dietary
requirements, onboarding complete) so the `attribute` / `attribute_value` mechanism
could be built and tested before the real list was decided (spec §12 item 3). The
Tech Lead removed them on 2026-12-22: they showed on everyone's Profile ("About
you") although nobody had asked for them, and dietary requirements is health
information the tool shouldn't collect without a reason (Australian Privacy Act:
sensitive information).

So no custom fields are seeded now. Profile hides "About you" while there are no
active person fields. When the real list is decided, an admin adds the fields in
the Admin console (spec §1.5: they're data, not code).

On databases that already have the placeholders, `make seed` deactivates them.
They're never deleted: deactivation is the only way to remove an attribute
(`deactivate_attribute`), and any stored values are kept. Safe to run any number of
times.

The KPI catalog is in `seed_metrics.py` (MVP task 1.6), which retires the
placeholder KPIs the same way.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.attribute import Attribute, AttributeAppliesTo
from app.repositories.attribute import deactivate_attribute

RETIRED_PLACEHOLDERS: tuple[str, ...] = (
    "shirt_size",
    "dietary_requirements",
    "onboarding_complete",
)


def retire_placeholder_fields(session: Session) -> None:
    """Deactivate the placeholder custom fields that are still active."""
    still_active = select(Attribute).where(
        Attribute.key.in_(RETIRED_PLACEHOLDERS),
        Attribute.applies_to != AttributeAppliesTo.KPI,
        Attribute.active.is_(True),
    )
    for placeholder in session.execute(still_active).scalars().all():
        deactivate_attribute(session, attribute_id=placeholder.id)


def main() -> None:
    with SessionLocal() as session:
        retire_placeholder_fields(session)
        session.commit()


if __name__ == "__main__":
    main()

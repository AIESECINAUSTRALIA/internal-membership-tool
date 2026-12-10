"""Seed placeholder non-KPI custom fields (person and membership attributes).

The KPI catalog is no longer here: it's the real list in `seed_metrics.py` (MVP
task 1.6), which also retires the three placeholder KPIs this file used to seed.

**The list here is not authoritative.** Spec §12 items 3 and 4 mark "classify
current LC spreadsheet columns into person/membership/KPI attributes" and
"per-function KPI list + natural period" as open TODOs. The KPI list has
since been settled (task 1.6); the classification of custom fields hasn't.

This seed exists so the `attribute` / `attribute_value` mechanism
(migrations, write-path validation) can be built and tested now, rather
than blocking on that TODO — see
`docs/data-model.md` for the same reasoning already applied to
`seed_lookups.py`'s `position`/`function` seed. It is a small, deliberately
obvious placeholder, not a guess at the real catalog.

Both `attribute` and `attribute_value` are runtime-editable (spec §1.5), so
once the real classification lands, correcting these rows is an
admin task done through the app — not a new migration or a code change.

Idempotent: skips any `key` that already exists, so running this more than
once (`make seed`) is safe.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.attribute import Attribute, AttributeAppliesTo, AttributeDataType

# --- Non-KPI custom fields (placeholder — spec §12 item 3) -----------------
CUSTOM_ATTRIBUTES: list[dict[str, object]] = [
    {
        "key": "shirt_size",
        "label": "Shirt size",
        "applies_to": AttributeAppliesTo.PERSON,
        "data_type": AttributeDataType.ENUM,
        "enum_options": ["XS", "S", "M", "L", "XL", "XXL"],
        "validation": {"required": False},
    },
    {
        "key": "dietary_requirements",
        "label": "Dietary requirements",
        "applies_to": AttributeAppliesTo.PERSON,
        "data_type": AttributeDataType.TEXT,
        "validation": {"required": False},
    },
    {
        "key": "onboarding_complete",
        "label": "Onboarding complete",
        "applies_to": AttributeAppliesTo.MEMBERSHIP,
        "data_type": AttributeDataType.BOOLEAN,
        "validation": {"required": False},
    },
]


def seed_custom_attributes(session: Session) -> None:
    existing_keys = set(session.execute(select(Attribute.key)).scalars())
    for row in CUSTOM_ATTRIBUTES:
        if row["key"] not in existing_keys:
            session.add(Attribute(**row))


def main() -> None:
    with SessionLocal() as session:
        seed_custom_attributes(session)
        session.commit()


if __name__ == "__main__":
    main()

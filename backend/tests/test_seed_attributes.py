"""The placeholder custom fields are retired, not seeded (Tech Lead, 2026-12-22)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, AttributeAppliesTo, AttributeDataType
from app.seeds.seed_attributes import RETIRED_PLACEHOLDERS, retire_placeholder_fields


def _placeholder(db: Session, key: str, applies_to: AttributeAppliesTo) -> Attribute:
    """The placeholder as an older `make seed` left it: active."""
    attribute = db.execute(select(Attribute).where(Attribute.key == key)).scalar_one_or_none()
    if attribute is None:
        attribute = Attribute(
            key=key,
            label=key,
            applies_to=applies_to,
            data_type=AttributeDataType.TEXT,
            validation={},
        )
        db.add(attribute)
    attribute.active = True
    db.flush()
    return attribute


def test_placeholder_custom_fields_are_retired(db_session: Session) -> None:
    placeholders = [
        _placeholder(db_session, "shirt_size", AttributeAppliesTo.PERSON),
        _placeholder(db_session, "dietary_requirements", AttributeAppliesTo.PERSON),
        _placeholder(db_session, "onboarding_complete", AttributeAppliesTo.MEMBERSHIP),
    ]

    retire_placeholder_fields(db_session)

    assert all(not attribute.active for attribute in placeholders)
    assert set(RETIRED_PLACEHOLDERS) == {a.key for a in placeholders}


def test_seed_adds_no_custom_fields(db_session: Session) -> None:
    def count() -> int:
        return db_session.execute(select(func.count()).select_from(Attribute)).scalar_one()

    before = count()
    retire_placeholder_fields(db_session)

    assert count() == before

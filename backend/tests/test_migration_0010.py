"""Migration 0010 flags existing process-time and broken-count metrics as lower-is-better.

The seed is insert-only, so a database seeded before 0010 gets the flag from the
migration's data step. The test runs that step on metrics whose flag is still false.
"""

import importlib

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.models.attribute import Attribute
from tests.helpers import make_kpi_attribute


def _flag(db: Session, key: str) -> bool:
    return db.execute(select(Attribute.lower_is_better).where(Attribute.key == key)).scalar_one()


def test_migration_0010_flags_existing_rows(db_session: Session) -> None:
    migration = importlib.import_module("migrations.versions.0010_metric_lower_is_better")
    for key in ("expa_ogv_pt_open_app", "expa_ogta_approval_broken", "initial_contact"):
        found = db_session.execute(
            select(Attribute).where(Attribute.key == key)
        ).scalar_one_or_none()
        if found is None:
            make_kpi_attribute(db_session, key=key, label=f"Test {key}")
    db_session.execute(update(Attribute).values(lower_is_better=False))

    db_session.execute(text(migration.FLAG_LOWER_IS_BETTER))
    db_session.expire_all()

    assert _flag(db_session, "expa_ogv_pt_open_app")
    assert _flag(db_session, "expa_ogta_approval_broken")
    assert not _flag(db_session, "initial_contact")

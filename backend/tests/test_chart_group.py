"""Chart groups (docs/data-page.md, "Comparing metrics"): which metrics may share a chart.

Exchange and Partnerships are separate sales funnels; Marketing can be compared with either
(Tech Lead, 2026-12-31). Functions with no group compare only within themselves.

Like positions and functions, the lists live in three places on purpose: this test (the
reference), migration `0011_chart_group` (which inserts them) and `seed_lookups.py` (a
safety net). These tests keep them in step.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.org import ChartGroup, Function
from app.repositories.positions_functions import chart_group_of
from app.seeds import seed_lookups

# key -> (label, joins_any)
SPEC_GROUPS = {
    "exchange": ("Exchange", False),
    "partnerships": ("Partnerships", False),
    "marketing": ("Marketing", True),
}
SPEC_MEMBERS = {
    "ogx": "exchange", "ogv": "exchange", "ogta": "exchange", "ogte": "exchange",
    "bd": "partnerships", "er": "partnerships", "ewa": "partnerships",
    "bnm": "marketing", "mac": "marketing", "mkt": "marketing",
    "events": "marketing", "pm": "marketing", "dm": "marketing",
    "president": None, "mx": None, "fng": None, "od": None,
}  # fmt: skip


def test_chart_groups_are_in_the_database(db_session: Session) -> None:
    rows = db_session.execute(select(ChartGroup)).scalars()
    assert {g.key: (g.label, g.joins_any) for g in rows} == SPEC_GROUPS


def test_seeded_functions_have_their_chart_group(db_session: Session) -> None:
    rows = db_session.execute(
        select(Function.key, ChartGroup.key)
        .outerjoin(ChartGroup, ChartGroup.id == Function.chart_group_id)
        .where(Function.key.in_(SPEC_MEMBERS))
    ).all()
    assert dict(rows) == SPEC_MEMBERS


def test_chart_group_of(db_session: Session) -> None:
    ogv = db_session.execute(select(Function).where(Function.key == "ogv")).scalar_one()
    mx = db_session.execute(select(Function).where(Function.key == "mx")).scalar_one()
    group = chart_group_of(db_session, ogv.id)
    assert group is not None and group.key == "exchange"
    assert chart_group_of(db_session, mx.id) is None


def test_seed_lists_match_the_spec() -> None:
    groups = {g["key"]: (g["label"], g["joins_any"]) for g in seed_lookups.CHART_GROUPS}
    assert groups == SPEC_GROUPS
    assert {k: v for k, v in SPEC_MEMBERS.items() if v} == seed_lookups.FUNCTION_CHART_GROUPS


def test_seeding_after_the_migration_changes_nothing(db_session: Session) -> None:
    seed_lookups.seed_chart_groups(db_session)
    db_session.flush()
    assert list(db_session.new) == []
    assert not any(db_session.is_modified(obj) for obj in db_session.dirty)

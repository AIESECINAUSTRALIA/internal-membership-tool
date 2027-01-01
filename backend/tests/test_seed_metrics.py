"""The real metric catalog (MVP task 1.6, `app/seeds/seed_metrics.py`)."""

from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, MetricAggregation
from app.models.kpi import FunctionMetric, HomeChartDefault
from app.models.org import Function
from app.repositories.attribute import AttributeValidationError, validate_and_coerce
from app.repositories.kpi import (
    metric_owners,
    metrics_for_function,
    set_home_chart_default,
    set_metric_functions,
)
from app.repositories.reporting import set_goal
from app.seeds.seed_lookups import FUNCTIONS
from app.seeds.seed_metrics import HOME_DEFAULTS, METRICS, seed_metric_catalog
from tests.helpers import make_kpi_attribute, make_lc

MARKETING = {"bnm", "mac", "mkt", "events", "pm", "dm"}
EXCHANGE = ("ogx", "ogv", "ogta", "ogte")
# The funnel stages after opens, and the process times, each product has its own of.
STAGES = (
    "applied",
    "accepted",
    "approved",
    "approval_broken",
    "realised",
    "realisation_broken",
    "finished",
    "completed",
)
PROCESS_TIMES = ("pt_open_app", "pt_app_acc", "pt_acc_apd")
BY_KEY = {metric.key: metric for metric in METRICS}


# --- The catalog as data (no database) --------------------------------------


def test_catalog_keys_are_unique() -> None:
    keys = [metric.key for metric in METRICS]
    assert len(keys) == len(set(keys))


def test_catalog_function_keys_exist() -> None:
    known = {str(row["key"]) for row in FUNCTIONS}
    for metric in METRICS:
        assert set(metric.functions) <= known, metric.key
    assert set(HOME_DEFAULTS) <= known


def test_home_defaults_are_active_and_linked() -> None:
    for function_key, metric_key in HOME_DEFAULTS.items():
        metric = BY_KEY[metric_key]
        assert metric.active, metric_key
        assert function_key in metric.functions, (function_key, metric_key)


def test_owners_are_linked_and_only_on_expa() -> None:
    for metric in METRICS:
        assert set(metric.owners) <= set(metric.functions), metric.key
        if metric.owners:
            assert metric.key.startswith("expa_"), metric.key


def test_posts_created_is_marketing_only() -> None:
    assert set(BY_KEY["posts_created"].functions) == MARKETING


def test_every_metric_has_a_category() -> None:
    """Tracking and Set goals group metrics under these headings."""
    missing = [metric.key for metric in METRICS if not metric.category]
    assert missing == []


def test_categories_are_a_short_list() -> None:
    """A typo would make a heading of its own, so the set of headings is pinned."""
    assert {metric.category for metric in METRICS} == {
        "Email",
        "Events",
        "Exchange",
        "Leads",
        "Outreach",
        "Partners",
        "People",
        "Process times",
        "Revenue",
        "Satisfaction",
        "Social",
    }


# --- Seeded into the database -------------------------------------------------


@pytest.fixture
def seeded(db_session: Session) -> Session:
    seed_metric_catalog(db_session)
    return db_session


def _fn(db: Session, key: str) -> int:
    return db.execute(select(Function.id).where(Function.key == key)).scalar_one()


def _metric(db: Session, key: str) -> Attribute:
    return db.execute(select(Attribute).where(Attribute.key == key)).scalar_one()


def _visible(db: Session, function_key: str) -> set[str]:
    return {m.key for m in metrics_for_function(db, _fn(db, function_key))}


def _counts(db: Session) -> tuple[int, int]:
    attributes = db.execute(select(func.count()).select_from(Attribute)).scalar_one()
    links = db.execute(select(func.count()).select_from(FunctionMetric)).scalar_one()
    return attributes, links


def _default_key(db: Session, function_key: str) -> str:
    row = db.get(HomeChartDefault, _fn(db, function_key))
    assert row is not None
    attribute = db.get(Attribute, row.attribute_id)
    assert attribute is not None
    return attribute.key


def test_ogv_sees_five_metrics(seeded: Session) -> None:
    assert _visible(seeded, "ogv") == {
        "initial_contact",
        "final_contact",
        "ec_booked",
        "ec_sat",
        "ir_calls",
    }


def test_seed_stores_each_category(seeded: Session) -> None:
    assert _metric(seeded, "event_su").category == "Events"
    assert _metric(seeded, "ec_booked").category == "Outreach"
    assert _metric(seeded, "posts_created").category == "Social"


def test_shared_metric_is_stored_once(seeded: Session) -> None:
    rows = seeded.execute(select(Attribute).where(Attribute.key == "ec_sat")).scalars().all()
    assert len(rows) == 1
    linked = set(
        seeded.execute(
            select(Function.key)
            .join(FunctionMetric, FunctionMetric.function_id == Function.id)
            .where(FunctionMetric.attribute_id == rows[0].id)
        ).scalars()
    )
    assert linked == {"ogx", "ogv", "ogta", "ogte"}


def test_marketing_variants(seeded: Session) -> None:
    events = _visible(seeded, "events")
    assert {"posts_created", "event_nps", "events_run"} <= events
    assert "accounts_engaged" not in events

    mac = _visible(seeded, "mac")
    assert {"accounts_engaged", "posts_created"} <= mac
    assert "stalls" not in mac

    assert {"accounts_engaged", "stalls"} <= _visible(seeded, "mkt")


def test_functions_without_metrics_get_none(seeded: Session) -> None:
    for function_key in ("od", "ewa", "president"):
        assert _visible(seeded, function_key) == set(), function_key


def test_event_nps_is_bounded(seeded: Session) -> None:
    nps = _metric(seeded, "event_nps")
    assert nps.active
    assert nps.aggregation == MetricAggregation.AVERAGE
    for bad in (101, -101):
        with pytest.raises(AttributeValidationError):
            validate_and_coerce(nps, bad)
    for good in (-100, 100):
        validate_and_coerce(nps, good)


def test_ec_sat_description_explains_exchange_chat(seeded: Session) -> None:
    assert "potential EP" in (_metric(seeded, "ec_sat").description or "")


def test_lag_and_expa_metrics_are_inactive_but_linked(seeded: Session) -> None:
    revenue = _metric(seeded, "total_revenue")
    assert not revenue.active
    assert revenue.aggregation == MetricAggregation.SUM
    assert "total_revenue" in {
        m.key
        for m in seeded.execute(
            select(Attribute)
            .join(FunctionMetric, FunctionMetric.attribute_id == Attribute.id)
            .where(FunctionMetric.function_id == _fn(seeded, "fng"))
        ).scalars()
    }

    assert _metric(seeded, "hr_size").aggregation == MetricAggregation.LATEST

    approved = _metric(seeded, "expa_ogv_approved")
    assert not approved.active
    assert _fn(seeded, "ogv") in {
        link.function_id
        for link in seeded.execute(
            select(FunctionMetric).where(FunctionMetric.attribute_id == approved.id)
        ).scalars()
    }

    process_time = _metric(seeded, "expa_ogv_pt_app_acc")
    assert process_time.aggregation == MetricAggregation.AVERAGE
    assert process_time.unit == "days"


def test_expa_owners(seeded: Session) -> None:
    opens = _metric(seeded, "expa_ogv_open")
    eoi = _metric(seeded, "expa_eoi")

    # Opens are one number for all products (EXPA doesn't split them), so every
    # exchange function owns them.
    assert metric_owners(seeded, opens.id) == {_fn(seeded, key) for key in EXCHANGE}
    assert metric_owners(seeded, eoi.id) == {_fn(seeded, key) for key in MARKETING}
    assert metric_owners(seeded, _metric(seeded, "ec_sat").id) == set()

    # Owning is about goals; others still see the number (inactive metrics aren't
    # in metrics_for_function, so check the links directly).
    def linked(metric: Attribute) -> set[int]:
        stmt = select(FunctionMetric.function_id).where(FunctionMetric.attribute_id == metric.id)
        return set(seeded.execute(stmt).scalars())

    assert _fn(seeded, "bnm") in linked(opens)
    assert _fn(seeded, "ogx") in linked(eoi)
    assert (
        seeded.execute(select(Attribute).where(Attribute.key == "expa_gv_signups")).first() is None
    )


def test_goal_can_target_inactive_metric(seeded: Session) -> None:
    lc = make_lc(seeded)
    approved = _metric(seeded, "expa_ogv_approved")
    month = date(2026, 11, 1)

    lc_goal = set_goal(seeded, lc_id=lc.id, attribute=approved, month=month, value=12)
    ogv_goal = set_goal(
        seeded,
        lc_id=lc.id,
        attribute=approved,
        month=month,
        value=10,
        function_id=_fn(seeded, "ogv"),
    )
    assert (lc_goal.value, ogv_goal.value) == (12, 10)


def test_home_defaults_are_set(seeded: Session) -> None:
    assert _default_key(seeded, "ogv") == "ec_sat"
    assert _default_key(seeded, "bd") == "bd_lead_con"
    assert _default_key(seeded, "events") == "event_attendance"
    assert _default_key(seeded, "mkt") == "accounts_engaged"


def test_seed_is_idempotent(seeded: Session) -> None:
    before = _counts(seeded)
    seed_metric_catalog(seeded)
    assert _counts(seeded) == before


def test_seed_keeps_admin_edits(seeded: Session) -> None:
    ec_sat = _metric(seeded, "ec_sat")
    ec_sat.label = "Chats that happened"
    set_metric_functions(seeded, _metric(seeded, "ir_calls"), [_fn(seeded, "ogv")])
    set_home_chart_default(
        seeded, function_id=_fn(seeded, "ogv"), attribute=_metric(seeded, "ec_booked")
    )
    seeded.flush()

    seed_metric_catalog(seeded)

    assert _metric(seeded, "ec_sat").label == "Chats that happened"
    assert _visible(seeded, "ogta") == {
        "initial_contact",
        "final_contact",
        "ec_booked",
        "ec_sat",
    }
    assert _default_key(seeded, "ogv") == "ec_booked"


def test_seed_retires_placeholders(db_session: Session) -> None:
    ogv = _fn(db_session, "ogv")
    existing = db_session.execute(
        select(Attribute).where(Attribute.key == "eps_matched")
    ).scalar_one_or_none()
    placeholder = existing or make_kpi_attribute(db_session, key="eps_matched", label="EPs Matched")
    placeholder.active = True
    set_metric_functions(db_session, placeholder, [ogv])
    set_home_chart_default(db_session, function_id=ogv, attribute=placeholder)

    seed_metric_catalog(db_session)

    assert not _metric(db_session, "eps_matched").active
    assert _default_key(db_session, "ogv") == "ec_sat"


def test_placeholder_default_without_replacement_is_cleared(db_session: Session) -> None:
    """A placeholder that is the default for a function with no new default (OD has
    no metrics) is still retired: that default is cleared, not left blocking it."""
    od = _fn(db_session, "od")
    existing = db_session.execute(
        select(Attribute).where(Attribute.key == "ol_signups")
    ).scalar_one_or_none()
    placeholder = existing or make_kpi_attribute(db_session, key="ol_signups", label="OL Signups")
    placeholder.active = True
    set_metric_functions(db_session, placeholder, [od])
    set_home_chart_default(db_session, function_id=od, attribute=placeholder)

    seed_metric_catalog(db_session)

    assert not _metric(db_session, "ol_signups").active
    assert db_session.get(HomeChartDefault, od) is None


# --- Exchange numbers per product (MVP step 4) ----------------------------------


def _links(db: Session, key: str) -> dict[str, bool]:
    """{function key: owner?} for every function linked to the metric."""
    stmt = (
        select(Function.key, FunctionMetric.owner)
        .join(FunctionMetric, FunctionMetric.function_id == Function.id)
        .join(Attribute, Attribute.id == FunctionMetric.attribute_id)
        .where(Attribute.key == key)
    )
    return {function: owner for function, owner in db.execute(stmt).tuples()}


@pytest.mark.parametrize("product", ["ogv", "ogta", "ogte", "ogx"])
def test_each_exchange_function_has_its_own_funnel(seeded: Session, product: str) -> None:
    """oGV, oGTa and oGTe see their own product; oGX (an LC with no oGT VPs) sees
    all products combined. Each owns its numbers, so only it sets their goals."""
    for suffix in STAGES + PROCESS_TIMES:
        links = _links(seeded, f"expa_{product}_{suffix}")
        assert links.get(product) is True, f"expa_{product}_{suffix}"
        assert set(links) - MARKETING == {product}, f"expa_{product}_{suffix}"


def test_ogx_no_longer_sees_the_gv_only_numbers(seeded: Session) -> None:
    for suffix in STAGES + PROCESS_TIMES:
        assert "ogx" not in _links(seeded, f"expa_ogv_{suffix}"), suffix


def test_opens_and_eois_are_shared_by_every_exchange_function(seeded: Session) -> None:
    opens = _links(seeded, "expa_ogv_open")
    eois = _links(seeded, "expa_eoi")

    assert {key for key in EXCHANGE if opens.get(key)} == set(EXCHANGE)
    assert set(EXCHANGE) <= set(eois)
    assert not any(eois[key] for key in EXCHANGE)  # marketing owns EOIs
    assert _metric(seeded, "expa_ogv_open").label == "Opens"


def test_new_process_times_are_averaged_days(seeded: Session) -> None:
    for product in ("ogta", "ogte", "ogx"):
        metric = _metric(seeded, f"expa_{product}_pt_app_acc")
        assert metric.aggregation == MetricAggregation.AVERAGE
        assert metric.unit == "days"
        assert metric.category == "Process times"
        assert not metric.active


def test_migration_relinks_a_database_seeded_before_products_split(db_session: Session) -> None:
    """Migration 0009 moves an existing database to the new links. The seed only
    adds metrics, so it can't remove oGX from the GV-only numbers itself."""
    import importlib

    from sqlalchemy import text

    migration = importlib.import_module("migrations.versions.0009_expa_exchange")
    # The old catalog: GV numbers linked to and owned by oGX and oGV.
    old = {
        "expa_ogv_open": ("Opens (old label)", ("ogx", "ogv", "bnm")),
        "expa_ogv_approved": ("oGV Approved", ("ogx", "ogv")),
        "expa_ogv_pt_app_acc": ("Process Time App→Acc", ("ogx", "ogv")),
        "expa_eoi": ("EOIs", ("bnm", "ogx", "ogv")),
    }
    for key, (label, functions) in old.items():
        attribute = db_session.execute(
            select(Attribute).where(Attribute.key == key)
        ).scalar_one_or_none() or make_kpi_attribute(db_session, key=key, label=label)
        set_metric_functions(
            db_session,
            attribute,
            [_fn(db_session, f) for f in functions],
            owner_ids=[_fn(db_session, f) for f in functions if f != "bnm"],
        )
    opens = _metric(db_session, "expa_ogv_open")
    opens.label = "oGV Opens"
    db_session.flush()

    for statement in migration.RELINK_EXCHANGE:
        db_session.execute(text(statement))
    db_session.expire_all()

    assert "ogx" not in _links(db_session, "expa_ogv_approved")
    assert "ogx" not in _links(db_session, "expa_ogv_pt_app_acc")
    assert _links(db_session, "expa_ogv_approved") == {"ogv": True}
    opens_links = _links(db_session, "expa_ogv_open")
    assert {key for key in EXCHANGE if opens_links.get(key)} == set(EXCHANGE)
    assert {"ogta", "ogte"} <= set(_links(db_session, "expa_eoi"))
    assert _metric(db_session, "expa_ogv_open").label == "Opens"
    assert _metric(db_session, "expa_ogv_pt_app_acc").label == "oGV Process Time App→Acc"


def test_exchange_metric_labels_are_unique() -> None:
    """The Admin catalog lists every metric: four "Process Time Open→App" rows couldn't
    be told apart."""
    labels = [metric.label for metric in METRICS if metric.key.startswith("expa_")]

    assert len(labels) == len(set(labels))
    assert BY_KEY["expa_ogta_pt_open_app"].label == "oGTa Process Time Open→App"


def test_lower_is_better_marks_process_times_and_broken_counts(seeded: Session) -> None:
    """Process times and broken counts are better when lower (Data page, S2)."""
    metrics = seeded.execute(select(Attribute)).scalars().all()
    flagged = {a.key for a in metrics if a.lower_is_better}
    for product in ("ogv", "ogta", "ogte", "ogx"):
        assert f"expa_{product}_pt_open_app" in flagged
        assert f"expa_{product}_approval_broken" in flagged
        assert f"expa_{product}_realisation_broken" in flagged
    assert "expa_ogv_applied" not in flagged
    assert "initial_contact" not in flagged
    assert len(flagged) == 4 * (3 + 2)

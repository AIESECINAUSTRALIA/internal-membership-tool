"""Seed the real metric catalog (MVP task 1.6, decision D1 in docs/mvp-definition.md).

Where the list comes from:

- **Lead measures** (typed into Tracking each week): the Tech Lead's metrics template,
  filled in 2026-12-09, with the answers given that day (what an exchange chat is,
  what `posts_created` counts, Event NPS in the demo).
- **Lag measures** (revenue, contracts, MoUs, NPS, HR size): rows of MC's goal sheet
  ("LC Goals" tab). They will come from the monthly SONA (MVP doc section 9).
- **EXPA numbers** (EOIs, oGV OPENs through completes, process times): also on the
  goal sheet. Filled in by `make expa-sync` (MVP step 4).

Rules a maintainer needs to know:

- **One row per metric.** A metric several functions use (e.g. `ec_sat` for every
  exchange function) is stored once and linked to each of them in
  `function_metric`, never copied per function.
- **A key never changes** once a database has it: records and goals point at the
  row, and the goal import and EXPA sync find metrics by key. Fix a label instead.
- **Inactive means "not typed into Tracking"**, not "unused". EXPA and SONA numbers
  are inactive so nobody types them in by hand, but they have goals and are shown
  on the Data page.
- **Owners**: a number several functions see can be owned by one role (see
  `FunctionMetric` in `app/models/kpi.py`). Only EXPA numbers have owners here.
- **Insert-only.** A key already in the database is skipped entirely: its label,
  description, links and active flag stay as an admin left them. So re-running
  `make seed` is safe, and changing a seeded metric on existing databases is an
  admin edit (or a data migration), not an edit here.
- The three placeholder KPIs from the first seed (`ol_signups`, `ep_interviews`,
  `eps_matched`) are deactivated, never deleted: rows may point at them.

Run with `make seed` (after `seed_lookups`, since metrics link to functions).
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.attribute import (
    Attribute,
    AttributeAppliesTo,
    AttributeDataType,
    MetricAggregation,
)
from app.models.kpi import HomeChartDefault
from app.models.org import Function
from app.repositories.attribute import deactivate_attribute
from app.repositories.kpi import set_home_chart_default, set_metric_functions


@dataclass(frozen=True)
class MetricSeed:
    """One catalog entry. `functions` and `owners` are function keys."""

    key: str
    label: str
    description: str
    functions: tuple[str, ...]
    owners: tuple[str, ...] = ()
    unit: str = "count"
    aggregation: MetricAggregation = MetricAggregation.SUM
    # False for numbers nobody types into Tracking (EXPA, SONA).
    active: bool = True
    min: float | None = 0
    max: float | None = None

    @property
    def category(self) -> str:
        """The heading it's grouped under (see CATEGORIES below); "" if none."""
        return CATEGORY_OF.get(self.key, "")


# --- Headings --------------------------------------------------------------------
# The heading each metric is grouped under in Tracking and Set goals (stored in
# `attribute.category`). Kept in one place so the list of headings stays short; a
# test pins it, because a typo would quietly make a heading of its own. Migration
# 0007 holds a frozen copy for databases seeded before headings existed.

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
CATEGORY_OF: dict[str, str] = {key: name for name, keys in CATEGORIES.items() for key in keys}

# --- Function groups ----------------------------------------------------------
# LCs name the same work differently, so a metric links to every naming variant.

EXCHANGE = ("ogx", "ogv", "ogta", "ogte")
# oGX overarches the products; for oGV numbers, oGX or oGV is the exchange owner.
GV_EXCHANGE = ("ogx", "ogv")
# Every marketing naming variant. MKT is the generic name, so it gets everything.
MARKETING = ("bnm", "mac", "mkt", "events", "pm", "dm")
DIGITAL = ("bnm", "mac", "dm", "mkt")
EVENTS = ("bnm", "events", "pm", "mkt")

_EXPA_NOTE = "From EXPA, synced automatically. Not typed in."
_EXCHANGE_CHAT = (
    "An exchange chat is a meeting with a potential EP to explain the exchange "
    "products and recommend projects."
)


def _expa(
    key: str,
    label: str,
    functions: tuple[str, ...],
    owners: tuple[str, ...],
    *,
    unit: str = "count",
    aggregation: MetricAggregation = MetricAggregation.SUM,
) -> MetricSeed:
    return MetricSeed(
        key=key,
        label=label,
        description=_EXPA_NOTE,
        functions=functions,
        owners=owners,
        unit=unit,
        aggregation=aggregation,
        active=False,
    )


def _nps(key: str, label: str, description: str, functions: tuple[str, ...]) -> MetricSeed:
    """An NPS lag measure: averaged, -100 to 100, reported through SONA."""
    return MetricSeed(
        key=key,
        label=label,
        description=description,
        functions=functions,
        unit="score",
        aggregation=MetricAggregation.AVERAGE,
        active=False,
        min=-100,
        max=100,
    )


def _sona(key: str, label: str, description: str, functions: tuple[str, ...]) -> MetricSeed:
    """A monthly lag measure an LC reports through SONA, not Tracking."""
    return MetricSeed(
        key=key, label=label, description=description, functions=functions, active=False
    )


METRICS: list[MetricSeed] = [
    # --- Exchange lead measures ------------------------------------------------
    MetricSeed(
        "initial_contact",
        "Initial Contact",
        "Initial contacts completed with potential EPs this week.",
        EXCHANGE,
    ),
    MetricSeed(
        "final_contact",
        "Final Contact",
        "Final contacts completed with potential EPs this week.",
        EXCHANGE,
    ),
    MetricSeed(
        "ec_booked",
        "Exchange Chats Booked",
        "Exchange chats booked this week, counted when booked even if the chat happens "
        "later. " + _EXCHANGE_CHAT,
        EXCHANGE,
    ),
    MetricSeed(
        "ec_sat",
        "Exchange Chats Sat",
        "Exchange chats that took place this week. " + _EXCHANGE_CHAT,
        EXCHANGE,
    ),
    MetricSeed("ir_calls", "IR Calls Sat", "IR calls that took place this week.", EXCHANGE),
    # --- Marketing lead measures (digital) -------------------------------------
    MetricSeed(
        "accounts_engaged",
        "Accounts Engaged",
        "Accounts engaged this week.",
        DIGITAL,
    ),
    MetricSeed(
        "national_socials_contribution",
        "National Social Media Contribution",
        "Posts made for national accounts this week.",
        DIGITAL,
    ),
    MetricSeed(
        "posts_created",
        "Posts Created",
        "Every post you made this week, for any account (e.g. designed in Canva). Posts "
        "for national accounts also count under National Social Media Contribution.",
        MARKETING,
    ),
    MetricSeed("newsletters_sent", "Newsletters", "Newsletters sent out this week.", DIGITAL),
    MetricSeed("faculty_contacts", "Faculty Contacts", "Contacts with faculty this week.", DIGITAL),
    MetricSeed("brevo_emails", "Brevo Emails Sent", "Brevo emails sent this week.", DIGITAL),
    MetricSeed(
        "instagram_followers",
        "Instagram Followers",
        "The LC's Instagram follower count at the end of the week.",
        DIGITAL,
        unit="people",
        aggregation=MetricAggregation.LATEST,
    ),
    # --- Marketing lead measures (events) --------------------------------------
    MetricSeed("event_su", "Event Sign Ups", "Sign-ups for events this week.", EVENTS),
    MetricSeed(
        "event_attendance",
        "Event Attendance",
        "People who attended events this week.",
        EVENTS,
    ),
    MetricSeed(
        "event_nps",
        "Event NPS",
        "The NPS of events held this week, from -100 to 100. Averaged over time, never added up.",
        EVENTS,
        unit="score",
        aggregation=MetricAggregation.AVERAGE,
        min=-100,
        max=100,
    ),
    MetricSeed("events_run", "Events Run", "Events that took place this week.", EVENTS),
    MetricSeed(
        "lecturers_contacted",
        "Lecturers Contacted",
        "Lecturers contacted this week.",
        EVENTS,
    ),
    MetricSeed(
        "lecture_bashes",
        "Lecture Bashes",
        "Lecture bashes completed this week.",
        EVENTS,
    ),
    MetricSeed(
        "hours_stalling",
        "Hours of Stalling",
        "Hours spent stalling this week.",
        EVENTS,
        unit="hours",
    ),
    MetricSeed("stalls", "Stalls", "Stalls run by the LC this week.", EVENTS),
    # --- BD lead measures ------------------------------------------------------
    MetricSeed("bd_lead_gen", "Lead Gen", "Lead gens this week.", ("bd",)),
    MetricSeed("bd_lead_gen_fu", "Lead Gen Follow Up", "Lead gen follow-ups this week.", ("bd",)),
    MetricSeed("bd_lead_con", "Lead Con", "Lead cons this week.", ("bd",)),
    MetricSeed("bd_meeting", "Meetings", "Meetings with partners this week.", ("bd",)),
    MetricSeed("bd_meeting_fu", "Follow-up meetings", "Follow-up meetings this week.", ("bd",)),
    MetricSeed(
        "bd_partner_showcase",
        "BD Partner Showcasing Activities on National Platform",
        "Partner showcasing activities on national platforms this week.",
        ("bd",),
    ),
    # --- ER lead measures (ER and BD target different partner markets) ---------
    MetricSeed("er_lead_gen", "Lead Gen", "Lead gens this week.", ("er",)),
    MetricSeed("er_lead_gen_fu", "Lead Gen Follow Up", "Lead gen follow-ups this week.", ("er",)),
    MetricSeed("er_lead_con", "Lead Con", "Lead cons this week.", ("er",)),
    MetricSeed("er_meeting", "Meetings", "Meetings with partners this week.", ("er",)),
    MetricSeed("er_meeting_fu", "Follow-up meetings", "Follow-up meetings this week.", ("er",)),
    MetricSeed(
        "er_partner_showcase",
        "ER Partner Showcasing Activities on National Platform",
        "Partner showcasing activities on national platforms this week.",
        ("er",),
    ),
    # --- Lag measures from the goal sheet, reported through SONA ----------------
    MetricSeed(
        "total_revenue",
        "Total Revenue",
        "The LC's total revenue for the month, in AUD.",
        ("fng",),
        unit="AUD",
        active=False,
    ),
    MetricSeed(
        "hr_size",
        "HR Size",
        "Active members in the LC at the end of the month.",
        ("mx", "president"),
        unit="people",
        aggregation=MetricAggregation.LATEST,
        active=False,
    ),
    _sona("new_contracts", "New Contracts", "New partner contracts signed this month.", ("bd",)),
    _sona(
        "bd_reraise_contracts",
        "Reraise Contracts",
        "Existing partner contracts renewed this month.",
        ("bd",),
    ),
    MetricSeed(
        "bd_revenue",
        "BD Revenue",
        "Revenue from BD partners this month, in AUD.",
        ("bd",),
        unit="AUD",
        active=False,
    ),
    _nps("bd_partner_nps", "Partner NPS", "NPS from BD partners this month.", ("bd",)),
    _nps("bd_delegate_nps", "Delegate NPS", "NPS from delegates at BD events this month.", ("bd",)),
    _sona("er_new_mous", "New MoUs", "New MoUs signed this month.", ("er",)),
    _sona("er_reraise_mous", "Reraise MoUs", "Existing MoUs renewed this month.", ("er",)),
    _nps("er_partner_nps", "Partner NPS", "NPS from ER partners this month.", ("er",)),
    _nps("er_delegate_nps", "Delegate NPS", "NPS from delegates at ER events this month.", ("er",)),
    # --- EXPA numbers (owned: only the owning role's goals count) --------------
    # EOIs are marketing's output; OPENs onward are exchange's (oGX or oGV).
    _expa("expa_eoi", "EOIs", MARKETING + GV_EXCHANGE, MARKETING),
    _expa("expa_ogv_open", "oGV Opens", MARKETING + GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_applied", "oGV Applications", MARKETING + GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_accepted", "oGV Accepted", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_approved", "oGV Approved", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_approval_broken", "oGV Approvals Broken", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_realised", "oGV Realised", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_realisation_broken", "oGV Realisations Broken", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_finished", "oGV Finished", GV_EXCHANGE, GV_EXCHANGE),
    _expa("expa_ogv_completed", "oGV Completed", GV_EXCHANGE, GV_EXCHANGE),
    _expa(
        "expa_ogv_pt_open_app",
        "Process Time Open→App",
        GV_EXCHANGE,
        GV_EXCHANGE,
        unit="days",
        aggregation=MetricAggregation.AVERAGE,
    ),
    _expa(
        "expa_ogv_pt_app_acc",
        "Process Time App→Acc",
        GV_EXCHANGE,
        GV_EXCHANGE,
        unit="days",
        aggregation=MetricAggregation.AVERAGE,
    ),
    _expa(
        "expa_ogv_pt_acc_apd",
        "Process Time Acc→Apd",
        GV_EXCHANGE,
        GV_EXCHANGE,
        unit="days",
        aggregation=MetricAggregation.AVERAGE,
    ),
]

# Function key -> the metric its Home chart shows first (the template's "Y").
HOME_DEFAULTS: dict[str, str] = {
    **{function: "ec_sat" for function in EXCHANGE},
    **{function: "accounts_engaged" for function in DIGITAL},
    "events": "event_attendance",
    "pm": "event_attendance",
    "bd": "bd_lead_con",
    "er": "er_lead_con",
}

RETIRED_PLACEHOLDERS: tuple[str, ...] = ("ol_signups", "ep_interviews", "eps_matched")


def _validation(metric: MetricSeed) -> dict[str, object]:
    rules: dict[str, object] = {}
    if metric.min is not None:
        rules["min"] = metric.min
    if metric.max is not None:
        rules["max"] = metric.max
    return rules


def _retire_placeholders(session: Session) -> None:
    stmt = select(Attribute).where(
        Attribute.key.in_(RETIRED_PLACEHOLDERS),
        Attribute.applies_to == AttributeAppliesTo.KPI,
        Attribute.active.is_(True),
    )
    for placeholder in session.execute(stmt).scalars().all():
        # A placeholder still used as a Home default (for a function with no new
        # default) would block deactivation, so clear that default first. The
        # function then shows "No data exists" until someone picks a metric.
        still_default = select(HomeChartDefault).where(
            HomeChartDefault.attribute_id == placeholder.id
        )
        for default in session.execute(still_default).scalars().all():
            set_home_chart_default(session, function_id=default.function_id, attribute=None)
        deactivate_attribute(session, attribute_id=placeholder.id)


def _insert_missing_metrics(session: Session, function_ids: dict[str, int]) -> None:
    existing = set(session.execute(select(Attribute.key)).scalars())
    for metric in METRICS:
        if metric.key in existing:
            continue  # insert-only: never overwrite what an admin has changed
        attribute = Attribute(
            key=metric.key,
            label=metric.label,
            description=metric.description,
            applies_to=AttributeAppliesTo.KPI,
            data_type=AttributeDataType.NUMBER,
            unit=metric.unit,
            validation=_validation(metric),
            aggregation=metric.aggregation,
            active=metric.active,
            category=metric.category or None,
        )
        session.add(attribute)
        session.flush()
        set_metric_functions(
            session,
            attribute,
            [function_ids[key] for key in metric.functions],
            owner_ids=[function_ids[key] for key in metric.owners],
        )


def _set_home_defaults(session: Session, function_ids: dict[str, int]) -> None:
    """Set a function's default when it has none, or when its default is inactive
    or an old placeholder. Never replace any other default: an admin may have
    picked it."""
    for function_key, metric_key in HOME_DEFAULTS.items():
        function_id = function_ids[function_key]
        current = session.get(HomeChartDefault, function_id)
        if current is not None:
            current_metric = session.get(Attribute, current.attribute_id)
            replaceable = (
                current_metric is None
                or not current_metric.active
                or current_metric.key in RETIRED_PLACEHOLDERS
            )
            if not replaceable:
                continue
        metric = session.execute(select(Attribute).where(Attribute.key == metric_key)).scalar_one()
        set_home_chart_default(session, function_id=function_id, attribute=metric)


def seed_metric_catalog(session: Session) -> None:
    """Insert missing metrics with their links and owners, set the Home chart
    defaults, then retire the placeholders. Flushes but doesn't commit.

    The order matters: a metric that is still a Home default can't be deactivated,
    so the defaults move off the placeholders before they are retired."""
    function_ids = {f.key: f.id for f in session.execute(select(Function)).scalars()}
    _insert_missing_metrics(session, function_ids)
    _set_home_defaults(session, function_ids)
    _retire_placeholders(session)
    session.flush()


def main() -> None:
    with SessionLocal() as session:
        seed_metric_catalog(session)
        session.commit()


if __name__ == "__main__":
    main()

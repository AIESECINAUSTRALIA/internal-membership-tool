"""Fill an empty database with the fictional demo (MVP task 1.7): `make seed-demo`.

What it creates (the shape is decided in `demo_plan.py`):

- 8 LCs and the MC, with their EXPA office ids and short codes, and the terms
  26.1, 26.2, 27.1, 27.2 (LC) and MC 2026/27 (MC);
- about 105 fictional people, at `@demo.invalid`, with memberships and MU's teams;
- weekly KPI records from the week of 1 June 2026 to last week;
- function, team and member goals for MU.

Rules a maintainer needs to know:

- **Every write goes through a repository function** (`add_member`, `create_team`,
  `record_kpi`, `set_goal`), so the same permission, validation and audit rules
  apply as in the app. The one exception is the first MC President: adding anyone
  needs an actor with permission, so that person and membership are inserted
  directly and audit-logged as `seed.bootstrap`.
- **It refuses to run twice.** If any `@demo.invalid` person exists, it stops with
  `START_OVER_MESSAGE`. There is no `--reset`: the audit log is append-only and
  people are never hard-deleted, so the way to start over is a fresh local database.
- **LCs and terms are reused** if they exist (matched by short code or name, and by
  name), so it also works on a database that already has the real LCs.
- **Presenters** come from `presenters.local.csv` (see `presenters.py`). They are
  real people: never commit that file.
"""

import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from random import Random

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import record_audit
from app.core.permissions import MembershipContext
from app.core.weeks import Week, week_of, weeks_between
from app.db.session import SessionLocal
from app.models.attribute import Attribute, AttributeAppliesTo, MetricAggregation
from app.models.exchange import ExpaCount
from app.models.kpi import KpiSource
from app.models.membership import Membership, Team
from app.models.org import LC, Function, LCType, Position, Term
from app.models.person import Person, PersonStatus
from app.repositories.exchange import CountRow, MonthlyRow, replace_counts, replace_monthly
from app.repositories.kpi import metrics_for_function, month_starts, record_kpi
from app.repositories.lc import create_lc
from app.repositories.membership import add_member, build_membership_context
from app.repositories.reporting import set_goal
from app.repositories.team import create_team
from app.seeds.demo_plan import (
    BASE_RATES,
    DEMO_EMAIL_DOMAIN,
    HISTORY_START,
    LCS,
    MC_TERM,
    TERM_26_2,
    TERM_27_1,
    TERMS,
    DemoPerson,
    DemoTerm,
    build_roster,
    weekly_value,
)
from app.seeds.presenters import PRESENTERS_FILE, Presenter, read_presenters
from app.services.expa_analytics import ALL, PROCESS_MEASURES, PRODUCTS

START_OVER_MESSAGE = (
    "Demo data is already here. To start over locally: "
    "docker compose down -v && make bootstrap && make seed-demo"
)

# Who records KPIs. MU: members and TLs of these functions record every week.
MU_TRACKING_FUNCTIONS = ("ogv", "ogta", "bnm", "bd", "er")
# Other LCs: members record two metrics of their function.
OTHER_LC_METRICS = {
    "ogv": ("ec_sat", "initial_contact"),
    "bnm": ("accounts_engaged", "posts_created"),
}
# A function with many metrics (BnM has 15): each person tracks this many of them,
# as marketing people specialise. Keeps the demo near 6,000 records.
METRICS_PER_PERSON = 6
# A running total for the LC's account, not one person's weekly work: not recorded.
NOT_RECORDED = frozenset({"instagram_followers"})
SELF_RECORDED_CHANCE = 0.7
MEMBER_GOAL_CHANCE = 0.5
GOAL_UPLIFT = (1.1, 1.2)


@dataclass
class DemoSummary:
    lcs: int = 0
    people: int = 0
    memberships: int = 0
    records: int = 0
    goals: int = 0
    # Weekly EXPA rows made up for the Data page (0 when real EXPA numbers were stored).
    exchange_rows: int = 0


def demo_data_present(session: Session, email_domain: str = DEMO_EMAIL_DOMAIN) -> bool:
    """True if any person has an email at `email_domain` (the demo's marker)."""
    stmt = select(Person.id).where(Person.aiesec_email.like(f"%@{email_domain}")).limit(1)
    return session.execute(stmt).first() is not None


def _refuse_if_present(session: Session, email_domain: str = DEMO_EMAIL_DOMAIN) -> None:
    if demo_data_present(session, email_domain):
        raise SystemExit(START_OVER_MESSAGE)


class _DemoWriter:
    """Holds the lookups and indexes the steps of `seed_demo` share."""

    def __init__(self, session: Session, rng: Random, email_domain: str, rng_seed: int) -> None:
        self.session = session
        self.rng = rng
        self.rng_seed = rng_seed
        self.email_domain = email_domain
        self.summary = DemoSummary()
        self.lcs: dict[str, LC] = {}
        self.terms: dict[str, Term] = {}
        self.positions = {p.key: p for p in session.execute(select(Position)).scalars()}
        self.functions = {f.key: f for f in session.execute(select(Function)).scalars()}
        self.metrics = {
            a.key: a
            for a in session.execute(
                select(Attribute).where(Attribute.applies_to == AttributeAppliesTo.KPI)
            ).scalars()
        }
        self.actor: list[MembershipContext] = []
        # (email, function key, term name) -> membership
        self.memberships: dict[tuple[str, str | None, str], Membership] = {}
        # (team name, term name) -> team
        self.teams: dict[tuple[str, str], Team] = {}
        # Who records for a member who doesn't: (team name, term name) -> the TL's
        # membership, and (LC code, function key, term name) -> the LCVP's.
        self.team_leaders: dict[tuple[str, str], Membership] = {}
        self.lcvps: dict[tuple[str, str | None, str], Membership] = {}

    # --- 1. LCs and terms -------------------------------------------------------

    def ensure_lcs_and_terms(self) -> None:
        for demo_lc in LCS:
            lc = self.session.execute(
                select(LC).where((LC.short_code == demo_lc.short_code) | (LC.name == demo_lc.name))
            ).scalar_one_or_none()
            if lc is None:
                lc = create_lc(
                    self.session,
                    name=demo_lc.name,
                    lc_type=LCType.MC if demo_lc.is_mc else LCType.LC,
                    state=demo_lc.state,
                )
            # No setter exists for these yet; set them on the row (MVP doc section 3).
            lc.short_code = lc.short_code or demo_lc.short_code
            lc.expa_office_id = lc.expa_office_id or demo_lc.expa_office_id
            self.lcs[demo_lc.short_code] = lc
        self.summary.lcs = len(self.lcs)

        for demo_term in TERMS:
            term = self.session.execute(
                select(Term).where(Term.name == demo_term.name)
            ).scalar_one_or_none()
            if term is None:
                term = Term(
                    name=demo_term.name,
                    start_date=demo_term.start,
                    end_date=demo_term.end,
                    level=demo_term.level,
                )
                self.session.add(term)
            # A reused term with no level would let LC and MC terms mix again.
            term.level = term.level or demo_term.level
            self.terms[demo_term.name] = term
        self.session.flush()

    # --- 2. The first MC President ----------------------------------------------

    def bootstrap_mcp(self, mcp: DemoPerson) -> None:
        """Insert the MCP directly: adding anyone else needs an actor with permission."""
        person = Person(
            full_name=mcp.full_name,
            aiesec_email=mcp.email,
            join_date=MC_TERM.start,
            status=PersonStatus.ACTIVE,
        )
        self.session.add(person)
        self.session.flush()
        membership = Membership(
            person_id=person.id,
            lc_id=self.lcs["MC"].id,
            position_id=self.positions["mcp"].id,
            function_id=None,
            term_id=self.terms[MC_TERM.name].id,
            start_date=MC_TERM.start,
            end_date=MC_TERM.end,
        )
        self.session.add(membership)
        self.session.flush()
        record_audit(
            self.session,
            action="seed.bootstrap",
            resource_type="membership",
            resource_id=membership.id,
            summary=(
                "Demo seed: first MC President inserted directly, because adding "
                "anyone needs an actor with permission"
            ),
            diff={"after": {"person_id": person.id, "lc_id": membership.lc_id}},
        )
        self.memberships[(mcp.email, None, MC_TERM.name)] = membership
        self.actor = [build_membership_context(self.session, membership)]
        self.summary.memberships += 1

    # --- 3. Teams ----------------------------------------------------------------

    def create_teams(self, roster: Sequence[DemoPerson]) -> None:
        """MU's teams, once for 26.2 and once for 27.1. Reused if they exist."""
        team_functions = {p.team: p.function_key for p in roster if p.team is not None}
        mu = self.lcs["MU"]
        for term in (TERM_26_2, TERM_27_1):
            term_row = self.terms[term.name]
            for name, function_key in team_functions.items():
                assert name is not None and function_key is not None
                function_id = self.functions[function_key].id
                team = self.session.execute(
                    select(Team).where(
                        Team.lc_id == mu.id,
                        Team.function_id == function_id,
                        Team.term_id == term_row.id,
                        Team.name == name,
                    )
                ).scalar_one_or_none()
                if team is None:
                    team = create_team(
                        self.session,
                        lc_id=mu.id,
                        function_id=function_id,
                        term_id=term_row.id,
                        name=name,
                        actor_membership_id=self.actor[0].membership_id,
                    )
                self.teams[(name, term.name)] = team

    # --- 4. People ----------------------------------------------------------------

    def add(
        self,
        *,
        email: str,
        full_name: str,
        lc_code: str,
        position_key: str,
        function_key: str | None,
        term: DemoTerm,
        team: str | None = None,
    ) -> str | None:
        """Add one membership through `add_member`. Returns the rejection, or None."""
        first, _, last = full_name.partition(" ")
        lc = self.lcs[lc_code]
        team_row = self.teams.get((team, term.name)) if team else None
        result = add_member(
            self.session,
            self.actor,
            email=email,
            first_name=first,
            last_name=last or first,
            lc_id=lc.id,
            position_key=position_key,
            function_key=function_key,
            start_date=term.start,
            end_date=term.end,
            team_id=team_row.id if team_row else None,
            term_id=self.terms[term.name].id,
            confirmed_existing=True,
        )
        if result["status"] != "created":
            return str(result.get("message", result["status"]))

        function_id = self.functions[function_key].id if function_key else None
        membership = self.session.execute(
            select(Membership)
            .join(Person, Person.id == Membership.person_id)
            .where(
                Person.aiesec_email == email,
                Membership.lc_id == lc.id,
                Membership.start_date == term.start,
                Membership.function_id.is_not_distinct_from(function_id),
                Membership.position_id == self.positions[position_key].id,
            )
        ).scalar_one()
        self.memberships[(email, function_key, term.name)] = membership
        if position_key == "team_leader" and team is not None:
            self.team_leaders[(team, term.name)] = membership
        if position_key == "lcvp":
            self.lcvps[(lc_code, function_key, term.name)] = membership
        self.summary.memberships += 1
        return None

    def add_roster(self, roster: Sequence[DemoPerson]) -> None:
        for p in roster:
            if p.position_key == "mcp":
                continue  # bootstrapped
            terms = [MC_TERM] if p.lc_short_code == "MC" else [TERM_26_2]
            if p.continues:
                terms.append(TERM_27_1)
            for term in terms:
                problem = self.add(
                    email=p.email,
                    full_name=p.full_name,
                    lc_code=p.lc_short_code,
                    position_key=p.position_key,
                    function_key=p.function_key,
                    term=term,
                    team=p.team,
                )
                if problem is not None:
                    # A roster the app refuses is a bug in demo_plan.py.
                    raise RuntimeError(f"Demo roster: {p.email} ({term.name}): {problem}")

    def add_presenters(self, presenters: Sequence[Presenter]) -> None:
        for p in presenters:
            term = MC_TERM if p.lc_short_code == "MC" else TERM_27_1
            problem = self.add(
                email=p.email,
                full_name=p.full_name,
                lc_code=p.lc_short_code,
                position_key=p.position_key,
                function_key=p.function_key,
                term=term,
            )
            if problem is not None:
                # No name or email: on a deployment this ends up in the logs.
                raise SystemExit(
                    f"The {p.lc_short_code} {p.position_key} presenter can't be added: {problem}"
                )

    # --- 5. Records ---------------------------------------------------------------

    def tracked_metrics(self, roster: Sequence[DemoPerson]) -> dict[DemoPerson, list[str]]:
        """Which metrics each person records (people who don't record are left out)."""
        tracked: dict[DemoPerson, list[str]] = {}
        for p in roster:
            if p.function_key is None:
                continue
            if p.lc_short_code == "MU":
                if p.position_key not in {"member", "team_leader"}:
                    continue
                if p.function_key not in MU_TRACKING_FUNCTIONS:
                    continue
                function_id = self.functions[p.function_key].id
                keys = [
                    a.key
                    for a in metrics_for_function(self.session, function_id)
                    if a.key not in NOT_RECORDED
                ]
                if len(keys) > METRICS_PER_PERSON:
                    keys = sorted(self.rng.sample(keys, METRICS_PER_PERSON))
                tracked[p] = keys
            elif p.lc_short_code != "MC" and p.position_key == "member":
                tracked[p] = list(OTHER_LC_METRICS[p.function_key])
        return tracked

    def _leader(self, p: DemoPerson, term: DemoTerm) -> Membership:
        """Who records for `p` when they don't: their TL, or their LCVP if no team."""
        if p.team is not None and p.position_key == "member":
            return self.team_leaders[(p.team, term.name)]
        lcvp = self.lcvps.get((p.lc_short_code, p.function_key, term.name))
        if lcvp is None:
            raise RuntimeError(f"Demo roster: no leader for {p.email} in {term.name}")
        return lcvp

    def record_rng(self, email: str, metric_key: str, week: Week) -> Random:
        """A random stream for one person, metric and week.

        Each record gets its own stream rather than sharing one, so seeding a week
        later adds a week of data without changing any earlier number (and the goals
        drawn afterwards). The email's local part is used, so the test domain gives
        the same numbers as the real one. A string seed is hashed the same way on
        every run (unlike `hash()`).
        """
        local_part = email.split("@")[0]
        return Random(f"{self.rng_seed}|{local_part}|{metric_key}|{week.start.isoformat()}")

    def record_weeks(self, tracked: dict[DemoPerson, list[str]], weeks: Sequence[Week]) -> None:
        leaders: dict[tuple[str, str | None, str], Membership] = {}
        for p, keys in tracked.items():
            for week in weeks:
                # A week belongs to the membership active on its Monday.
                term = TERM_26_2 if week.start <= TERM_26_2.end else TERM_27_1
                membership = self.memberships.get((p.email, p.function_key, term.name))
                if membership is None:
                    continue  # left after 26.2
                for key in keys:
                    rng = self.record_rng(p.email, key, week)
                    value = weekly_value(rng, metric_key=key, week=week, base=BASE_RATES[key])
                    if value is None:
                        continue
                    if rng.random() < SELF_RECORDED_CHANCE:
                        source, recorder = KpiSource.SELF, membership
                    else:
                        leader_key = (p.email, p.function_key, term.name)
                        if leader_key not in leaders:
                            leaders[leader_key] = self._leader(p, term)
                        source, recorder = KpiSource.LEADER, leaders[leader_key]
                    record_kpi(
                        self.session,
                        attribute=self.metrics[key],
                        membership_id=membership.id,
                        value_number=value,
                        period_start=week.start,
                        period_end=week.end,
                        source=source,
                        recorded_by_membership_id=recorder.id,
                    )
                    self.summary.records += 1

    # --- 6. Goals (MU only) ---------------------------------------------------------

    def _monthly_typical(self, key: str, month: date, people: int) -> float:
        """A level's typical monthly actual for one metric."""
        if self.metrics[key].aggregation == MetricAggregation.AVERAGE:
            return BASE_RATES[key]
        days = (_next_month(month) - month).days
        return BASE_RATES[key] * days / 7 * people

    def _goal(self, key: str, month: date, people: int, **level: int) -> None:
        value = round(self._monthly_typical(key, month, people) * self.rng.uniform(*GOAL_UPLIFT))
        set_goal(
            self.session,
            lc_id=self.lcs["MU"].id,
            attribute=self.metrics[key],
            month=month,
            value=value,
            **level,
        )
        self.summary.goals += 1

    def set_goals(self, tracked: dict[DemoPerson, list[str]]) -> None:
        mu_people = {p: keys for p, keys in tracked.items() if p.lc_short_code == "MU"}
        for term in (TERM_26_2, TERM_27_1):
            in_term = {
                p: keys
                for p, keys in mu_people.items()
                if (p.email, p.function_key, term.name) in self.memberships
            }
            months = _months(term.start, term.end)

            # Function goals.
            for function_key in MU_TRACKING_FUNCTIONS:
                counts = Counter(
                    k for p, keys in in_term.items() if p.function_key == function_key for k in keys
                )
                function_id = self.functions[function_key].id
                for key, n in sorted(counts.items()):
                    for month in months:
                        self._goal(key, month, n, function_id=function_id)

            # Team goals.
            team_names = sorted({p.team for p in in_term if p.team is not None})
            for name in team_names:
                counts = Counter(k for p, keys in in_term.items() if p.team == name for k in keys)
                team_id = self.teams[(name, term.name)].id
                for key, n in sorted(counts.items()):
                    for month in months:
                        self._goal(key, month, n, team_id=team_id)

            # Member goals, for about half the members.
            for p, keys in in_term.items():
                if self.rng.random() >= MEMBER_GOAL_CHANCE:
                    continue
                membership_id = self.memberships[(p.email, p.function_key, term.name)].id
                for key in keys:
                    for month in months:
                        self._goal(key, month, 1, membership_id=membership_id)


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def _months(start: date, end: date) -> list[date]:
    months = []
    month = start.replace(day=1)
    while month <= end:
        months.append(month)
        month = _next_month(month)
    return months


# --- Made-up exchange numbers (MVP step 5, P15) --------------------------------------
# So a developer without an EXPA token still sees a working Data page. Only written
# when no EXPA numbers are stored at all, so they never mix with a real sync, and
# `make expa-sync` replaces them. Counts only, like the real thing.

# The funnel, in order: each stage is at most the one before it.
_DEMO_CHAIN = ("applied", "accepted", "approved", "realised", "finished", "completed")
# A typical week's GV applications per LC; GTa and GTe are much smaller (docs/expa-api.md).
_DEMO_APPLIED = {"GV": (2, 9), "GTa": (0, 2), "GTe": (0, 1)}


def demo_exchange_rows(
    lc_ids: Sequence[int], *, national_id: int, weeks: Sequence[Week], rng: Random
) -> tuple[list[CountRow], list[MonthlyRow]]:
    """Weekly funnel counts and monthly sign-ups and process times for these LCs, plus
    the national row (`national_id`, the MC) as their sum. The same `rng` seed always
    gives the same numbers."""
    counts: list[CountRow] = []
    totals: dict[tuple[date, str, str], list[int]] = {}

    def add(
        lc_id: int, week: date, product: str, stage: str, apps: int, people: int | None
    ) -> None:
        counts.append(CountRow(lc_id, week, product, stage, apps, people))
        total = totals.setdefault((week, product, stage), [0, 0])
        total[0] += apps
        total[1] += people or 0

    for lc_id in lc_ids:
        for week in weeks:
            add(lc_id, week.start, ALL, "open", rng.randint(3, 15), None)
            for product, (low, high) in _DEMO_APPLIED.items():
                value = rng.randint(low, high)
                for stage in _DEMO_CHAIN:
                    if stage != "applied":
                        value = round(value * rng.uniform(0.3, 0.9))
                    add(
                        lc_id, week.start, product, stage, value, value - rng.randint(0, value // 3)
                    )
                broken = rng.randint(0, 1)
                add(lc_id, week.start, product, "approval_broken", broken, broken)
                add(lc_id, week.start, product, "realisation_broken", 0, 0)
    for (week_start, product, stage), (apps, people) in totals.items():
        counts.append(
            CountRow(
                national_id, week_start, product, stage, apps, None if stage == "open" else people
            )
        )

    monthly: list[MonthlyRow] = []
    months = month_starts(weeks[0].start, weeks[-1].end) if weeks else []
    for month in months:
        national_sign_ups = 0
        for lc_id in lc_ids:
            sign_ups = rng.randint(20, 80)
            national_sign_ups += sign_ups
            monthly.append(MonthlyRow(lc_id, month, ALL, "sign_ups", sign_ups))
            for product in (*PRODUCTS.values(), ALL):
                for measure in PROCESS_MEASURES:
                    monthly.append(
                        MonthlyRow(lc_id, month, product, measure, round(rng.uniform(2, 20), 1))
                    )
        monthly.append(MonthlyRow(national_id, month, ALL, "sign_ups", national_sign_ups))
    return counts, monthly


def seed_exchange(
    session: Session, lcs: Sequence[LC], national: LC, weeks: Sequence[Week], rng: Random
) -> int:
    """Store made-up exchange numbers, unless any EXPA numbers are stored already.

    Returns how many weekly rows were added (0 when it left real numbers alone).
    """
    if not weeks or session.execute(select(ExpaCount.id).limit(1)).first() is not None:
        return 0
    counts, monthly = demo_exchange_rows(
        [lc.id for lc in lcs], national_id=national.id, weeks=weeks, rng=rng
    )
    # Stamped the day after the last week, so every week counts as complete.
    next_day = weeks[-1].end + timedelta(days=1)
    synced_at = datetime(next_day.year, next_day.month, next_day.day, tzinfo=UTC)
    lc_ids = {lc.id for lc in lcs} | {national.id}
    added = replace_counts(session, lc_ids, [w.start for w in weeks], counts, synced_at)
    months = {row.month for row in monthly}
    replace_monthly(session, lc_ids, months, monthly, synced_at)
    return added


def seed_demo(
    session: Session,
    *,
    today: date,
    presenters: Sequence[Presenter] = (),
    rng_seed: int = 2026,
    email_domain: str = DEMO_EMAIL_DOMAIN,
) -> DemoSummary:
    """Write the whole demo into `session`. Flushes but doesn't commit.

    `today` decides the last week recorded: the week before the one `today` is in,
    so a half-finished week is never shown as data.
    """
    rng = Random(rng_seed)
    roster = build_roster(rng, email_domain=email_domain)
    writer = _DemoWriter(session, rng, email_domain, rng_seed)

    writer.ensure_lcs_and_terms()
    writer.bootstrap_mcp(next(p for p in roster if p.position_key == "mcp"))
    writer.create_teams(roster)
    writer.add_roster(roster)

    last_week = week_of(today).previous()
    weeks = weeks_between(HISTORY_START, last_week.end) if last_week.start >= HISTORY_START else []
    tracked = writer.tracked_metrics(roster)
    writer.record_weeks(tracked, weeks)
    writer.set_goals(tracked)
    national = writer.lcs["MC"]
    exchange_lcs = [lc for code, lc in writer.lcs.items() if code != "MC" and lc.expa_office_id]
    writer.summary.exchange_rows = seed_exchange(
        session, exchange_lcs, national, weeks, Random(rng_seed + 1)
    )

    writer.add_presenters(presenters)

    writer.summary.people = len({p.email for p in roster}) + len({p.email for p in presenters})
    return writer.summary


def presenters_path() -> Path:
    """The presenters file: `PRESENTERS_FILE` if it's set, or the usual local one."""
    configured = get_settings().presenters_file
    return Path(configured) if configured else PRESENTERS_FILE


def read_presenters_for(session: Session, path: Path = PRESENTERS_FILE) -> list[Presenter]:
    """Read the presenters file, checked against this database's positions and
    functions and the demo's LCs."""
    # Not dict(result): a query result has a .keys() method, so dict() treats it
    # as a mapping and fails. Build the dict from its rows instead.
    rows = session.execute(select(Position.key, Position.level)).tuples()
    return read_presenters(
        path,
        lc_codes={lc.short_code for lc in LCS},
        position_levels={key: level for key, level in rows},
        function_keys=set(session.execute(select(Function.key)).scalars()),
    )


def main() -> None:
    started = time.monotonic()
    with SessionLocal() as session:
        _refuse_if_present(session)
        presenters = read_presenters_for(session, presenters_path())
        summary = seed_demo(session, today=date.today(), presenters=presenters)
        session.commit()
    seconds = time.monotonic() - started
    print(
        f"Demo seeded in {seconds:.1f} s: {summary.lcs} LCs, {summary.people} people, "
        f"{summary.memberships} memberships, {summary.records} records, "
        f"{summary.goals} goals ({len(presenters)} presenters), "
        f"{summary.exchange_rows} made-up EXPA rows."
    )


if __name__ == "__main__":
    main()

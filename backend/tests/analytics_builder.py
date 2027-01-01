"""A small LC, made by hand, for the Data page tests (goal vs actual, MVP step 5).

The same picture every analytics test starts from, so each test only adds what it
checks. November 2026 (2026-11-02 is a Monday):

- LCs: MU and USYD (type LC) and an MC entity (type MC, never part of "Australia").
- Functions oGV and oGTa. Metrics: `ic` (a count, used by both functions), `nps`
  (averaged) and `hr` (latest value).
- Under oGV in MU: members m1 and m2. Under oGTa in MU: team T1 (no members), team T2
  with members m3 and m4, and m5 in no team.

Goals are added by the tests that need them (`goal(...)`). Keys and labels start with
`test_an` / "Test An" so they never collide with a locally seeded database.
"""

from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.attribute import Attribute, MetricAggregation
from app.models.kpi import KpiRecord, KpiSource
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, LCType, Position, Term
from app.models.reporting import KpiGoal
from app.repositories.kpi import set_metric_functions
from tests.helpers import make_function, make_kpi_attribute, make_person, make_team

NOV = date(2026, 11, 1)
DEC = date(2026, 12, 1)
TERM_START = date(2026, 6, 1)


def position(db: Session, key: str, rank: int) -> Position:
    """The position with this key, made if the database doesn't have it (CI is unseeded)."""
    found = db.execute(select(Position).where(Position.key == key)).scalar_one_or_none()
    if found is None:
        found = Position(key=key, label=f"Test An {key}", rank=rank, active=True)
        db.add(found)
        db.flush()
    return found


@dataclass
class Builder:
    db: Session
    term: Term
    mu: LC
    usyd: LC
    mc: LC
    ogv: Function
    ogta: Function
    ic: Attribute
    nps: Attribute
    hr: Attribute
    t1: Team
    t2: Team
    m1: Membership
    m2: Membership
    m3: Membership
    m4: Membership
    m5: Membership

    def member(
        self,
        name: str,
        lc: LC,
        function: Function | None,
        *,
        position_key: str = "member",
        rank: int = 1,
        start: date = TERM_START,
        end: date | None = None,
    ) -> Membership:
        person = make_person(
            self.db, full_name=f"Test An {name}", email=f"test-an-{name.lower()}@aiesec.net"
        )
        membership = Membership(
            person_id=person.id,
            lc_id=lc.id,
            position_id=position(self.db, position_key, rank).id,
            function_id=function.id if function else None,
            term_id=self.term.id,
            start_date=start,
            end_date=end,
            is_primary=True,
        )
        self.db.add(membership)
        self.db.flush()
        return membership

    def join(
        self, team: Team, membership: Membership, start: date = TERM_START, end: date | None = None
    ) -> None:
        self.db.add(
            TeamMember(team_id=team.id, membership_id=membership.id, start_date=start, end_date=end)
        )
        self.db.flush()

    def goal(
        self,
        metric: Attribute,
        value: float,
        *,
        lc: LC | None = None,
        function: Function | None = None,
        team: Team | None = None,
        membership: Membership | None = None,
        month: date = NOV,
    ) -> None:
        """One monthly goal. Its level is whichever of function / team / membership is given."""
        lc_id = (
            lc.id
            if lc is not None
            else team.lc_id
            if team is not None
            else membership.lc_id
            if membership is not None
            else self.mu.id
        )
        self.db.add(
            KpiGoal(
                lc_id=lc_id,
                function_id=function.id if function else None,
                team_id=team.id if team else None,
                membership_id=membership.id if membership else None,
                attribute_id=metric.id,
                month=month,
                value=value,
            )
        )
        self.db.flush()

    def record(
        self,
        metric: Attribute,
        membership: Membership,
        value: float,
        monday: date,
        *,
        team: Team | None = None,
        days: int = 7,
    ) -> KpiRecord:
        """A number for the week starting `monday`, logged against `team` (the team the
        member was in when it was recorded)."""
        row = KpiRecord(
            attribute_id=metric.id,
            membership_id=membership.id,
            team_id=team.id if team else None,
            value_number=value,
            period_start=monday,
            period_end=date.fromordinal(monday.toordinal() + days - 1),
            source=KpiSource.SELF,
            recorded_by=membership.id,
            recorded_at=datetime(2026, 12, 1),
        )
        self.db.add(row)
        self.db.flush()
        return row


def build(db: Session) -> Builder:
    # Office ids are unique: free the real ones a locally seeded database already uses.
    db.execute(update(LC).values(expa_office_id=None))
    term = Term(name="Test An 26.2", start_date=TERM_START, end_date=date(2027, 5, 31))
    db.add(term)
    mu = LC(name="Test An MU", type=LCType.LC, active=True, expa_office_id=1496)
    usyd = LC(name="Test An USYD", type=LCType.LC, active=True, expa_office_id=656)
    mc = LC(name="Test An MC", type=LCType.MC, active=True, expa_office_id=1591)
    db.add_all([mu, usyd, mc])
    db.flush()
    ogv = make_function(db, key="test_an_ogv", label="Test An oGV")
    ogta = make_function(db, key="test_an_ogta", label="Test An oGTa")

    def metric(key: str, label: str, aggregation: MetricAggregation) -> Attribute:
        attribute = make_kpi_attribute(db, key=key, label=label, category="Test An")
        attribute.aggregation = aggregation
        set_metric_functions(db, attribute, [ogv.id, ogta.id])
        return attribute

    ic = metric("test_an_ic", "Test An Initial Contact", MetricAggregation.SUM)
    nps = metric("test_an_nps", "Test An NPS", MetricAggregation.AVERAGE)
    hr = metric("test_an_hr", "Test An HR Size", MetricAggregation.LATEST)
    t1 = make_team(db, lc=mu, function=ogta, term=term, name="Test An T1")
    t2 = make_team(db, lc=mu, function=ogta, term=term, name="Test An T2")

    builder = Builder(
        db=db, term=term, mu=mu, usyd=usyd, mc=mc, ogv=ogv, ogta=ogta, ic=ic, nps=nps,
        hr=hr, t1=t1, t2=t2,
        m1=None, m2=None, m3=None, m4=None, m5=None,  # type: ignore[arg-type]
    )  # fmt: skip
    builder.m1 = builder.member("M1", mu, ogv)
    builder.m2 = builder.member("M2", mu, ogv)
    builder.m3 = builder.member("M3", mu, ogta)
    builder.m4 = builder.member("M4", mu, ogta)
    builder.m5 = builder.member("M5", mu, ogta)
    builder.join(t2, builder.m3)
    builder.join(t2, builder.m4)
    return builder

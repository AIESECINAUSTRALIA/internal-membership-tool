"""The demo seed (MVP task 1.7).

The seed writes about 6,000 records, so it runs **once** for this module, inside a
transaction that is rolled back at the end, and the tests only read. They use the
`test-demo.invalid` domain, so they don't mix with a local database that already
holds the demo.
"""

from collections.abc import Generator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import engine
from app.models.kpi import KpiRecord
from app.models.membership import Membership, Team, TeamMember
from app.models.org import LC, Function, Position, Term
from app.models.person import Person
from app.models.privacy import AuditLog
from app.models.reporting import KpiGoal
from app.repositories.kpi import metrics_for_function
from app.seeds.presenters import PRESENTERS_FILE, Presenter
from app.seeds.seed_demo import (
    START_OVER_MESSAGE,
    DemoSummary,
    _refuse_if_present,
    demo_data_present,
    presenters_path,
    read_presenters_for,
    seed_demo,
)
from app.seeds.seed_metrics import seed_metric_catalog

TODAY = date(2026, 12, 10)
DOMAIN = "test-demo.invalid"
PRESENTER = Presenter("test_presenter@aiesec.net", "Test Presenter", "MU", "lcp", None)


@dataclass
class Seeded:
    session: Session
    summary: DemoSummary
    first_new_person_id: int


@pytest.fixture(scope="module")
def seeded() -> Generator[Seeded, None, None]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        before = session.execute(select(func.coalesce(func.max(Person.id), 0))).scalar_one()
        # The demo records the real metrics. CI migrates but doesn't seed, so load
        # the catalog here (on a seeded database this inserts nothing).
        seed_metric_catalog(session)
        summary = seed_demo(session, today=TODAY, presenters=[PRESENTER], email_domain=DOMAIN)
        yield Seeded(session, summary, before + 1)
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _lc(db: Session, code: str) -> LC:
    return db.execute(select(LC).where(LC.short_code == code)).scalar_one()


def _key_id(db: Session, model: type[Position] | type[Function], key: str) -> int:
    return db.execute(select(model.id).where(model.key == key)).scalar_one()


def _demo_memberships(db: Session, lc: LC) -> list[Membership]:
    return list(
        db.execute(
            select(Membership)
            .join(Person, Person.id == Membership.person_id)
            .where(Membership.lc_id == lc.id, Person.aiesec_email.like(f"%@{DOMAIN}"))
        ).scalars()
    )


def _active(m: Membership, day: date) -> bool:
    return m.start_date <= day and (m.end_date is None or m.end_date >= day)


def test_seed_creates_lcs_and_terms(seeded: Seeded) -> None:
    db = seeded.session
    expected = {
        "MU": (1496, "VIC"),
        "RMIT": (1702, "VIC"),
        "MON": (610, "VIC"),
        "UNSW": (590, "NSW"),
        "USYD": (656, "NSW"),
        "UTS": (2852, "NSW"),
        "MQ": (1534, "NSW"),
        "UWA": (671, "WA"),
        "MC": (1591, None),
    }
    for code, (office, state) in expected.items():
        lc = _lc(db, code)
        assert (lc.expa_office_id, lc.state) == (office, state), code
    assert db.execute(select(LC).where(LC.short_code == "MUR")).first() is None

    terms = {t.name: t for t in db.execute(select(Term)).scalars()}
    assert {name: terms[name].level for name in ("26.1", "26.2", "27.1", "27.2")} == dict.fromkeys(
        ("26.1", "26.2", "27.1", "27.2"), "lc"
    )
    assert terms["MC 2026/27"].level == "mc"
    assert (terms["MC 2026/27"].start_date, terms["MC 2026/27"].end_date) == (
        date(2026, 8, 1),
        date(2027, 7, 31),
    )
    assert seeded.summary.lcs == 9


def test_mc_roster(seeded: Seeded) -> None:
    db = seeded.session
    memberships = [m for m in _demo_memberships(db, _lc(db, "MC")) if _active(m, TODAY)]
    position = {p.id: p.key for p in db.execute(select(Position)).scalars()}
    function = {f.id: f.key for f in db.execute(select(Function)).scalars()}
    roles = [
        (position[m.position_id], function.get(m.function_id) if m.function_id else None)
        for m in memberships
    ]

    assert roles.count(("mcp", None)) == 1
    assert roles.count(("mcd", None)) == 3
    assert sorted(f for p, f in roles if p == "mcvp") == sorted(
        ["bd", "bnm", "ogx", "od", "mx", "fng"]
    )
    by_person: dict[int, set[str | None]] = {}
    for m, (_, f) in zip(memberships, roles, strict=True):
        by_person.setdefault(m.person_id, set()).add(f)
    assert {"mx", "fng"} in by_person.values()


def test_mu_ogv_lcvp_has_data(seeded: Seeded) -> None:
    db = seeded.session
    mu = _lc(db, "MU")
    ogv = _key_id(db, Function, "ogv")
    lcvp = _key_id(db, Position, "lcvp")
    lcvps = [
        m
        for m in _demo_memberships(db, mu)
        if m.position_id == lcvp and m.function_id == ogv and _active(m, TODAY)
    ]
    assert len(lcvps) == 1

    assert len(metrics_for_function(db, ogv)) == 5

    week_records = db.execute(
        select(func.count())
        .select_from(KpiRecord)
        .join(Membership, Membership.id == KpiRecord.membership_id)
        .where(
            Membership.lc_id == mu.id,
            Membership.function_id == ogv,
            KpiRecord.period_start == date(2026, 11, 30),
        )
    ).scalar_one()
    assert week_records > 0

    goals = db.execute(
        select(KpiGoal).where(KpiGoal.lc_id == mu.id, KpiGoal.month == date(2026, 12, 1))
    ).scalars()
    levels = {
        "function" if g.function_id == ogv else "team" if g.team_id else "member"
        for g in goals
        if g.function_id == ogv or g.team_id or g.membership_id
    }
    assert levels == {"function", "team", "member"}
    assert seeded.summary.goals > 0


def _demo_records(db: Session) -> list[tuple[KpiRecord, Membership]]:
    return list(
        db.execute(
            select(KpiRecord, Membership)
            .join(Membership, Membership.id == KpiRecord.membership_id)
            .join(Person, Person.id == Membership.person_id)
            .where(Person.aiesec_email.like(f"%@{DOMAIN}"))
        ).tuples()
    )


def test_records_belong_to_the_membership_active_on_monday(seeded: Seeded) -> None:
    db = seeded.session
    records = _demo_records(db)
    assert 4_000 <= len(records) <= 8_000
    assert seeded.summary.records == len(records)

    for record, membership in records:
        assert record.period_start.weekday() == 0
        assert (record.period_end - record.period_start).days == 6
        assert _active(membership, record.period_start)

    term_26_2 = db.execute(select(Term.id).where(Term.name == "26.2")).scalar_one()
    crossing = [m for r, m in records if r.period_start == date(2026, 11, 30)]
    assert crossing
    assert {m.term_id for m in crossing} == {term_26_2}


def test_no_records_for_the_current_week(seeded: Seeded) -> None:
    starts = [r.period_start for r, _ in _demo_records(seeded.session)]
    assert min(starts) == date(2026, 6, 1)
    assert max(starts) == date(2026, 11, 30)


def test_people_are_fictional(seeded: Seeded) -> None:
    emails = seeded.session.execute(
        select(Person.aiesec_email).where(Person.id >= seeded.first_new_person_id)
    ).scalars()
    assert {e for e in emails if not e.endswith(f"@{DOMAIN}")} == {PRESENTER.email}
    assert 95 <= seeded.summary.people <= 116


def test_presenters_get_memberships(seeded: Seeded) -> None:
    db = seeded.session
    membership = db.execute(
        select(Membership)
        .join(Person, Person.id == Membership.person_id)
        .where(Person.aiesec_email == PRESENTER.email)
    ).scalar_one()
    term = db.get(Term, membership.term_id)
    assert term is not None and term.name == "27.1"
    assert membership.lc_id == _lc(db, "MU").id
    assert _active(membership, TODAY)


def test_main_refuses_when_demo_data_exists(seeded: Seeded) -> None:
    db = seeded.session
    assert demo_data_present(db, email_domain=DOMAIN)
    assert not demo_data_present(db, email_domain="nobody-here.invalid")
    with pytest.raises(SystemExit) as exc:
        _refuse_if_present(db, email_domain=DOMAIN)
    assert str(exc.value) == START_OVER_MESSAGE


def test_main_reads_presenters_with_the_database_lookups(
    db_session: Session, tmp_path: Path
) -> None:
    """`main()` builds the presenters checks from the database. That code once
    crashed (`dict()` over a query result) because no test reached it."""
    path = tmp_path / "presenters.local.csv"
    path.write_text(
        "email,full_name,lc_short_code,position_key,function_key\n"
        "test.one@example.org,Test One,MU,lcp,\n"
    )

    assert read_presenters_for(db_session, path) == [
        Presenter("test.one@example.org", "Test One", "MU", "lcp", None)
    ]


def test_every_write_was_audited(seeded: Seeded) -> None:
    db = seeded.session
    actions = {
        a
        for (a,) in db.execute(
            select(AuditLog.action).where(
                AuditLog.action.in_(["seed.bootstrap", "membership.create", "team.create"])
            )
        )
    }
    assert actions == {"seed.bootstrap", "membership.create", "team.create"}


def test_numbers_do_not_change_when_a_week_passes(seeded: Seeded) -> None:
    """A demo rehearsed one week shows the same past numbers the next week."""
    db = seeded.session
    seed_demo(db, today=date(2026, 12, 17), email_domain="test-demo-later.invalid")

    def week_values(domain: str) -> dict[tuple[str, int], float]:
        rows = db.execute(
            select(Person.aiesec_email, KpiRecord.attribute_id, KpiRecord.value_number)
            .join(Membership, Membership.person_id == Person.id)
            .join(KpiRecord, KpiRecord.membership_id == Membership.id)
            .where(
                Person.aiesec_email.like(f"%@{domain}"),
                KpiRecord.period_start == date(2026, 11, 2),
            )
        ).tuples()
        return {(email.split("@")[0], attr): value for email, attr, value in rows}

    earlier = week_values(DOMAIN)
    assert earlier
    assert week_values("test-demo-later.invalid") == earlier


def test_every_mu_team_names_its_team_leader(seeded: Seeded) -> None:
    """Each demo team has one TL; the team must say so (`team.leader_membership_id`).

    Add member's team picker shows the leader's name, and Edit details refuses to
    move a TL who leads a team: both read this column, not the team rows.
    """
    db = seeded.session
    team_leader = _key_id(db, Position, "team_leader")
    teams = db.execute(select(Team).where(Team.lc_id == _lc(db, "MU").id)).scalars().all()

    assert teams
    for team in teams:
        assert team.leader_membership_id is not None, team.name
        leader = db.get(Membership, team.leader_membership_id)
        assert leader is not None and leader.position_id == team_leader, team.name
        in_team = db.execute(
            select(TeamMember.id).where(
                TeamMember.team_id == team.id, TeamMember.membership_id == leader.id
            )
        ).first()
        assert in_team is not None, team.name


def test_the_presenters_file_can_be_set_for_the_dev_seed_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_settings.cache_clear()
    try:
        assert presenters_path() == PRESENTERS_FILE

        monkeypatch.setenv("PRESENTERS_FILE", "/secrets/presenters.csv")
        get_settings.cache_clear()
        assert presenters_path() == Path("/secrets/presenters.csv")
    finally:
        get_settings.cache_clear()

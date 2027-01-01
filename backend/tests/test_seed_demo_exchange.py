"""Made-up exchange numbers for the demo (`seed-demo`, MVP step 5, P15).

Developers without an EXPA token still see a working Data page. The numbers only go in
when no EXPA numbers are stored at all, so they never mix with a real sync; `make
expa-sync` replaces them. Tested on the step itself, because a local database may
already hold a real sync.
"""

from datetime import date, datetime
from random import Random

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.weeks import weeks_between
from app.models.exchange import ExpaCount, ExpaMonthly
from app.seeds.seed_demo import demo_exchange_rows, seed_exchange
from app.services.expa_analytics import ALL
from tests.analytics_builder import build

WEEKS = weeks_between(date(2026, 11, 2), date(2026, 11, 29))
CHAIN = ("applied", "accepted", "approved", "realised", "finished", "completed")


def _rows():  # type: ignore[no-untyped-def]
    return demo_exchange_rows([10, 20], national_id=1, weeks=WEEKS, rng=Random(7))


def test_the_national_row_is_the_sum_of_the_lcs() -> None:
    counts, _ = _rows()
    by_lc: dict[tuple[int, date, str, str], int] = {
        (r.lc_id, r.week_start, r.product, r.stage): r.applications for r in counts
    }
    for (lc_id, week, product, stage), value in by_lc.items():
        if lc_id == 1:
            lcs = by_lc.get((10, week, product, stage), 0) + by_lc.get(
                (20, week, product, stage), 0
            )
            assert value == lcs


def test_the_funnel_never_grows_down_the_stages() -> None:
    counts, _ = _rows()
    cells = {(r.lc_id, r.week_start, r.product, r.stage): r for r in counts}
    for (lc_id, week, product, stage), row in cells.items():
        if stage in CHAIN[1:]:
            before = cells[(lc_id, week, product, CHAIN[CHAIN.index(stage) - 1])]
            assert row.applications <= before.applications
        if row.people is not None:
            assert row.people <= row.applications
    assert any(r.product == "GV" and r.applications > 0 for r in counts)
    assert all(r.product == ALL for r in counts if r.stage == "open")


def test_monthly_sign_ups_and_process_times() -> None:
    _, monthly = _rows()
    sign_ups = [m for m in monthly if m.measure == "sign_ups"]
    assert {m.lc_id for m in sign_ups} == {1, 10, 20}
    assert all(m.month == date(2026, 11, 1) for m in monthly)


def test_the_same_seed_gives_the_same_numbers() -> None:
    assert _rows() == _rows()


def test_numbers_go_in_when_none_are_stored(db_session: Session) -> None:
    b = build(db_session)
    db_session.execute(delete(ExpaCount))
    db_session.execute(delete(ExpaMonthly))

    added = seed_exchange(db_session, [b.mu, b.usyd], b.mc, WEEKS, Random(7))

    assert added > 0
    stored = set(db_session.execute(select(ExpaCount.lc_id)).scalars())
    assert stored == {b.mu.id, b.usyd.id, b.mc.id}


def test_synced_numbers_are_left_alone(db_session: Session) -> None:
    b = build(db_session)
    db_session.execute(delete(ExpaCount))
    db_session.add(
        ExpaCount(
            lc_id=b.mu.id, week_start=WEEKS[0].start, product="GV", stage="applied",
            applications=3, people=3, synced_at=datetime(2026, 12, 1),
        )
    )  # fmt: skip
    db_session.flush()

    assert seed_exchange(db_session, [b.mu], b.mc, WEEKS, Random(7)) == 0
    assert db_session.execute(select(func.count()).select_from(ExpaCount)).scalar_one() == 1

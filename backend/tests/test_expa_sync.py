"""`make expa-sync`: copying EXPA's exchange numbers into the database (MVP step 4).

EXPA is replaced by `httpx.MockTransport` serving the fixtures in tests/fixtures/expa
(the real shape, made-up numbers), so the real client's parsing runs too.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.exchange import ExpaCount, ExpaMonthly
from app.models.org import LC, LCType, Term
from app.services import expa_sync
from app.services.expa_analytics import ALL, ExpaAnalyticsClient, ExpaAnalyticsError
from app.services.expa_sync import default_range, sync

FIXTURES = Path(__file__).parent / "fixtures" / "expa"
TOKEN = "secret-sync-token-456"
TODAY = date(2026, 12, 23)  # a Wednesday
# Two whole weeks and the current, partial one: 7 Dec – 23 Dec.
START, END = date(2026, 12, 7), date(2026, 12, 31)


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


class Expa:
    """A pretend EXPA that records its calls and can fail on the n-th funnel call."""

    def __init__(self, fail_on_funnel_call: int | None = None) -> None:
        self.funnel_calls: list[str] = []
        self.month_calls: list[tuple[str, str | None]] = []
        self.fail_on = fail_on_funnel_call

    def handler(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "performance_v3[office_id]" in params:
            self.funnel_calls.append(params["start_date"])
            if self.fail_on == len(self.funnel_calls):
                return httpx.Response(500, json={})
            return httpx.Response(200, json=_fixture("performance_v3_week"))
        self.month_calls.append((params["conversion_v2[office_id]"], params.get("programmes[]")))
        return httpx.Response(200, json=_fixture("conversion_v2_month"))

    def client(self) -> ExpaAnalyticsClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler))
        return ExpaAnalyticsClient(TOKEN, "https://analytics.example.org/analyze.json", http)


@pytest.fixture
def offices(db_session: Session) -> dict[str, LC]:
    """The MC and two LCs with the fixture's office ids. Other LCs' office ids are
    cleared (inside the test's transaction) so only these take part."""
    db_session.execute(update(LC).values(expa_office_id=None))
    made = {}
    for code, name, office, lc_type in (
        ("TMC", "Test Sync MC", 1591, LCType.MC),
        ("TMU", "Test Sync MU", 1496, LCType.LC),
        ("TSY", "Test Sync USYD", 656, LCType.LC),
    ):
        lc = LC(name=name, type=lc_type, active=True, expa_office_id=office, short_code=code)
        db_session.add(lc)
        made[code] = lc
    db_session.flush()
    return made


def _applications(db: Session, lc: LC, product: str, stage: str) -> dict[date, int]:
    rows = db.execute(
        select(ExpaCount).where(
            ExpaCount.lc_id == lc.id, ExpaCount.product == product, ExpaCount.stage == stage
        )
    ).scalars()
    return {row.week_start: row.applications for row in rows}


def _total_rows(db: Session) -> tuple[int, int]:
    counts = db.execute(select(func.count()).select_from(ExpaCount)).scalar_one()
    monthly = db.execute(select(func.count()).select_from(ExpaMonthly)).scalar_one()
    return counts, monthly


def _run(db: Session, expa: Expa, **kwargs: Any) -> expa_sync.SyncSummary:
    return sync(
        db, expa.client(), start=START, end=END, today=TODAY, progress=lambda _: None, **kwargs
    )


def test_sync_stores_every_lc_week_and_australia(
    db_session: Session, offices: dict[str, LC]
) -> None:
    summary = _run(db_session, Expa())

    weeks = {date(2026, 12, 7): 12, date(2026, 12, 14): 12, date(2026, 12, 21): 12}
    assert _applications(db_session, offices["TMU"], "GV", "applied") == weeks
    assert _applications(db_session, offices["TMU"], "GTa", "applied")[date(2026, 12, 7)] == 2
    assert _applications(db_session, offices["TMU"], ALL, "open")[date(2026, 12, 7)] == 7
    # The MC's row is EXPA's national total.
    assert _applications(db_session, offices["TMC"], "GV", "applied")[date(2026, 12, 7)] == 40
    assert (summary.weeks, summary.months, summary.lcs) == (3, 1, 2)


def test_an_lc_missing_from_a_week_gets_zeros(db_session: Session, offices: dict[str, LC]) -> None:
    """USYD's block has only applied and opens: every other cell is stored as 0, so
    numbers from an earlier sync can't linger."""
    _run(db_session, Expa())

    assert _applications(db_session, offices["TSY"], "GV", "approved") == {
        date(2026, 12, 7): 0,
        date(2026, 12, 14): 0,
        date(2026, 12, 21): 0,
    }
    # 3 products × 8 stages + opens, for each of the 3 weeks.
    stored = db_session.execute(
        select(func.count()).select_from(ExpaCount).where(ExpaCount.lc_id == offices["TSY"].id)
    ).scalar_one()
    assert stored == 25 * 3


def test_offices_without_an_lc_are_skipped_and_counted(
    db_session: Session, offices: dict[str, LC]
) -> None:
    summary = _run(db_session, Expa())

    assert summary.skipped_offices == 1  # 2460, EXPA's "MC Australia" typed LC
    assert summary.missing_lcs == []


def test_an_lc_expa_never_mentions_is_reported(db_session: Session, offices: dict[str, LC]) -> None:
    lost = LC(name="Test Sync Lost", type=LCType.LC, active=True, expa_office_id=99999)
    lost.short_code = "TLO"
    db_session.add(lost)
    db_session.flush()

    summary = _run(db_session, Expa())

    assert summary.missing_lcs == ["TLO"]
    assert _applications(db_session, lost, "GV", "applied")[date(2026, 12, 7)] == 0


def test_resync_replaces(db_session: Session, offices: dict[str, LC]) -> None:
    _run(db_session, Expa())
    first = _total_rows(db_session)
    _run(db_session, Expa())

    assert _total_rows(db_session) == first


def test_one_bad_call_writes_nothing(db_session: Session, offices: dict[str, LC]) -> None:
    before = _total_rows(db_session)

    with pytest.raises(ExpaAnalyticsError):
        _run(db_session, Expa(fail_on_funnel_call=3))

    assert _total_rows(db_session) == before


def test_dry_run_writes_nothing_and_reports(db_session: Session, offices: dict[str, LC]) -> None:
    before = _total_rows(db_session)

    summary = _run(db_session, Expa(), dry_run=True)

    assert summary.dry_run
    assert summary.weeks == 3
    assert _total_rows(db_session) == before


def test_future_weeks_are_not_fetched(db_session: Session, offices: dict[str, LC]) -> None:
    expa = Expa()
    _run(db_session, expa)

    # 28 Dec starts after today (23 Dec): not asked for.
    assert expa.funnel_calls == ["2026-12-07", "2026-12-14", "2026-12-21"]


def test_monthly_stores_sign_ups_and_times_per_product(
    db_session: Session, offices: dict[str, LC]
) -> None:
    expa = Expa()
    _run(db_session, expa)

    # Each office (MC included): all products, then GV, GTa, GTe.
    assert len(expa.month_calls) == 3 * 4
    assert set(expa.month_calls) == {
        (office, programme)
        for office in ("1591", "1496", "656")
        for programme in (None, "7", "8", "9")
    }
    rows = db_session.execute(
        select(ExpaMonthly).where(ExpaMonthly.lc_id == offices["TMU"].id)
    ).scalars()
    stored = {(r.product, r.measure): r.value for r in rows}
    assert stored[(ALL, "sign_ups")] == 14
    assert stored[("GTa", "open_to_applied")] == pytest.approx(3.5)
    assert stored[(ALL, "applied_to_accepted")] is None  # EXPA's 0.0 = no data
    assert ("GV", "sign_ups") not in stored  # sign-ups aren't per product


def _term(start: date, end: date, level: str | None) -> Term:
    return Term(name=f"t{start}", start_date=start, end_date=end, level=level)


def test_default_range_is_previous_and_current_lc_term() -> None:
    terms = [
        _term(date(2025, 12, 1), date(2026, 5, 31), "lc"),
        _term(date(2026, 6, 1), date(2026, 11, 30), "lc"),
        _term(date(2026, 12, 1), date(2027, 5, 31), "lc"),
        _term(date(2026, 8, 1), date(2027, 7, 31), "mc"),  # MC terms are ignored
    ]

    assert default_range(terms, TODAY) == (date(2026, 6, 1), TODAY)


def test_default_range_with_only_a_current_term_starts_there() -> None:
    terms = [_term(date(2026, 12, 1), date(2027, 5, 31), None)]

    assert default_range(terms, TODAY) == (date(2026, 12, 1), TODAY)


def test_default_range_without_a_current_term_is_none() -> None:
    assert default_range([], TODAY) is None


def test_main_without_a_token_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("EXPA_ACCESS_TOKEN", "")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert expa_sync.main(["--from", "2026-12-07"]) == 1
    finally:
        get_settings.cache_clear()

    out = capsys.readouterr().out
    assert "EXPA_ACCESS_TOKEN is not set" in out
    assert "Traceback" not in out


def test_main_output_has_no_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Even when EXPA refuses the token, the message names the problem, not the token."""
    monkeypatch.setenv("EXPA_ACCESS_TOKEN", TOKEN)
    monkeypatch.setattr(
        expa_sync,
        "_http_client",
        lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401))),
    )

    # Not the database's LCs (CI's database isn't seeded): just the first EXPA call.
    def first_call_only(session: Session, client: ExpaAnalyticsClient, **_: Any) -> None:
        client.funnel(1591, START, START)

    monkeypatch.setattr(expa_sync, "sync", first_call_only)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert expa_sync.main(["--from", "2026-12-07", "--to", "2026-12-13", "--dry-run"]) == 1
    finally:
        get_settings.cache_clear()

    out = capsys.readouterr().out
    assert "HTTP 401" in out
    assert TOKEN not in out

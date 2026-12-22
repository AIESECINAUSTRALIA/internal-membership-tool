"""Importing MC's LC goals (MVP task 1.8). Loads the metric catalog and two
throwaway LCs inside the rolled-back `db_session`, so it passes on an empty CI
database too. Sheets are built in memory with made-up values."""

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attribute import Attribute
from app.models.org import LC, Function, LCType
from app.models.privacy import AuditLog
from app.models.reporting import KpiGoal
from app.repositories.reporting import set_goal
from app.seeds.goal_sheet import GoalSheet, NameEntry, SheetRow, normalise
from app.seeds.import_goals import (
    GoalImportError,
    ImportReport,
    format_report,
    import_goals,
    main,
)
from app.seeds.seed_metrics import seed_metric_catalog

YEAR = 2026
CODES = ["TGA", "TGB"]


@pytest.fixture(autouse=True)
def metric_catalog(db_session: Session) -> None:
    """The real catalog (`expa_ogv_open` and the rest). CI migrates but doesn't seed;
    on a seeded database this inserts nothing."""
    seed_metric_catalog(db_session)


@pytest.fixture
def lcs(db_session: Session) -> dict[str, LC]:
    made = {code: LC(name=f"test-goals-{code}", type=LCType.LC, short_code=code) for code in CODES}
    db_session.add_all(made.values())
    db_session.flush()
    return made


def _row(line: int, portfolio: str, metric: str, values: dict[tuple[str, int], str]) -> SheetRow:
    cells = {(code, month): "" for code in CODES for month in range(1, 13)}
    cells.update(values)
    return SheetRow(line, portfolio, metric, cells)


def _sheet(*rows: SheetRow, codes: list[str] | None = None) -> GoalSheet:
    return GoalSheet(codes or list(CODES), list(rows))


def _names(*entries: tuple[str, str, str, str | None]) -> dict[tuple[str, str], NameEntry]:
    return {
        (normalise(portfolio), normalise(metric)): NameEntry(
            line, portfolio, metric, function_key, metric_key
        )
        for line, (portfolio, metric, function_key, metric_key) in enumerate(entries, start=2)
    }


OGV_OPENS = ("oGV", "# OPENs", "ogv", "expa_ogv_open")
BNM_OPENS = ("BnM", "# GV Opens", "bnm", "expa_ogv_open")


def _import(db: Session, sheet: GoalSheet, names: dict[tuple[str, str], NameEntry]) -> ImportReport:
    return import_goals(db, sheet, names, year=YEAR, source="test.csv")


def _attribute(db: Session, key: str) -> Attribute:
    return db.execute(select(Attribute).where(Attribute.key == key)).scalar_one()


def _lc_goals(db: Session, lc: LC, key: str) -> dict[int, float]:
    goals = db.execute(
        select(KpiGoal).where(
            KpiGoal.lc_id == lc.id,
            KpiGoal.attribute_id == _attribute(db, key).id,
            KpiGoal.function_id.is_(None),
            KpiGoal.team_id.is_(None),
            KpiGoal.membership_id.is_(None),
            KpiGoal.month >= date(YEAR, 1, 1),
            KpiGoal.month <= date(YEAR, 12, 1),
        )
    ).scalars()
    return {goal.month.month: float(goal.value) for goal in goals}


def test_loads_owner_row_goals(db_session: Session, lcs: dict[str, LC]) -> None:
    row = _row(4, "oGV", "# OPENs", {("TGA", 1): "10", ("TGA", 2): "0", ("TGB", 1): "4"})

    report = _import(db_session, _sheet(row), _names(OGV_OPENS))

    assert _lc_goals(db_session, lcs["TGA"], "expa_ogv_open") == {1: 10.0}
    assert _lc_goals(db_session, lcs["TGB"], "expa_ogv_open") == {1: 4.0}
    assert report.loaded == 2
    assert report.per_lc == {"TGA": 1, "TGB": 1}


def test_non_owner_row_is_compared_not_loaded(db_session: Session, lcs: dict[str, LC]) -> None:
    owner = _row(4, "oGV", "# OPENs", {("TGA", 1): "10"})
    other = _row(5, "BnM", "# GV Opens", {("TGA", 1): "12", ("TGB", 1): "3"})

    report = _import(db_session, _sheet(owner, other), _names(OGV_OPENS, BNM_OPENS))

    assert _lc_goals(db_session, lcs["TGA"], "expa_ogv_open") == {1: 10.0}
    assert _lc_goals(db_session, lcs["TGB"], "expa_ogv_open") == {}
    tga, tgb = sorted(report.disagreements)
    assert all(word in tga for word in ("TGA", "Jan", "oGV"))
    # The owner has no goal for TGB in January but BnM has one: MC must hear about
    # it, because nothing was loaded for that month.
    assert all(word in tgb for word in ("TGB", "Jan", "no goal"))


def test_non_owner_row_without_owner_row_is_reported(
    db_session: Session, lcs: dict[str, LC]
) -> None:
    other = _row(5, "BnM", "# GV Opens", {("TGA", 1): "12"})

    report = _import(db_session, _sheet(other), _names(OGV_OPENS, BNM_OPENS))

    assert _lc_goals(db_session, lcs["TGA"], "expa_ogv_open") == {}
    assert len(report.not_loaded) == 1
    assert "line 5" in report.not_loaded[0]


def test_unknown_rows_are_reported_never_guessed(db_session: Session, lcs: dict[str, LC]) -> None:
    unknown = _row(4, "TM", "# MX Applicants", {("TGA", 1): "5"})
    on_purpose = _row(5, "oGV", "APL per oGV member", {("TGA", 1): "2"})
    names = _names(("oGV", "APL per oGV member", "ogv", None))

    report = _import(db_session, _sheet(unknown, on_purpose), names)

    assert len(report.unknown_rows) == 1
    assert "# MX Applicants" in report.unknown_rows[0]
    assert report.skipped_on_purpose == 1
    assert report.loaded == 0
    count = db_session.execute(
        select(func.count()).select_from(KpiGoal).where(KpiGoal.lc_id == lcs["TGA"].id)
    ).scalar_one()
    assert count == 0


def test_lc_not_in_database_is_reported(db_session: Session, lcs: dict[str, LC]) -> None:
    row = _row(4, "oGV", "# OPENs", {("TGA", 1): "10", ("ZZQ", 1): "9"})

    report = _import(db_session, _sheet(row, codes=[*CODES, "ZZQ"]), _names(OGV_OPENS))

    assert len(report.missing_lcs) == 1
    assert report.missing_lcs[0].startswith("ZZQ")
    assert report.loaded == 1


def test_reimport_replaces_and_removes(db_session: Session, lcs: dict[str, LC]) -> None:
    tga = lcs["TGA"]
    ogv_id = db_session.execute(select(Function.id).where(Function.key == "ogv")).scalar_one()
    set_goal(
        db_session,
        lc_id=tga.id,
        attribute=_attribute(db_session, "expa_ogv_open"),
        month=date(YEAR, 2, 1),
        value=99,
        function_id=ogv_id,
    )
    names = _names(OGV_OPENS)
    _import(
        db_session, _sheet(_row(4, "oGV", "# OPENs", {("TGA", 1): "10", ("TGA", 2): "5"})), names
    )

    report = _import(db_session, _sheet(_row(4, "oGV", "# OPENs", {("TGA", 1): "15"})), names)

    assert _lc_goals(db_session, tga, "expa_ogv_open") == {1: 15.0}
    assert report.removed == 1
    function_goal = db_session.execute(
        select(KpiGoal.value).where(KpiGoal.lc_id == tga.id, KpiGoal.function_id == ogv_id)
    ).scalar_one()
    assert float(function_goal) == 99.0


def test_bad_cell_is_reported_rest_loads(db_session: Session, lcs: dict[str, LC]) -> None:
    row = _row(4, "oGV", "# OPENs", {("TGA", 1): "abc", ("TGA", 2): "3"})

    report = _import(db_session, _sheet(row), _names(OGV_OPENS))

    assert _lc_goals(db_session, lcs["TGA"], "expa_ogv_open") == {2: 3.0}
    assert len(report.bad_cells) == 1
    assert "TGA" in report.bad_cells[0] and "Jan" in report.bad_cells[0]


@pytest.mark.parametrize(
    "bad_entry",
    [
        ("PR", "#Leadgens", "er", "bd_lead_gen"),  # ER can't use a BD metric
        ("PR", "#Leadgens", "no_such_function", "er_lead_gen"),
        ("PR", "#Leadgens", "er", "no_such_metric"),
    ],
)
def test_bad_map_is_refused_before_any_write(
    db_session: Session, lcs: dict[str, LC], bad_entry: tuple[str, str, str, str]
) -> None:
    good = _row(4, "oGV", "# OPENs", {("TGA", 1): "10"})
    bad = _row(5, "PR", "#Leadgens", {("TGA", 1): "8"})

    with pytest.raises(GoalImportError, match="line 3"):
        _import(db_session, _sheet(good, bad), _names(OGV_OPENS, bad_entry))

    assert _lc_goals(db_session, lcs["TGA"], "expa_ogv_open") == {}


def test_two_loaded_rows_for_one_metric_refused(db_session: Session, lcs: dict[str, LC]) -> None:
    names = _names(OGV_OPENS, ("oGX", "# OPENs", "ogx", "expa_ogv_open"))

    with pytest.raises(GoalImportError, match="line 2") as error:
        _import(db_session, _sheet(), names)
    assert "line 3" in str(error.value)


def test_writes_one_audit_entry(db_session: Session, lcs: dict[str, LC]) -> None:
    def count() -> int:
        return db_session.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "goal.import", AuditLog.summary.like("%from test.csv"))
        ).scalar_one()

    before = count()
    _import(db_session, _sheet(_row(4, "oGV", "# OPENs", {("TGA", 1): "10"})), _names(OGV_OPENS))

    assert count() == before + 1
    entry = (
        db_session.execute(
            select(AuditLog).where(AuditLog.action == "goal.import").order_by(AuditLog.id.desc())
        )
        .scalars()
        .first()
    )
    assert entry is not None and "2026" in entry.summary


def test_format_report_lists_every_section() -> None:
    report = ImportReport(
        loaded=3,
        removed=1,
        per_lc={"TGA": 3},
        skipped_on_purpose=2,
        unknown_rows=['line 9: TM "# MX Applicants"'],
        missing_lcs=["MUR isn't an LC in the database; its goals were skipped"],
        not_loaded=['line 5: BnM "# GV Opens" isn\'t loaded'],
        disagreements=[],
        bad_cells=[],
    )

    text = format_report(report, year=YEAR)

    assert "3" in text and "2026" in text
    assert "Not recognised" in text and "# MX Applicants" in text
    assert "Not loaded" in text
    assert "MUR" in text
    assert "Unreadable cells" not in text  # empty sections print nothing


def test_goals_file_is_kept_out_of_docker_images() -> None:
    """It holds MC's real goals: a locally built image must not carry it. (Git
    ignores it too; the repo's .gitignore isn't inside the container, so that is
    checked with `git check-ignore` instead.)"""
    dockerignore = Path(__file__).parents[1] / ".dockerignore"
    assert "app/seeds/goals.local.csv" in dockerignore.read_text().splitlines()


def test_main_without_the_file_explains_how_to_export(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        main(["--year", "2026", "--file", str(tmp_path / "nope.csv")])

    message = str(error.value)
    assert "File → Download → CSV" in message
    assert "LC Goals" in message


def test_reimport_removes_goals_of_rows_no_longer_loaded(
    db_session: Session, lcs: dict[str, LC]
) -> None:
    """MC deletes or renames a row: its LC goals for that year go, the next year's stay."""
    tga = lcs["TGA"]
    finished = ("oGV", "# FINISHED", "ogv", "expa_ogv_finished")
    names = _names(OGV_OPENS, finished)
    first = _sheet(
        _row(4, "oGV", "# OPENs", {("TGA", 1): "10"}),
        _row(5, "oGV", "# FINISHED", {("TGA", 1): "2"}),
    )
    _import(db_session, first, names)
    set_goal(
        db_session,
        lc_id=tga.id,
        attribute=_attribute(db_session, "expa_ogv_finished"),
        month=date(YEAR + 1, 1, 1),
        value=5,
    )

    report = _import(db_session, _sheet(_row(4, "oGV", "# OPENs", {("TGA", 1): "10"})), names)

    assert _lc_goals(db_session, tga, "expa_ogv_finished") == {}
    assert _lc_goals(db_session, tga, "expa_ogv_open") == {1: 10.0}
    assert report.removed == 1
    next_year = db_session.execute(
        select(func.count())
        .select_from(KpiGoal)
        .where(KpiGoal.lc_id == tga.id, KpiGoal.month == date(YEAR + 1, 1, 1))
    ).scalar_one()
    assert next_year == 1


def test_bad_cell_report_has_no_cell_text(db_session: Session, lcs: dict[str, LC]) -> None:
    """The report never shows goal values, even ones it couldn't read."""
    row = _row(4, "oGV", "# OPENs", {("TGA", 1): "$1,200 AUD"})

    report = _import(db_session, _sheet(row), _names(OGV_OPENS))

    assert len(report.bad_cells) == 1
    assert "1,200" not in report.bad_cells[0]


@pytest.mark.parametrize("year", ["26", "1999", "2101"])
def test_main_refuses_an_unlikely_year(tmp_path: Path, year: str) -> None:
    with pytest.raises(SystemExit) as error:
        main(["--year", year, "--file", str(tmp_path / "nope.csv")])
    assert "2000" in str(error.value)  # the message gives the accepted range

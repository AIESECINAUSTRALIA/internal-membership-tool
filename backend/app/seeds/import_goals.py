"""Load MC's LC goals from the goal sheet export (MVP task 1.8, `make import-goals`).

MC sets every LC's monthly goals in a Google Sheet ("LC Goals" tab). This command
reads a CSV export of that tab (`goal_sheet.py` explains the layout) and saves the
goals as **LC-level** rows in `kpi_goal` (no function, team or member).

Rules, and why:

- **Never guess.** A sheet row is loaded only if the name map
  (`goal_sheet_names.csv`) says which metric it is. Everything else is reported.
- **Only the owner's row counts.** Some numbers appear under two portfolios (oGV
  "# OPENs" and BnM "# GV Opens"). One role owns the number (`function_metric.owner`,
  docs/data-model.md); only its row is loaded. The other row is compared, and any
  month where the two disagree is reported so MC can fix the sheet.
- **0 means no goal.** The sheet is pre-filled with zeros.
- **The sheet is the source of truth for LC goals in that year.** Importing again
  replaces changed values and removes LC goals whose cell is now empty. Function,
  team and member goals (set in the app) are never touched.
- **All or nothing for the map.** The map is checked against the database before
  anything is written: a metric the portfolio can't use is a mistake in the map,
  not something to skip.

Run: `make import-goals year=2026` (try `--dry-run` first; see
docs/local-development.md).
"""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.db.session import SessionLocal
from app.models.attribute import Attribute, AttributeAppliesTo
from app.models.org import LC, Function
from app.models.reporting import KpiGoal
from app.repositories.kpi import is_metric_available, metric_owners
from app.repositories.reporting import set_goal
from app.seeds.goal_sheet import (
    MONTHS,
    NAMES_FILE,
    GoalSheet,
    NameEntry,
    SheetRow,
    normalise,
    parse_goal_cell,
    read_goal_sheet,
    read_name_map,
)

GOALS_FILE = Path(__file__).with_name("goals.local.csv")


class GoalImportError(Exception):
    """The name map doesn't fit the database. Raised before anything is written."""


@dataclass
class ImportReport:
    loaded: int = 0
    removed: int = 0
    per_lc: dict[str, int] = field(default_factory=dict)
    skipped_on_purpose: int = 0
    unknown_rows: list[str] = field(default_factory=list)
    missing_lcs: list[str] = field(default_factory=list)
    not_loaded: list[str] = field(default_factory=list)
    disagreements: list[str] = field(default_factory=list)
    bad_cells: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Target:
    """What a map entry resolves to in the database."""

    entry: NameEntry
    attribute: Attribute
    # True when this row's goals are saved: the metric has no owner, or this
    # row's function owns it. False: only compared with the owner's row.
    loading: bool


def _month_name(month: int) -> str:
    return MONTHS[month - 1].title()


def _label(row: SheetRow) -> str:
    return f'{row.portfolio} "{row.metric}"'


def _resolve_names(
    session: Session, names: dict[tuple[str, str], NameEntry]
) -> dict[tuple[str, str], _Target]:
    """Check every map entry that names a metric. Raises `GoalImportError`."""
    # Not dict(result): a result's .keys() method makes dict() treat it as a mapping.
    rows = session.execute(select(Function.key, Function.id)).tuples()
    functions = {key: function_id for key, function_id in rows}
    targets: dict[tuple[str, str], _Target] = {}
    loading_by_metric: dict[str, NameEntry] = {}

    for key, entry in sorted(names.items(), key=lambda item: item[1].line):
        if entry.metric_key is None:
            continue
        where = f"goal_sheet_names.csv line {entry.line} ({entry.portfolio} {entry.sheet_metric!r})"
        function_id = functions.get(entry.function_key)
        if function_id is None:
            raise GoalImportError(f"{where}: there is no function {entry.function_key!r}")
        attribute = session.execute(
            select(Attribute).where(Attribute.key == entry.metric_key)
        ).scalar_one_or_none()
        if attribute is None or attribute.applies_to != AttributeAppliesTo.KPI:
            raise GoalImportError(f"{where}: there is no metric {entry.metric_key!r}")
        if not is_metric_available(session, attribute, function_id):
            raise GoalImportError(f"{where}: {entry.function_key} doesn't use {entry.metric_key}")

        owners = metric_owners(session, attribute.id)
        loading = not owners or function_id in owners
        if loading:
            earlier = loading_by_metric.get(entry.metric_key)
            if earlier is not None:
                raise GoalImportError(
                    f"{where}: goal_sheet_names.csv line {earlier.line} already loads "
                    f"{entry.metric_key}; only one row may set its goals"
                )
            loading_by_metric[entry.metric_key] = entry
        targets[key] = _Target(entry, attribute, loading)
    return targets


def _load_row(
    session: Session,
    row: SheetRow,
    attribute: Attribute,
    lcs: dict[str, LC],
    year: int,
    report: ImportReport,
) -> None:
    for code, lc in lcs.items():
        for month in range(1, 13):
            text = row.cells[(code, month)]
            try:
                value = parse_goal_cell(text)
            except ValueError:
                # The cell's text isn't printed: it is a goal value (counts and
                # labels only in the report). Any goal already saved is kept.
                report.bad_cells.append(
                    f"line {row.line}, {code} {_month_name(month)}: not a number "
                    "(any goal already saved for this month was kept)"
                )
                continue
            first = date(year, month, 1)
            if value is not None:
                set_goal(session, lc_id=lc.id, attribute=attribute, month=first, value=value)
                report.loaded += 1
                report.per_lc[code] = report.per_lc.get(code, 0) + 1
                continue
            existing = session.execute(
                select(KpiGoal).where(
                    KpiGoal.lc_id == lc.id,
                    KpiGoal.attribute_id == attribute.id,
                    KpiGoal.month == first,
                    KpiGoal.function_id.is_(None),
                    KpiGoal.team_id.is_(None),
                    KpiGoal.membership_id.is_(None),
                )
            ).scalar_one_or_none()
            if existing is not None:
                session.delete(existing)
                report.removed += 1
    session.flush()


def _safe_value(text: str) -> float | None:
    """For comparisons only: an unreadable cell counts as no goal."""
    try:
        return parse_goal_cell(text)
    except ValueError:
        return None


def _compare(row: SheetRow, owner_row: SheetRow, lcs: dict[str, LC], report: ImportReport) -> None:
    """Report each LC where a non-owner row disagrees with the owner's row: months
    where both have a goal and they differ, and months where only the non-owner
    row has one (nothing is loaded for those, so MC needs to know)."""
    for code in lcs:
        differ: list[int] = []
        owner_missing: list[int] = []
        for month in range(1, 13):
            mine = _safe_value(row.cells[(code, month)])
            theirs = _safe_value(owner_row.cells[(code, month)])
            if mine is None:
                continue
            if theirs is None:
                owner_missing.append(month)
            elif mine != theirs:
                differ.append(month)
        if differ:
            report.disagreements.append(
                f"{code}: {_label(row)} differs from {_label(owner_row)} in "
                f"{_months(differ)}; {owner_row.portfolio}'s goal was used"
            )
        if owner_missing:
            report.disagreements.append(
                f"{code}: {_label(row)} has a goal but {_label(owner_row)} has no goal in "
                f"{_months(owner_missing)}; nothing was loaded for those months"
            )


def _months(months: list[int]) -> str:
    return ", ".join(_month_name(month) for month in months)


def _remove_goals_not_in_sheet(
    session: Session, lcs: dict[str, LC], loaded_ids: set[int], year: int
) -> int:
    """Delete the year's LC-level goals, for the LCs in the sheet, of metrics no row
    loaded this time: MC deleted or renamed the row, or the map stopped importing
    it. The sheet is the source of truth for LC goals (LC goals aren't set in the
    app). LCs missing from the sheet, other years and function, team and member
    goals are left alone."""
    if not lcs:
        return 0
    stale = (
        session.execute(
            select(KpiGoal).where(
                KpiGoal.lc_id.in_([lc.id for lc in lcs.values()]),
                KpiGoal.attribute_id.not_in(loaded_ids),
                KpiGoal.month >= date(year, 1, 1),
                KpiGoal.month <= date(year, 12, 1),
                KpiGoal.function_id.is_(None),
                KpiGoal.team_id.is_(None),
                KpiGoal.membership_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for goal in stale:
        session.delete(goal)
    session.flush()
    return len(stale)


def import_goals(
    session: Session,
    sheet: GoalSheet,
    names: dict[tuple[str, str], NameEntry],
    *,
    year: int,
    source: str,
) -> ImportReport:
    """Save the sheet's LC goals for `year`. Flushes, never commits: the caller
    decides (so `--dry-run` can roll back). Raises `GoalImportError` before any
    write when the map doesn't fit the database."""
    targets = _resolve_names(session, names)
    report = ImportReport()

    lcs: dict[str, LC] = {}
    for code in sheet.lc_codes:
        lc = session.execute(select(LC).where(LC.short_code == code)).scalar_one_or_none()
        if lc is None:
            report.missing_lcs.append(f"{code} isn't an LC in the database; its goals were skipped")
        else:
            lcs[code] = lc

    # The sheet row that loads each metric, for comparing non-owner rows with it.
    loading_rows: dict[str, SheetRow] = {}
    loaded_ids: set[int] = set()  # the metrics loaded this time
    compare_later: list[tuple[SheetRow, _Target]] = []

    for row in sheet.rows:
        key = (normalise(row.portfolio), normalise(row.metric))
        entry = names.get(key)
        if entry is None:
            report.unknown_rows.append(f"line {row.line}: {_label(row)}")
            continue
        if entry.metric_key is None:
            report.skipped_on_purpose += 1
            continue
        target = targets[key]
        if target.loading:
            loading_rows[target.attribute.key] = row
            loaded_ids.add(target.attribute.id)
            _load_row(session, row, target.attribute, lcs, year, report)
        else:
            compare_later.append((row, target))

    for row, target in compare_later:
        owner_row = loading_rows.get(target.attribute.key)
        if owner_row is None:
            report.not_loaded.append(
                f"line {row.line}: {_label(row)} isn't loaded: {target.attribute.key} is "
                "owned by another portfolio, which has no row in the sheet"
            )
        else:
            _compare(row, owner_row, lcs, report)

    report.removed += _remove_goals_not_in_sheet(session, lcs, loaded_ids, year)

    record_audit(
        session,
        action="goal.import",
        resource_type="kpi_goal",
        summary=f"Imported {report.loaded} LC goals for {year} from {source}",
        diff={"loaded": report.loaded, "removed": report.removed, "per_lc": report.per_lc},
    )
    return report


def format_report(report: ImportReport, *, year: int) -> str:
    """What `main()` prints. Counts and labels only, never goal values."""
    lines = [f"Loaded {report.loaded} LC goals for {year}."]
    lines += [f"  {code}: {count}" for code, count in sorted(report.per_lc.items())]
    lines.append(
        f"Removed {report.removed} LC goals no longer in the sheet (emptied cells or rows)."
    )
    lines.append(f"Skipped on purpose: {report.skipped_on_purpose} rows.")
    sections = [
        ("Not recognised (add them to goal_sheet_names.csv)", report.unknown_rows),
        ("LCs not in the database", report.missing_lcs),
        ("Not loaded", report.not_loaded),
        ("Owner and non-owner rows differ", report.disagreements),
        ("Unreadable cells", report.bad_cells),
    ]
    for heading, items in sections:
        if items:
            lines += ["", f"{heading}:"] + [f"  - {item}" for item in items]
    return "\n".join(lines)


HOW_TO_EXPORT = (
    'To get it: open MC\'s goal sheet, select the "LC Goals" tab, choose '
    "File → Download → CSV, and save it as backend/app/seeds/goals.local.csv "
    "(git-ignored: it is real MC data, never commit it)."
)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Load MC's LC goals from the goal sheet.")
    parser.add_argument("--year", type=int, required=True, help="the year of the sheet's months")
    parser.add_argument("--file", type=Path, default=GOALS_FILE, help="the CSV export")
    parser.add_argument("--names", type=Path, default=NAMES_FILE, help="the name map")
    parser.add_argument("--dry-run", action="store_true", help="report only, save nothing")
    args = parser.parse_args(argv)

    # The months have no year, so a typo here ("26") would save goals for year 26.
    if not 2000 <= args.year <= 2100:
        raise SystemExit(f"--year {args.year} looks wrong: give the full year, 2000 to 2100")

    if not args.file.exists():
        raise SystemExit(f"There is no goals file at {args.file}. {HOW_TO_EXPORT}")

    try:
        sheet = read_goal_sheet(args.file)
        names = read_name_map(args.names)
    except ValueError as error:
        raise SystemExit(str(error)) from error

    with SessionLocal() as session:
        try:
            report = import_goals(session, sheet, names, year=args.year, source=args.file.name)
        except GoalImportError as error:
            raise SystemExit(str(error)) from error
        print(format_report(report, year=args.year))
        if args.dry_run:
            session.rollback()
            print("\nDry run: nothing saved.")
        else:
            session.commit()


if __name__ == "__main__":
    main()

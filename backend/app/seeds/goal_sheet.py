"""Read MC's goal sheet export and the name map (MVP task 1.8). No database here.

MC sets each LC's monthly goals in a Google Sheet. Its "LC Goals" tab, exported with
File → Download → CSV, looks like this:

    row 1:  Goals Submissions
    row 2:  (blank) (blank) | USYD | 12 blanks | UNSW | 12 blanks | ...
    row 3:  PORTFOLIO | METRIC | (blank) JAN FEB ... DEC | (blank) JAN ... DEC | ...
    row 4+: oGV | # OPENs | (blank) 12 monthly goals | (blank) 12 monthly goals | ...

Each LC is a block of 13 columns: its short code sits above an empty header cell and
the 12 months follow. The months have no year: the importer is told which year.

If the layout ever changes (a column inserted, a month renamed), `read_goal_sheet`
stops with the column it didn't expect. It never shifts goals into another month.

**The name map** (`goal_sheet_names.csv`, committed) says which metric each sheet row
is. It holds labels and keys only, no goal values. Columns:

    portfolio, sheet_metric, function_key, metric_key

- `portfolio` and `sheet_metric` are the sheet's text. Matching ignores case and
  extra spaces (`normalise`), nothing more: a label that doesn't match is reported,
  never guessed.
- `function_key` is the function the portfolio is (PR is `er`, TM is `mx`).
- An empty `metric_key` means "known, not imported on purpose" (e.g. percentages and
  per-member ratios, which are calculated, not set).

When MC adds a row to the sheet, add a line to the map. The importer lists every
row it didn't recognise, so nothing is lost silently.
"""

import csv
import math
from dataclasses import dataclass
from pathlib import Path

MONTHS: tuple[str, ...] = (
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
)
NAMES_FILE = Path(__file__).with_name("goal_sheet_names.csv")
NAMES_HEADER = ["portfolio", "sheet_metric", "function_key", "metric_key"]

# Cells that mean "no goal", compared with every space removed. The sheet is
# pre-filled with 0, and Sheets shows a zero in accounting format as "$ -" (padded
# with spaces, sometimes non-breaking ones). TRUE/FALSE are tick boxes on rows we
# don't import.
_EMPTY_CELLS = {"", "-", "$-", "true", "false"}


def normalise(label: str) -> str:
    """Lowercase, trimmed, with runs of spaces made one: "Partner NPS " and
    "partner  nps" are the same label."""
    return " ".join(label.split()).casefold()


def _column_letter(index: int) -> str:
    """0 → "A", 25 → "Z", 26 → "AA", as the sheet labels columns."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


@dataclass(frozen=True)
class SheetRow:
    """One metric row. `cells` maps (LC code, month 1–12) to the raw cell text."""

    line: int
    portfolio: str
    metric: str
    cells: dict[tuple[str, int], str]


@dataclass(frozen=True)
class GoalSheet:
    lc_codes: list[str]
    rows: list[SheetRow]


def _cell(row: list[str], index: int) -> str:
    return row[index].strip() if index < len(row) else ""


def _find_header(rows: list[list[str]]) -> int:
    for index, row in enumerate(rows):
        if normalise(_cell(row, 0)) == "portfolio" and normalise(_cell(row, 1)) == "metric":
            return index
    raise ValueError('goals file: no row starting PORTFOLIO, METRIC. Is this the "LC Goals" tab?')


def _lc_blocks(lc_row: list[str], header: list[str]) -> dict[str, int]:
    """LC code → the column of its JAN. Checks each block's 12 month headers."""
    blocks: dict[str, int] = {}
    for column, text in enumerate(lc_row):
        code = text.strip().upper()
        if not code or column < 2:
            continue
        if code in blocks:
            raise ValueError(f"goals file: LC {code} appears twice in the LC row")
        for offset, month in enumerate(MONTHS, start=1):
            found = _cell(header, column + offset)
            if normalise(found) != month.casefold():
                letter = _column_letter(column + offset)
                raise ValueError(
                    f"goals file: the layout has changed at column {letter}: expected "
                    f"{month} in {code}'s block, found {found or 'nothing'!r}"
                )
        blocks[code] = column + 1
    if not blocks:
        raise ValueError(
            "goals file: no LC codes in the row above PORTFOLIO, METRIC. Is there a "
            "blank row between them?"
        )
    return blocks


def read_goal_sheet(path: Path) -> GoalSheet:
    """Read a CSV export of the "LC Goals" tab. Raises `ValueError("goals file ...")`
    when the layout isn't the one described in the module docstring."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))

    header_index = _find_header(rows)
    if header_index == 0:
        raise ValueError("goals file: no LC row above the PORTFOLIO, METRIC row")
    blocks = _lc_blocks(rows[header_index - 1], rows[header_index])

    sheet_rows: list[SheetRow] = []
    first_seen: dict[tuple[str, str], int] = {}
    for index in range(header_index + 1, len(rows)):
        row, line = rows[index], index + 1
        portfolio, metric = _cell(row, 0), _cell(row, 1)
        if not portfolio and not metric:
            continue
        key = (normalise(portfolio), normalise(metric))
        if key in first_seen:
            raise ValueError(
                f"goals file line {line}: {portfolio} {metric!r} is already on line "
                f"{first_seen[key]}"
            )
        first_seen[key] = line
        cells = {
            (code, month): _cell(row, jan + month - 1)
            for code, jan in blocks.items()
            for month in range(1, 13)
        }
        sheet_rows.append(SheetRow(line, portfolio, metric, cells))

    return GoalSheet(list(blocks), sheet_rows)


def parse_goal_cell(text: str) -> float | None:
    """The goal in one cell, or None for "no goal" (empty, "-", "$ -", a tick box,
    or 0: the sheet is pre-filled with zeros). Raises `ValueError` for anything
    else that isn't a plain number, such as "abc", "70%" or "(1,200)": those are
    reported, never guessed at."""
    # str.split() with no argument splits on every kind of space, including the
    # non-breaking one, so "1 200" becomes "1200" and "$  - " becomes "$-".
    cleaned = "".join(text.split())
    if cleaned.casefold() in _EMPTY_CELLS:
        return None
    value = float(cleaned.replace("$", "").replace(",", ""))
    if not math.isfinite(value):  # float() also accepts "nan" and "inf"
        raise ValueError(f"{text!r} isn't a number")
    return value if value != 0 else None


@dataclass(frozen=True)
class NameEntry:
    line: int
    portfolio: str
    sheet_metric: str
    function_key: str
    metric_key: str | None


def read_name_map(path: Path) -> dict[tuple[str, str], NameEntry]:
    """Read the name map, keyed by (normalised portfolio, normalised sheet metric).
    Raises `ValueError("<file> line N: ...")` for a wrong header, a missing function
    or a label listed twice."""
    name = path.name
    with path.open(newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle))

    if not rows or [cell.strip() for cell in rows[0]] != NAMES_HEADER:
        raise ValueError(f"{name} line 1: the header must be {','.join(NAMES_HEADER)}")

    entries: dict[tuple[str, str], NameEntry] = {}
    for line, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        portfolio, sheet_metric, function_key, metric_key = (_cell(row, i) for i in range(4))
        if not function_key:
            raise ValueError(f"{name} line {line}: {portfolio} {sheet_metric!r} needs a function")
        key = (normalise(portfolio), normalise(sheet_metric))
        if key in entries:
            raise ValueError(
                f"{name} line {line}: {portfolio} {sheet_metric!r} is already on line "
                f"{entries[key].line}"
            )
        entries[key] = NameEntry(line, portfolio, sheet_metric, function_key, metric_key or None)
    return entries

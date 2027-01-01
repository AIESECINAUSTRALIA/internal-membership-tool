"""Reading MC's goal sheet export and the name map (MVP task 1.8). No database needed.

The sheets here are hand-made: tests never use real goal values."""

import csv
from pathlib import Path

import pytest

from app.seeds.goal_sheet import (
    MONTHS,
    NAMES_FILE,
    normalise,
    parse_goal_cell,
    read_goal_sheet,
    read_name_map,
)

NAMES_HEADER = "portfolio,sheet_metric,function_key,metric_key\n"


def _block(code: str) -> tuple[list[str], list[str]]:
    """One LC's 13 columns: the code over an empty header cell, then JAN–DEC."""
    return [code] + [""] * 12, [""] + list(MONTHS)


def _standard_rows(codes: tuple[str, ...] = ("MU", "USYD")) -> list[list[str]]:
    lc_row = ["", ""]
    header = ["PORTFOLIO", "METRIC"]
    for code in codes:
        top, months = _block(code)
        lc_row += top
        header += months
    width = len(header)
    opens = ["oGV", "# OPENs"] + [""] * (width - 2)
    opens[3] = "10"  # MU JAN
    opens[-1] = "7"  # USYD DEC
    applies = ["oGV", "# APPLIES"] + [""] * (width - 2)
    return [["Goals Submissions"], lc_row, header, opens, applies]


def _write(tmp_path: Path, rows: list[list[str]]) -> Path:
    path = tmp_path / "goals.csv"
    with path.open("w", newline="") as handle:
        csv.writer(handle).writerows(rows)
    return path


def test_reads_lc_blocks_and_months(tmp_path: Path) -> None:
    sheet = read_goal_sheet(_write(tmp_path, _standard_rows()))

    assert sheet.lc_codes == ["MU", "USYD"]
    opens = sheet.rows[0]
    assert (opens.portfolio, opens.metric) == ("oGV", "# OPENs")
    assert opens.line == 4
    assert opens.cells[("MU", 1)] == "10"
    assert opens.cells[("USYD", 12)] == "7"
    assert opens.cells[("MU", 2)] == ""


def test_lc_codes_are_uppercased_and_stripped(tmp_path: Path) -> None:
    sheet = read_goal_sheet(_write(tmp_path, _standard_rows((" mu ", "USYD"))))

    assert sheet.lc_codes == ["MU", "USYD"]


def test_layout_change_is_refused(tmp_path: Path) -> None:
    rows = _standard_rows()
    rows[2][4] = "MAR"  # MU's FEB column (E) now says MAR

    with pytest.raises(ValueError, match="column E") as error:
        read_goal_sheet(_write(tmp_path, rows))
    assert "MU" in str(error.value)


def test_missing_header_row_is_refused(tmp_path: Path) -> None:
    rows = _standard_rows()
    rows[2][0] = "SOMETHING ELSE"

    with pytest.raises(ValueError, match="PORTFOLIO"):
        read_goal_sheet(_write(tmp_path, rows))


def test_duplicate_lc_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="MU"):
        read_goal_sheet(_write(tmp_path, _standard_rows(("MU", "MU"))))


def test_duplicate_row_is_refused(tmp_path: Path) -> None:
    rows = _standard_rows()
    rows[4][0:2] = ["oGV ", "#  OPENs "]

    with pytest.raises(ValueError, match="line 5") as error:
        read_goal_sheet(_write(tmp_path, rows))
    assert "line 4" in str(error.value)


def test_blank_rows_are_skipped(tmp_path: Path) -> None:
    rows = _standard_rows()
    rows.insert(4, [""] * len(rows[2]))

    sheet = read_goal_sheet(_write(tmp_path, rows))

    assert [(row.metric, row.line) for row in sheet.rows] == [("# OPENs", 4), ("# APPLIES", 6)]


@pytest.mark.parametrize("text", ["", "  ", "-", "$ -", "TRUE", "false", "0", "0.00"])
def test_parse_goal_cell_empty_values(text: str) -> None:
    assert parse_goal_cell(text) is None


@pytest.mark.parametrize(
    ("text", "value"),
    [("12", 12.0), ("1,234.5", 1234.5), ("$1,200", 1200.0), (" 3.25 ", 3.25)],
)
def test_parse_goal_cell_numbers(text: str, value: float) -> None:
    assert parse_goal_cell(text) == value


@pytest.mark.parametrize("text", ["abc", "(1,200)", "70%"])
def test_parse_goal_cell_refuses_unreadable_text(text: str) -> None:
    with pytest.raises(ValueError):
        parse_goal_cell(text)


def _names(tmp_path: Path, body: str, header: str = NAMES_HEADER) -> Path:
    path = tmp_path / "names.csv"
    path.write_text(header + body)
    return path


def test_name_map_matches_after_normalising(tmp_path: Path) -> None:
    names = read_name_map(_names(tmp_path, "oGV,Partner NPS ,bd,\n"))

    entry = names[(normalise("ogv"), normalise("partner  nps"))]
    assert entry.metric_key is None
    assert entry.function_key == "bd"
    assert entry.line == 2


def test_name_map_refuses_duplicates(tmp_path: Path) -> None:
    path = _names(tmp_path, "oGV,# OPENs,ogv,expa_ogv_open\nogv,#  opens,ogv,\n")

    with pytest.raises(ValueError, match="line 3") as error:
        read_name_map(path)
    assert "line 2" in str(error.value)


def test_name_map_needs_a_function(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="needs a function"):
        read_name_map(_names(tmp_path, "oGV,# OPENs,,expa_ogv_open\n"))


def test_name_map_needs_the_header(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="portfolio,sheet_metric,function_key,metric_key"):
        read_name_map(_names(tmp_path, "oGV,# OPENs,ogv,\n", header="portfolio,metric\n"))


def test_committed_name_map_reads() -> None:
    names = read_name_map(NAMES_FILE)

    assert names[("ogv", "# opens")].metric_key == "expa_ogv_open"
    assert names[("bnm", "# gv sus")].metric_key == "expa_eoi"
    assert names[("pr", "#leadgens")].metric_key == "er_lead_gen"


@pytest.mark.parametrize("text", ["$  -  ", "$-", "$ -", " - "])
def test_parse_goal_cell_padded_accounting_zero(text: str) -> None:
    assert parse_goal_cell(text) is None


def test_parse_goal_cell_spaces_inside_a_number() -> None:
    assert parse_goal_cell("1 200") == 1200.0


def test_sheet_without_lc_blocks_is_refused(tmp_path: Path) -> None:
    """A blank row inserted above the header would otherwise load nothing, silently."""
    rows = _standard_rows()
    rows.insert(2, [])

    with pytest.raises(ValueError, match="no LC codes"):
        read_goal_sheet(_write(tmp_path, rows))

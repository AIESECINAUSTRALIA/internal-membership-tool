"""The demo's presenters file (MVP task 1.7).

The demo seed is fictional, but the people presenting it need to sign in as
themselves. They go in `backend/app/seeds/presenters.local.csv`, which is
git-ignored: it holds real names and emails, so **never commit it**.

Columns: `email,full_name,lc_short_code,position_key,function_key`. Use `MC` as
the code for the MC. Leave `function_key` empty for a role with no function
(LCP, MCP, MCD). One person can't hold an LC membership and an MC membership at
the same time (spec §3.6), so use two rows (two people) to present both views.
"""

import csv
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

PRESENTERS_FILE = Path(__file__).with_name("presenters.local.csv")

# The code for the MC in the file's `lc_short_code` column.
MC_CODE = "MC"
# VPs always lead a function; presidents and MC Directors have none (as in the demo
# roster). Members and TLs may have one or not.
NEEDS_FUNCTION = frozenset({"lcvp", "mcvp"})
NO_FUNCTION = frozenset({"lcp", "mcp", "mcd"})


@dataclass(frozen=True)
class Presenter:
    email: str
    full_name: str
    lc_short_code: str
    position_key: str
    function_key: str | None


def read_presenters(
    path: Path,
    *,
    lc_codes: Collection[str],
    position_levels: Mapping[str, str | None],
    function_keys: Collection[str],
) -> list[Presenter]:
    """Read and check every row, or raise ValueError naming the first bad line.

    `position_levels` maps each position key to its level ('lc' or 'mc'), as in the
    `position` table. Everything that can be checked from the file alone is checked
    here, before the seed writes anything:

    - the email, name, LC code, position and function exist;
    - the position suits the entity (an MC position with the code `MC`, an LC
      position with an LC's code);
    - VPs have a function, and presidents and MC Directors don't;
    - one row per person, except an MC double role (two MC rows, different functions).

    One rule needs the database and stays with `add_member`: a person can't hold an
    LC and an MC membership at the same time (spec §3.6).

    A missing file means "no presenters" and gives an empty list. Line numbers
    count the header as line 1, as a spreadsheet does.
    """
    if not path.exists():
        return []

    presenters: list[Presenter] = []
    # Each email's first row: (line number, presenter).
    first_seen: dict[str, tuple[int, Presenter]] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):

            def bad(problem: str, line: int = line) -> ValueError:
                return ValueError(f"{path.name} line {line}: {problem}")

            email = (row.get("email") or "").strip().lower()
            full_name = (row.get("full_name") or "").strip()
            code = (row.get("lc_short_code") or "").strip().upper()
            position = (row.get("position_key") or "").strip().lower()
            function = (row.get("function_key") or "").strip().lower() or None

            if not email:
                raise bad("the email is missing.")
            if not full_name:
                raise bad("the full name is missing.")
            if code not in lc_codes:
                raise bad(f"there is no LC with the code {code!r}.")
            if position not in position_levels:
                raise bad(f"there is no position with the key {position!r}.")
            if function is not None and function not in function_keys:
                raise bad(f"there is no function with the key {function!r}.")

            level = position_levels[position]
            if level == "mc" and code != MC_CODE:
                raise bad(f"{position} is an MC position: use the code {MC_CODE}.")
            if level == "lc" and code == MC_CODE:
                raise bad(f"{position} is an LC position: use an LC's code, not {MC_CODE}.")
            if position in NEEDS_FUNCTION and function is None:
                raise bad(f"{position} needs a function.")
            if position in NO_FUNCTION and function is not None:
                raise bad(f"{position} has no function: leave function_key empty.")

            presenter = Presenter(email, full_name, code, position, function)
            if email in first_seen:
                earlier_line, earlier = first_seen[email]
                double_role = (
                    code == MC_CODE
                    and earlier.lc_short_code == MC_CODE
                    and function != earlier.function_key
                )
                if not double_role:
                    raise bad(
                        f"{email} is already on line {earlier_line}. One row per "
                        "person, except an MC double role (two MC rows, different functions)."
                    )
            else:
                first_seen[email] = (line, presenter)

            presenters.append(presenter)
    return presenters

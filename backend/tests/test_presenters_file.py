"""The demo's presenters file (MVP task 1.7). No database needed."""

from pathlib import Path

import pytest

from app.seeds.presenters import Presenter, read_presenters

KNOWN = {
    "lc_codes": {"MU", "UNSW", "MC"},
    "position_levels": {"lcp": "lc", "lcvp": "lc", "member": "lc", "mcvp": "mc", "mcd": "mc"},
    "function_keys": {"ogv", "bnm", "mx", "fng"},
}
HEADER = "email,full_name,lc_short_code,position_key,function_key\n"


def test_presenters_file_missing_is_empty(tmp_path: Path) -> None:
    assert read_presenters(tmp_path / "nope.csv", **KNOWN) == []


def test_presenters_file_reads_rows(tmp_path: Path) -> None:
    path = tmp_path / "presenters.local.csv"
    path.write_text(
        HEADER
        + "Test.One@Example.org,Test One,MU,lcp,\n"
        + "test.two@example.org,Test Two,MC,mcvp,bnm\n"
    )

    assert read_presenters(path, **KNOWN) == [
        Presenter("test.one@example.org", "Test One", "MU", "lcp", None),
        Presenter("test.two@example.org", "Test Two", "MC", "mcvp", "bnm"),
    ]


@pytest.mark.parametrize(
    ("bad_row", "problem"),
    [
        ("x@example.org,Test,MUR,lcp,", "LC"),
        ("x@example.org,Test,MU,boss,", "position"),
        ("x@example.org,Test,MU,lcvp,ogz", "function"),
        (",Test,MU,lcp,", "email"),
        # The position must suit the entity: an MC position needs the code MC.
        ("x@example.org,Test,MU,mcvp,bnm", "MC position"),
        ("x@example.org,Test,MC,lcvp,ogv", "LC position"),
        # VPs need a function; presidents and directors have none.
        ("x@example.org,Test,MU,lcvp,", "needs a function"),
        ("x@example.org,Test,MC,mcd,ogv", "has no function"),
        # One row per person, except an MC double role.
        ("ok@example.org,Test OK,MU,lcvp,ogv", "already on line 2"),
    ],
)
def test_presenters_file_errors_name_the_line(tmp_path: Path, bad_row: str, problem: str) -> None:
    path = tmp_path / "presenters.local.csv"
    path.write_text(HEADER + "ok@example.org,Test OK,MU,lcp,\n" + bad_row + "\n")

    with pytest.raises(ValueError) as exc:
        read_presenters(path, **KNOWN)
    assert "presenters.local.csv line 3" in str(exc.value)
    assert problem in str(exc.value)


def test_presenters_file_allows_an_mc_double_role(tmp_path: Path) -> None:
    path = tmp_path / "presenters.local.csv"
    path.write_text(
        HEADER + "two@example.org,Test Two,MC,mcvp,mx\n" + "two@example.org,Test Two,MC,mcvp,fng\n"
    )
    assert [p.function_key for p in read_presenters(path, **KNOWN)] == ["mx", "fng"]


def test_presenters_file_is_kept_out_of_docker_images() -> None:
    """It holds real names and emails: a locally built image must not carry it."""
    dockerignore = Path(__file__).parents[1] / ".dockerignore"
    lines = dockerignore.read_text().splitlines()
    assert "app/seeds/presenters.local.csv" in lines

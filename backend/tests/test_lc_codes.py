"""LC EXPA office ids and short codes (MVP task 1.5)."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.helpers import make_lc


def test_lc_codes_are_optional(db_session: Session) -> None:
    lc = make_lc(db_session)
    assert lc.expa_office_id is None
    assert lc.short_code is None


@pytest.mark.parametrize(
    ("column", "value"),
    [("short_code", "TST"), ("expa_office_id", 999_001)],
)
def test_lc_codes_are_unique(db_session: Session, column: str, value: object) -> None:
    first = make_lc(db_session, name="Test LC A")
    setattr(first, column, value)
    db_session.flush()

    second = make_lc(db_session, name="Test LC B")
    setattr(second, column, value)
    with pytest.raises(IntegrityError) as exc:
        db_session.flush()
    assert f"uq_lc_{column}" in str(exc.value)


def test_short_code_must_be_uppercase(db_session: Session) -> None:
    lc = make_lc(db_session)
    lc.short_code = "usyd"
    with pytest.raises(IntegrityError) as exc:
        db_session.flush()
    assert "ck_lc_short_code_upper" in str(exc.value)

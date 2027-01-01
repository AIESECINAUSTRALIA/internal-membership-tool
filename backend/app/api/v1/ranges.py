"""The date-range rule shared by the read endpoints for numbers (exchange, analytics)."""

from datetime import date

from fastapi import HTTPException

# A year (plus a leap day): longer ranges are what reports are for, not these views.
MAX_RANGE_DAYS = 366


def check_range(start: date, end: date) -> None:
    """422 when the range ends before it starts or is longer than a year."""
    if end < start:
        raise HTTPException(status_code=422, detail="The range ends before it starts.")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(status_code=422, detail="Pick a range of at most a year.")

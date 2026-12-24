"""When the emails may leave, with Colombia's real holidays (SPEC 17b)."""

from datetime import date

import pytest

from sobreplano.domain.working_days import (
    is_working_day,
    opens_the_week,
    previous_opening,
    previous_working_day,
)
from sobreplano.infrastructure.holiday_calendar import is_colombian_holiday


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 24), True),  # Thursday
        (date(2026, 12, 25), False),  # Christmas
        (date(2026, 12, 26), True),  # Saturday
        (date(2026, 12, 27), False),  # Sunday
        (date(2027, 1, 1), False),
        (date(2027, 1, 6), True),  # Epiphany moves to the Monday
        (date(2027, 1, 11), False),
        (date(2027, 3, 26), False),  # Good Friday
    ],
)
def test_no_email_on_sundays_nor_holidays(day: date, expected: bool) -> None:
    assert is_working_day(day, is_colombian_holiday) is expected


def test_the_weekly_email_leaves_on_monday_or_the_first_working_day_after() -> None:
    def opening(monday: date) -> list[int]:
        week = (monday.replace(day=monday.day + n) for n in range(7))
        return [d.day for d in week if opens_the_week(d, is_colombian_holiday)]

    assert opening(date(2027, 1, 4)) == [4]
    assert opening(date(2027, 1, 11)) == [12]


def test_the_week_before_may_have_opened_on_a_tuesday() -> None:
    assert previous_opening(date(2027, 1, 12), is_colombian_holiday) == date(2027, 1, 4)
    assert previous_opening(date(2027, 1, 18), is_colombian_holiday) == date(2027, 1, 12)


def test_the_previous_working_day_skips_the_weekend_and_the_holiday() -> None:
    assert previous_working_day(date(2026, 12, 26), is_colombian_holiday) == date(2026, 12, 24)
    assert previous_working_day(date(2027, 1, 12), is_colombian_holiday) == date(2027, 1, 9)

"""When the emails may leave: Monday to Saturday, never on a holiday (SPEC 17b; Ley 2300, 2023)."""

from collections.abc import Callable
from datetime import date, timedelta

IsHoliday = Callable[[date], bool]
_SUNDAY = 6


def is_working_day(day: date, is_holiday: IsHoliday) -> bool:
    """Whether emails may leave that day."""
    return day.weekday() != _SUNDAY and not is_holiday(day)


def opens_the_week(day: date, is_holiday: IsHoliday) -> bool:
    """Whether it is the first working day of its week: the Monday, unless it is a holiday."""
    monday = day - timedelta(days=day.weekday())
    earlier = (monday + timedelta(days=n) for n in range(day.weekday()))
    return is_working_day(day, is_holiday) and not any(
        is_working_day(other, is_holiday) for other in earlier
    )


def previous_opening(day: date, is_holiday: IsHoliday) -> date:
    """The day the week before that one opened: when its weekly email left."""
    day -= timedelta(days=1)
    while not opens_the_week(day, is_holiday):
        day -= timedelta(days=1)
    return day


def previous_working_day(day: date, is_holiday: IsHoliday) -> date:
    """The last working day before that one."""
    day -= timedelta(days=1)
    while not is_working_day(day, is_holiday):
        day -= timedelta(days=1)
    return day

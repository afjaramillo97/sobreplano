"""Colombia's holidays, from the `holidays` package (only in the maintenance image)."""

from datetime import date

import holidays


def is_colombian_holiday(day: date) -> bool:
    """Whether a day is a public holiday in Colombia, moved Mondays included."""
    return day in holidays.country_holidays("CO", years=day.year)

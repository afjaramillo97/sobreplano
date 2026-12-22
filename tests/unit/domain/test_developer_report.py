"""Months, and what counts as a click towards the developer, in the monthly report (SPEC 16)."""

from datetime import date

import pytest

from sobreplano.domain.developer_report import DeveloperReport, Month, ProjectActivity
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.events import EventKind


def test_a_month_knows_its_days_and_the_one_before_across_the_year() -> None:
    january = Month.parse("2027-01")
    assert (january.start, january.end) == (date(2027, 1, 1), date(2027, 2, 1))
    assert str(january.previous) == "2026-12"
    assert january.previous.end == january.start


@pytest.mark.parametrize("text", ["2027-13", "2027-1", "2027-01-01", "0000-01", "enero", ""])
def test_a_month_written_otherwise_is_refused(text: str) -> None:
    with pytest.raises(DomainValidationError):
        Month.parse(text)


@pytest.mark.parametrize("day", [date(2027, 1, 1), date(2027, 1, 31)])
def test_the_report_of_a_day_is_the_last_whole_month(day: date) -> None:
    assert str(Month.before(day)) == "2026-12"


def activity(name: str, **counts: int) -> ProjectActivity:
    return ProjectActivity(name.lower(), name, {EventKind(kind): n for kind, n in counts.items()})


def test_only_links_that_leave_for_the_developer_count_towards_it() -> None:
    project = activity("Uno", view=50, site=3, whatsapp=2, tour=1, video=9, plan=9, advisor_link=9)
    assert project.clicks_out == 6


def test_the_top_projects_go_by_clicks_and_leave_out_those_without_any() -> None:
    report = DeveloperReport(
        slug="ejemplo",
        name="Ejemplo",
        month=Month.parse("2027-01"),
        projects=[activity("B", site=1), activity("A", site=1), activity("C", view=9, plan=4)],
        has_previous=False,
        listed_projects=3,
        observed_prices=0,
        price_changes=[],
    )
    assert [project.name for project in report.top()] == ["A", "B"]
    assert report.total(EventKind.VIEW) == 9

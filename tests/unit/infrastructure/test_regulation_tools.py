"""Unit tests for search_regulations, smmlv_to_cop and caja_subsidy_bracket over in-memory ports."""

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from langchain_core.tools import BaseTool
from pydantic import ValidationError

from sobreplano.domain.errors import EmbeddingError
from sobreplano.domain.listings import (
    DeveloperSummary,
    ProjectDetail,
    ProjectFilters,
    ProjectPage,
    ProjectSort,
)
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    MinimumWage,
    PassageVersion,
    RetrievedPassage,
    SearchMode,
)
from sobreplano.domain.subsidy import IncomeBracket, SubsidyBracket
from sobreplano.infrastructure.advisor.tools import (
    MAX_REGULATION_SEARCHES_PER_MESSAGE,
    REGULATION_LIMIT_RESULT,
    REGULATION_UNAVAILABLE_RESULT,
    RegulationTools,
    build_tools,
)

TODAY = date(2026, 12, 10)
DRAFT = LegalDocument(
    slug="proyecto",
    kind=DocumentKind.DRAFT,
    title="Proyecto de decreto del tope VIS",
    issuer="Ministerio de Vivienda",
    status=DocumentStatus.DRAFT,
    source_url="https://www.minvivienda.gov.co/p.doc",
    reviewed_on=date(2026, 12, 8),
    issued_on=date(2026, 1, 9),
)
PASSAGE = PassageVersion(
    "Artículo 1", 1, "Tope general de 135 SMLMV.", date(2026, 1, 9), amended_by=None
)
WAGES = {2026: MinimumWage(2026, 1_750_905, "Decreto 1469 de 2025", "https://x.gov.co/1469")}


class NoProjects:
    def list_projects(
        self, *, filters: ProjectFilters, sort: ProjectSort, limit: int, offset: int
    ) -> ProjectPage:
        return ProjectPage(items=[], total=0)

    def get_project(self, slug: str) -> ProjectDetail | None:
        return None

    def list_developers(self) -> list[DeveloperSummary]:
        return []


class FakeRetriever:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, date, SearchMode]] = []
        self.error = error

    def retrieve(
        self, query: str, as_of: date, mode: SearchMode = SearchMode.HYBRID
    ) -> list[RetrievedPassage]:
        self.calls.append((query, as_of, mode))
        if self.error is not None:
            raise self.error
        return [RetrievedPassage(DRAFT, PASSAGE, 0.03)]


class FakeWages:
    def get_wage(self, year: int) -> MinimumWage | None:
        return WAGES.get(year)


DECREE_1077 = LegalDocument(
    slug="decreto-1077-2015",
    kind=DocumentKind.DECREE,
    title="Decreto 1077 de 2015, Único Reglamentario del Sector Vivienda",
    issuer="Presidencia de la República",
    status=DocumentStatus.IN_FORCE,
    source_url="https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=77216",
    reviewed_on=date(2026, 12, 8),
)


def _row(code: IncomeBracket, low: int, high: int, subsidy: int) -> SubsidyBracket:
    return SubsidyBracket(
        bracket=code,
        min_income_smmlv=Decimal(low),
        max_income_smmlv=Decimal(high),
        max_subsidy_smmlv=Decimal(subsidy),
        max_price_share_pct=Decimal(90),
        document_slug="decreto-1077-2015",
        heading="Artículo 2.1.1.1.1.1.8, numeral 2",
        valid_from=date(2019, 8, 26),
    )


ROWS = [_row(IncomeBracket.UP_TO_2, 0, 2, 30), _row(IncomeBracket.OVER_2_UP_TO_4, 2, 4, 20)]


class FakeBrackets:
    def __init__(self, rows: list[SubsidyBracket] = ROWS) -> None:
        self.rows = rows
        self.days: list[date] = []

    def brackets_on(self, day: date) -> list[SubsidyBracket]:
        self.days.append(day)
        return self.rows

    def get_document(self, slug: str) -> LegalDocument | None:
        return DECREE_1077 if slug == DECREE_1077.slug else None


def tools(
    retriever: FakeRetriever | None = None, brackets: FakeBrackets | None = None
) -> dict[str, BaseTool]:
    regulation = RegulationTools(
        retriever=retriever or FakeRetriever(),
        wages=FakeWages(),
        brackets=brackets or FakeBrackets(),
        today=lambda: TODAY,
        mode=SearchMode.VECTOR,
    )
    return {tool.name: tool for tool in build_tools(NoProjects(), regulation)}


def call(tool: BaseTool, **args: Any) -> Any:
    return json.loads(tool.invoke(args))


def test_the_regulation_tools_join_the_seven_others() -> None:
    assert len(tools()) == 10
    assert len(build_tools(NoProjects())) == 7  # without them, the advisor is as before


def test_search_regulations_defaults_to_today_and_keeps_the_status() -> None:
    retriever = FakeRetriever()
    result = call(tools(retriever)["search_regulations"], query="tope VIS")
    assert retriever.calls == [("tope VIS", TODAY, SearchMode.VECTOR)]
    assert result["as_of"] == "2026-12-10"
    [passage] = result["passages"]
    assert passage["document"]["status"] == "draft"
    assert passage["document"]["source_url"] == "https://www.minvivienda.gov.co/p.doc"
    assert passage["heading"] == "Artículo 1" and passage["valid_from"] == "2026-01-09"


def test_search_regulations_takes_a_past_date() -> None:
    retriever = FakeRetriever()
    call(tools(retriever)["search_regulations"], query="tope VIS", as_of="2025-03-01")
    assert retriever.calls[0][1] == date(2025, 3, 1)


def test_at_most_two_searches_per_message() -> None:
    search = tools()["search_regulations"]
    for _ in range(MAX_REGULATION_SEARCHES_PER_MESSAGE):
        assert "passages" in call(search, query="tope VIS")
    assert search.invoke({"query": "tope VIS"}) == REGULATION_LIMIT_RESULT


def test_an_unavailable_search_says_so() -> None:
    search = tools(FakeRetriever(error=EmbeddingError("no key")))["search_regulations"]
    assert search.invoke({"query": "tope VIS"}) == REGULATION_UNAVAILABLE_RESULT


def test_smmlv_to_cop_uses_the_year_of_today_and_cites_the_decree() -> None:
    assert call(tools()["smmlv_to_cop"], amount=150) == {
        "amount_smmlv": 150.0,
        "year": 2026,
        "minimum_wage_cop": 1_750_905,
        "amount_cop": 262_635_750,
        "decree": "Decreto 1469 de 2025",
        "source_url": "https://x.gov.co/1469",
    }
    assert call(tools()["smmlv_to_cop"], amount=0.6)["amount_cop"] == 1_050_543


def test_smmlv_to_cop_never_uses_another_year() -> None:
    result = call(tools()["smmlv_to_cop"], amount=135, year=2027)
    assert result == {
        "error": "the minimum wage of 2027 has not been loaded; do not use another year"
    }


def test_without_search_only_smmlv_to_cop_is_added() -> None:
    regulation = RegulationTools(
        retriever=FakeRetriever(),
        wages=FakeWages(),
        brackets=FakeBrackets(),
        today=lambda: TODAY,
        search=False,
    )
    names = [tool.name for tool in build_tools(NoProjects(), regulation)]
    assert "smmlv_to_cop" in names and "search_regulations" not in names
    assert "caja_subsidy_bracket" in names


@pytest.mark.parametrize(
    ("income", "bracket"),
    [
        (3_000_000, "up_to_2"),  # the R5 mistake of SPEC 15a: 3 million is still up to 2
        (3_501_810, "up_to_2"),
        (3_501_811, "over_2_up_to_4"),
        (7_003_620, "over_2_up_to_4"),
        (7_003_621, "over_4"),
    ],
)
def test_caja_subsidy_bracket_places_an_income(income: int, bracket: str) -> None:
    result = call(tools()["caja_subsidy_bracket"], monthly_household_income_cop=income)
    assert result["bracket"] == bracket


def test_caja_subsidy_bracket_gives_limits_subsidy_and_sources() -> None:
    brackets = FakeBrackets()
    result = call(tools(brackets=brackets)["caja_subsidy_bracket"], bracket="up_to_2")
    assert result == {
        "bracket": "up_to_2",
        "min_income_smmlv": 0.0,
        "max_income_smmlv": 2.0,
        "min_income_cop": 0,
        "max_income_cop": 3_501_810,
        "max_subsidy_smmlv": 30.0,
        "max_subsidy_cop": 52_527_150,
        "max_price_share_pct": 90.0,
        "year": 2026,
        "minimum_wage_cop": 1_750_905,
        "decree": "Decreto 1469 de 2025",
        "decree_url": "https://x.gov.co/1469",
        "document": DECREE_1077.title,
        "heading": "Artículo 2.1.1.1.1.1.8, numeral 2",
        "source_url": DECREE_1077.source_url,
        "valid_from": "2019-08-26",
    }
    assert brackets.days == [TODAY]


def test_caja_subsidy_bracket_over_4_has_no_subsidy() -> None:
    result = call(tools()["caja_subsidy_bracket"], bracket="over_4")
    assert (result["min_income_smmlv"], result["min_income_cop"]) == (4.0, 7_003_620)
    # exclude_none drops the empty maximum and subsidy: there is no row over 4 SMMLV.
    assert "max_subsidy_cop" not in result and "max_income_cop" not in result


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"monthly_household_income_cop": 3_000_000, "bracket": "up_to_2"},
        {"bracket": "undisclosed"},
        {"monthly_household_income_cop": -1},
    ],
)
def test_caja_subsidy_bracket_needs_exactly_one_valid_input(args: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        tools()["caja_subsidy_bracket"].invoke(args)


def test_caja_subsidy_bracket_never_uses_another_year() -> None:
    result = call(tools()["caja_subsidy_bracket"], bracket="up_to_2", year=2027)
    assert result == {
        "error": "the minimum wage of 2027 has not been loaded; do not use another year"
    }


def test_caja_subsidy_bracket_without_a_table_says_so() -> None:
    result = call(tools(brackets=FakeBrackets([]))["caja_subsidy_bracket"], bracket="up_to_2")
    assert "has not been loaded" in result["error"]

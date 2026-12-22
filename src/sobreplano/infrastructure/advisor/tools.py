"""The advisor's tools: projects, financial simulations, and regulations (SPEC 15a)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from langchain_core.tools import BaseTool, StructuredTool
from langgraph.prebuilt.tool_node import ToolInvocationError
from pydantic import BaseModel

from sobreplano.domain.catalog import Municipality, SaleStatus
from sobreplano.domain.errors import DomainValidationError, EmbeddingError, RegulationSearchError
from sobreplano.domain.finance import (
    down_payment_plan,
    max_affordable_price,
    simulate_mortgage,
    smmlv_to_cop,
)
from sobreplano.domain.listings import (
    ProjectDetail,
    ProjectFilters,
    ProjectSort,
    PublicationStatus,
)
from sobreplano.domain.ports import (
    MinimumWageQuery,
    ProjectListingQuery,
    RegulationRetrieval,
    SubsidyBracketQuery,
)
from sobreplano.domain.regulations import MinimumWage, RetrievedPassage, SearchMode
from sobreplano.domain.subsidy import IncomeBracket, SubsidyBracket, locate_income
from sobreplano.infrastructure.advisor.tool_schemas import (
    DEFAULT_SEARCH_LIMIT,
    AffordabilityOut,
    BestPricePerM2Out,
    CajaSubsidyBracketArgs,
    CajaSubsidyBracketOut,
    CompareProjectsArgs,
    CompareProjectsOut,
    ComparisonRowOut,
    DeveloperOut,
    DownPaymentPlanArgs,
    DownPaymentPlanOut,
    FromPriceOut,
    GetProjectArgs,
    GetProjectOut,
    ListDevelopersArgs,
    ListDevelopersOut,
    MaxAffordablePriceArgs,
    MortgageSimulationOut,
    ProjectDetailOut,
    ProjectOut,
    ProjectPriceOut,
    RegulationDocumentOut,
    RegulationPassageOut,
    SearchProjectsArgs,
    SearchProjectsOut,
    SearchRegulationsArgs,
    SearchRegulationsOut,
    SimulateMortgageArgs,
    SmmlvToCopArgs,
    SmmlvToCopOut,
    UnitTypeOut,
)

SEARCH_DESCRIPTION = (
    "Search new off-plan housing projects in the Aburrá Valley. Every filter is optional; "
    "filter by name to find the slug of a project the user names. Any budget, ceiling or "
    "maximum price the user states goes in max_price, and any minimum in min_price, so the "
    "results already respect it. "
    "Prices are in COP and are published 'from' prices. Returns the total number of matches "
    "and, per project, the unit types that meet the filters with their latest price and "
    "its observation date, price per m² and the change since the first observed price, as a "
    "percentage and in pesos. project_from_price is the project's own 'from' price, which the "
    "developer ties to no unit type. Without a name, only what is on sale and still published "
    "is returned; with a name, also projects sold out, withdrawn or not_published."
)
GET_PROJECT_DESCRIPTION = (
    "Get one project by slug with, per unit type, the first, minimum and maximum observed "
    "price, the change since the first price in percent and in pesos, the number of "
    "observations and the days on which the price changed (last 20). "
    "Use it to explain how much a project has risen. Returns found=false if the slug is unknown."
)
COMPARE_DESCRIPTION = (
    "Compare two or three projects by slug: one row per unit type with price, area, price per "
    "m², change since the first price and status, plus the current unit type with the lowest "
    "price per m². "
    "Use it every time the user asks to compare projects, after getting their slugs; do not "
    "compare from the results of a search. Unknown slugs are listed in not_found."
)
DEVELOPERS_DESCRIPTION = "List the developers (constructoras) with their slug and project count."
MORTGAGE_DESCRIPTION = (
    "Simulate a fixed-payment home loan: monthly payment, total paid, total interest and the "
    "minimum monthly income needed (payment is at most 40 % of income). Approximate: no "
    "insurance or closing costs. Never guess the rate; ask the user for it."
)
AFFORDABILITY_DESCRIPTION = (
    "Compute the highest home price a household can buy from its monthly income and savings, "
    "and whether income or savings is the limit, with the down payment and the loan that price "
    "needs. Never guess the rate; ask the user for it."
)
SEARCH_REGULATIONS_DESCRIPTION = (
    "Search official Colombian housing norms and Sobreplano's own explanatory notes (fichas): "
    "VIS and VIP price caps, housing subsidies (cajas de compensación, the national program "
    "formerly Mi Casa Ya, Mi Casa Milagro), mortgage and leasing rules, cesantías and buyer "
    "protection. Returns the passages in force on as_of (today by default), each with its "
    "document (title, number, issuer, date, status, link), heading, text and validity dates. "
    "A document with status draft is only a project; announced has no regulation yet. "
    "Amounts in the passages are in SMMLV: convert them with smmlv_to_cop. "
    "At most two searches per message."
)
SMMLV_DESCRIPTION = (
    "Convert an amount in minimum wages (SMMLV) to pesos with the minimum wage of a year "
    "(the current year by default), and return the decree that set that wage. Use it for "
    "every peso figure of a cap or a subsidy; never multiply yourself."
)
CAJA_BRACKET_DESCRIPTION = (
    "Place a household's monthly income in the cajas de compensación subsidy table for new "
    "housing, or describe a bracket of the user's subsidy profile by its code: the income "
    "limits in SMMLV and in pesos, the maximum subsidy in SMMLV and in pesos, the maximum "
    "share of the home's price, the minimum wage decree and the norm behind the table. Use "
    "it every time an income must be placed in a bracket; never compare amounts yourself. It "
    "gives a cap, not whether the household qualifies: the caja decides, and the caja "
    "subsidy is only for its affiliates."
)
DOWN_PAYMENT_DESCRIPTION = (
    "Plan the down payment of an off-plan home: the monthly installment to pay until delivery "
    "and the amount left for the loan. The default down payment is 30 % of the price."
)


# Full project details (price history included) one message may pull: summarizing is the
# answer to "give me everything".
MAX_DETAILS_PER_MESSAGE = 6
DETAIL_LIMIT_RESULT = '{"error": "detail limit for this message reached; summarize what you have"}'
# Searches of the regulations corpus one message may run (SPEC 15a), like the detail limit.
MAX_REGULATION_SEARCHES_PER_MESSAGE = 2
REGULATION_LIMIT_RESULT = (
    '{"error": "regulation search limit for this message reached; answer with what you have"}'
)
BRACKETS_UNAVAILABLE_RESULT = (
    '{"error": "the caja subsidy table has not been loaded; say you cannot check it"}'
)
REGULATION_UNAVAILABLE_RESULT = (
    '{"error": "the regulations search is unavailable right now; say you cannot check norms"}'
)


@dataclass(frozen=True)
class RegulationTools:
    """What search_regulations and smmlv_to_cop need; today is injectable for the evals."""

    retriever: RegulationRetrieval
    wages: MinimumWageQuery
    brackets: SubsidyBracketQuery
    today: Callable[[], date]
    mode: SearchMode = SearchMode.HYBRID
    search: bool = True  # False drops search_regulations (the evals' fichas-in-context variant)


def handle_tool_error(error: DomainValidationError | ToolInvocationError) -> str:
    """Turn a bad argument into a message the model can read and correct.

    The annotation is what ToolNode uses to decide which exceptions reach this handler; any
    other exception propagates and the route answers 503.
    """
    if isinstance(error, ToolInvocationError):
        return error.message
    return f"Invalid arguments: {error}"


def _json(result: BaseModel) -> str:
    return result.model_dump_json(exclude_none=True)


def _decimal(value: float) -> Decimal:
    # Through str so 12.5 becomes Decimal("12.5"), not its binary expansion.
    return Decimal(str(value))


def _tool(
    func: Callable[..., str], name: str, description: str, schema: type[BaseModel]
) -> BaseTool:
    return StructuredTool.from_function(
        func=func, name=name, description=description, args_schema=schema
    )


def build_tools(
    query: ProjectListingQuery, regulations: RegulationTools | None = None
) -> list[BaseTool]:
    """Build the seven project and finance tools, plus the two regulation tools if given.

    Each tool's arguments are validated by its Pydantic schema before the function runs.
    Tools are built per message, so the counters below are per message: get_project and
    compare_projects together serve at most MAX_DETAILS_PER_MESSAGE projects, and
    search_regulations runs at most MAX_REGULATION_SEARCHES_PER_MESSAGE times.
    """
    details_served = 0

    def detail_budget_allows(count: int) -> bool:
        nonlocal details_served
        if details_served + count > MAX_DETAILS_PER_MESSAGE:
            return False
        details_served += count
        return True

    def search_projects(
        name: str | None = None,
        municipality: Municipality | None = None,
        developer: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        min_bedrooms: int | None = None,
        min_area: float | None = None,
        max_area: float | None = None,
        sort: str = "name",
        limit: int = DEFAULT_SEARCH_LIMIT,
    ) -> str:
        filters = ProjectFilters(
            name=name,
            municipality=municipality,
            developer=developer,
            min_price=min_price,
            max_price=max_price,
            min_bedrooms=min_bedrooms,
            min_area=_decimal(min_area) if min_area is not None else None,
            max_area=_decimal(max_area) if max_area is not None else None,
            # Asked by name, the advisor must be able to say a project is no longer published.
            current_only=name is None,
        )
        page = query.list_projects(filters=filters, sort=ProjectSort(sort), limit=limit, offset=0)
        return _json(
            SearchProjectsOut(
                total=page.total, projects=[ProjectOut.from_domain(p) for p in page.items]
            )
        )

    def housing_project(slug: str) -> ProjectDetail | None:
        detail = query.get_project(slug)
        if detail is None or detail.project.sale_status is SaleStatus.NOT_HOUSING:
            return None
        return detail

    def get_project(slug: str) -> str:
        if not detail_budget_allows(1):
            return DETAIL_LIMIT_RESULT
        detail = housing_project(slug)
        if detail is None:
            return _json(GetProjectOut(found=False))
        return _json(GetProjectOut(found=True, project=ProjectDetailOut.from_detail(detail)))

    def compare_projects(slugs: list[str]) -> str:
        if not detail_budget_allows(len(set(slugs))):
            return DETAIL_LIMIT_RESULT
        rows: list[ComparisonRowOut] = []
        not_found: list[str] = []
        from_prices: list[ProjectPriceOut] = []
        best: BestPricePerM2Out | None = None
        for slug in dict.fromkeys(slugs):  # drops repeated slugs, keeps the order
            detail = housing_project(slug)
            if detail is None:
                not_found.append(slug)
                continue
            project = detail.project
            from_price = FromPriceOut.from_domain(project.from_price)
            if from_price is not None:
                from_prices.append(
                    ProjectPriceOut(
                        project_slug=project.slug,
                        source_url=project.source_url,
                        project_from_price=from_price,
                    )
                )
            for unit in project.unit_types:
                rows.append(
                    ComparisonRowOut(
                        **UnitTypeOut.from_domain(unit).model_dump(),
                        project_slug=project.slug,
                        project_name=project.name,
                        municipality=project.municipality.value,
                        source_url=project.source_url,
                    )
                )
                per_m2 = unit.price_per_m2_cop
                if unit.status != PublicationStatus.CURRENT or per_m2 is None:
                    continue
                if best is None or per_m2 < best.price_per_m2_cop:
                    best = BestPricePerM2Out(
                        project_slug=project.slug, unit_type=unit.name, price_per_m2_cop=per_m2
                    )
        return _json(
            CompareProjectsOut(
                rows=rows,
                project_from_prices=from_prices,
                lowest_price_per_m2=best,
                not_found=not_found,
            )
        )

    def list_developers() -> str:
        return _json(
            ListDevelopersOut(
                developers=[DeveloperOut.from_domain(d) for d in query.list_developers()]
            )
        )

    def simulate_mortgage_tool(
        price_cop: int, annual_rate_ea_pct: float, years: int, down_payment_pct: float
    ) -> str:
        return _json(
            MortgageSimulationOut.from_domain(
                simulate_mortgage(
                    price_cop,
                    annual_rate_ea_pct=_decimal(annual_rate_ea_pct),
                    years=years,
                    down_payment_pct=_decimal(down_payment_pct),
                )
            )
        )

    def max_affordable_price_tool(
        monthly_income_cop: int,
        savings_cop: int,
        annual_rate_ea_pct: float,
        years: int,
        down_payment_pct: float,
    ) -> str:
        return _json(
            AffordabilityOut.from_domain(
                max_affordable_price(
                    monthly_income_cop,
                    savings_cop,
                    annual_rate_ea_pct=_decimal(annual_rate_ea_pct),
                    years=years,
                    down_payment_pct=_decimal(down_payment_pct),
                )
            )
        )

    def down_payment_plan_tool(
        price_cop: int, months_until_delivery: int, down_payment_pct: float, upfront_cop: int
    ) -> str:
        return _json(
            DownPaymentPlanOut.from_domain(
                down_payment_plan(
                    price_cop,
                    down_payment_pct=_decimal(down_payment_pct),
                    months=months_until_delivery,
                    upfront_cop=upfront_cop,
                )
            )
        )

    tools = [
        _tool(search_projects, "search_projects", SEARCH_DESCRIPTION, SearchProjectsArgs),
        _tool(get_project, "get_project", GET_PROJECT_DESCRIPTION, GetProjectArgs),
        _tool(compare_projects, "compare_projects", COMPARE_DESCRIPTION, CompareProjectsArgs),
        _tool(list_developers, "list_developers", DEVELOPERS_DESCRIPTION, ListDevelopersArgs),
        _tool(
            simulate_mortgage_tool, "simulate_mortgage", MORTGAGE_DESCRIPTION, SimulateMortgageArgs
        ),
        _tool(
            max_affordable_price_tool,
            "max_affordable_price",
            AFFORDABILITY_DESCRIPTION,
            MaxAffordablePriceArgs,
        ),
        _tool(
            down_payment_plan_tool,
            "down_payment_plan",
            DOWN_PAYMENT_DESCRIPTION,
            DownPaymentPlanArgs,
        ),
    ]
    if regulations is not None:
        tools += _regulation_tools(regulations)
    return tools


def _regulation_tools(regulations: RegulationTools) -> list[BaseTool]:
    searches = 0

    def search_regulations(query: str, as_of: date | None = None) -> str:
        nonlocal searches
        if searches >= MAX_REGULATION_SEARCHES_PER_MESSAGE:
            return REGULATION_LIMIT_RESULT
        searches += 1
        day = as_of or regulations.today()
        try:
            found = regulations.retriever.retrieve(query, day, regulations.mode)
        except (EmbeddingError, RegulationSearchError):
            return REGULATION_UNAVAILABLE_RESULT
        return _json(SearchRegulationsOut(as_of=day, passages=[_passage_out(p) for p in found]))

    def smmlv_to_cop_tool(amount: float, year: int | None = None) -> str:
        wanted = year or regulations.today().year
        wage = regulations.wages.get_wage(wanted)
        if wage is None:
            return (
                f'{{"error": "the minimum wage of {wanted} has not been loaded; '
                'do not use another year"}'
            )
        return _json(
            SmmlvToCopOut(
                amount_smmlv=amount,
                year=wage.year,
                minimum_wage_cop=wage.amount_cop,
                amount_cop=smmlv_to_cop(_decimal(amount), wage.amount_cop),
                decree=wage.decree,
                source_url=wage.source_url,
            )
        )

    def caja_subsidy_bracket(
        monthly_household_income_cop: int | None = None,
        bracket: str | None = None,
        year: int | None = None,
    ) -> str:
        wanted = year or regulations.today().year
        wage = regulations.wages.get_wage(wanted)
        if wage is None:
            return (
                f'{{"error": "the minimum wage of {wanted} has not been loaded; '
                'do not use another year"}'
            )
        rows = regulations.brackets.brackets_on(regulations.today())
        if not rows:
            return (
                '{"error": "the caja subsidy table has not been loaded; say you cannot check it"}'
            )
        if monthly_household_income_cop is not None:
            located = locate_income(monthly_household_income_cop, wage.amount_cop, rows)
            code = located.bracket if located is not None else IncomeBracket.OVER_4
        else:
            code = IncomeBracket(bracket)
        return _json(_bracket_out(code, rows, wage, regulations))

    smmlv = _tool(smmlv_to_cop_tool, "smmlv_to_cop", SMMLV_DESCRIPTION, SmmlvToCopArgs)
    caja = _tool(
        caja_subsidy_bracket,
        "caja_subsidy_bracket",
        CAJA_BRACKET_DESCRIPTION,
        CajaSubsidyBracketArgs,
    )
    if not regulations.search:
        return [smmlv, caja]
    search = _tool(
        search_regulations,
        "search_regulations",
        SEARCH_REGULATIONS_DESCRIPTION,
        SearchRegulationsArgs,
    )
    return [search, smmlv, caja]


def _bracket_out(
    code: IncomeBracket,
    rows: list[SubsidyBracket],
    wage: MinimumWage,
    regulations: RegulationTools,
) -> CajaSubsidyBracketOut:
    """The output for a bracket code; over_4 starts where the highest row ends."""
    row = next((r for r in rows if r.bracket == code), None)
    top = max(rows, key=lambda r: r.max_income_smmlv)
    cited = row or top
    document = regulations.brackets.get_document(cited.document_slug)
    low = row.min_income_smmlv if row is not None else top.max_income_smmlv
    high = row.max_income_smmlv if row is not None else None
    subsidy = row.max_subsidy_smmlv if row is not None else None
    return CajaSubsidyBracketOut(
        bracket=code.value,
        min_income_smmlv=float(low),
        max_income_smmlv=None if high is None else float(high),
        min_income_cop=_cop(low, wage),
        max_income_cop=None if high is None else _cop(high, wage),
        max_subsidy_smmlv=None if subsidy is None else float(subsidy),
        max_subsidy_cop=None if subsidy is None else _cop(subsidy, wage),
        max_price_share_pct=float(cited.max_price_share_pct),
        year=wage.year,
        minimum_wage_cop=wage.amount_cop,
        decree=wage.decree,
        decree_url=wage.source_url,
        document=document.title if document is not None else cited.document_slug,
        heading=cited.heading,
        source_url=document.source_url if document is not None else "",
        valid_from=cited.valid_from,
    )


def _cop(amount_smmlv: Decimal, wage: MinimumWage) -> int:
    return 0 if amount_smmlv == 0 else smmlv_to_cop(amount_smmlv, wage.amount_cop)


def _passage_out(found: RetrievedPassage) -> RegulationPassageOut:
    document, passage = found.document, found.passage
    return RegulationPassageOut(
        document=RegulationDocumentOut(
            title=document.title,
            kind=document.kind.value,
            number=document.number,
            issuer=document.issuer,
            issued_on=document.issued_on,
            status=document.status.value,
            source_url=document.source_url,
            reviewed_on=document.reviewed_on,
        ),
        heading=passage.heading,
        text=passage.text,
        valid_from=passage.valid_from,
        valid_to=passage.valid_to,
        amended_by=passage.amended_by,
        source_url=passage.source_url,
    )

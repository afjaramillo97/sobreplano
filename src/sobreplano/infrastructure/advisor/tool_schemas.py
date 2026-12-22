"""Pydantic input and output models of the advisor's tools (constitution, principle 4)."""

from datetime import date
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sobreplano.domain.catalog import HousingClass, Municipality
from sobreplano.domain.finance import (
    DEFAULT_DOWN_PAYMENT_PCT,
    Affordability,
    DownPaymentPlan,
    MortgageSimulation,
)
from sobreplano.domain.listings import (
    DeveloperSummary,
    FromPrice,
    PricePoint,
    ProjectDetail,
    ProjectListing,
    ProjectStatus,
    PublicationStatus,
    UnitTypeListing,
)

MAX_PRICE_CHANGES = 20  # most recent changes shown per unit type
DEFAULT_SEARCH_LIMIT = 5
MAX_SEARCH_LIMIT = 10
_DEFAULT_DOWN_PAYMENT = float(DEFAULT_DOWN_PAYMENT_PCT)


# --- Inputs: the field descriptions are what the model reads. ---


class SearchProjectsArgs(BaseModel):
    """Filters of search_projects; every filter is optional."""

    name: str | None = Field(
        None,
        description="Part of the project name, ignoring case and accents. Use it when the user "
        "names a project, to get its slug.",
    )
    municipality: Municipality | None = Field(None, description="Municipality of the valley.")
    developer: str | None = Field(None, description="Developer slug, from list_developers.")
    min_price: int | None = Field(None, gt=0, description="Minimum price in COP.")
    max_price: int | None = Field(None, gt=0, description="Maximum price in COP.")
    min_bedrooms: int | None = Field(None, gt=0, description="Minimum number of bedrooms.")
    min_area: float | None = Field(None, gt=0, description="Minimum area in m².")
    max_area: float | None = Field(None, gt=0, description="Maximum area in m².")
    sort: Literal["name", "price"] = Field(
        "name", description="'price' puts the lowest price first."
    )
    limit: int = Field(
        DEFAULT_SEARCH_LIMIT,
        ge=1,
        le=MAX_SEARCH_LIMIT,
        description=f"Projects to return, 1 to {MAX_SEARCH_LIMIT}.",
    )


class GetProjectArgs(BaseModel):
    """Argument of get_project."""

    slug: str = Field(
        description="Project slug from search_projects; never guess it, search by name first."
    )


class CompareProjectsArgs(BaseModel):
    """Argument of compare_projects."""

    slugs: list[str] = Field(
        min_length=2,
        max_length=3,
        description="Two or three project slugs from search_projects; never guess them.",
    )


class ListDevelopersArgs(BaseModel):
    """list_developers takes no arguments."""


class SimulateMortgageArgs(BaseModel):
    """Arguments of simulate_mortgage."""

    price_cop: int = Field(description="Price of the home in COP.")
    annual_rate_ea_pct: float = Field(
        description="Annual effective rate (EA) in percent, e.g. 12 for 12 %. Ask the user."
    )
    years: int = Field(description="Loan term in years, 5 to 30.")
    down_payment_pct: float = Field(
        _DEFAULT_DOWN_PAYMENT, description="Down payment in percent of the price, 20 to 99."
    )


class MaxAffordablePriceArgs(BaseModel):
    """Arguments of max_affordable_price."""

    monthly_income_cop: int = Field(description="Household monthly income in COP.")
    savings_cop: int = Field(description="Savings available for the down payment, in COP.")
    annual_rate_ea_pct: float = Field(
        description="Annual effective rate (EA) in percent, e.g. 12 for 12 %. Ask the user."
    )
    years: int = Field(description="Loan term in years, 5 to 30.")
    down_payment_pct: float = Field(
        _DEFAULT_DOWN_PAYMENT, description="Down payment in percent of the price, 20 to 99."
    )


class DownPaymentPlanArgs(BaseModel):
    """Arguments of down_payment_plan."""

    price_cop: int = Field(description="Price of the home in COP.")
    months_until_delivery: int = Field(
        description="Months of construction left; the down payment is paid over them, 1 to 60."
    )
    down_payment_pct: float = Field(
        _DEFAULT_DOWN_PAYMENT, description="Down payment in percent of the price, 20 to 99."
    )
    upfront_cop: int = Field(
        0, description="Reservation or first payment, in COP, counted inside the down payment."
    )


# --- Outputs: serialized with exclude_none, so a missing value is not sent to the model. ---


class UnitTypeOut(BaseModel):
    """A unit type with its latest price; not_published means it is the last one seen."""

    name: str
    status: PublicationStatus
    bedrooms: int | None = None
    bathrooms: int | None = None
    area_m2: float | None = None  # private area if known, else built
    area_basis: str | None = None
    latest_price_cop: int | None = None
    price_observed_on: date | None = None
    price_per_m2_cop: int | None = None
    change_since_first_pct: float | None = None
    change_since_first_cop: int | None = None  # the same change in pesos, already computed

    @classmethod
    def from_domain(cls, unit: UnitTypeListing) -> "UnitTypeOut":
        area = unit.private_area_m2 if unit.private_area_m2 is not None else unit.built_area_m2
        latest = unit.latest_price
        return cls(
            name=unit.name,
            status=unit.status,
            bedrooms=unit.bedrooms,
            bathrooms=unit.bathrooms,
            area_m2=float(area) if area is not None else None,
            area_basis=unit.area_basis.value,
            latest_price_cop=latest.price_cop if latest else None,
            price_observed_on=latest.observed_on if latest else None,
            price_per_m2_cop=unit.price_per_m2_cop,
            change_since_first_pct=unit.change_since_first_pct,
            change_since_first_cop=unit.change_since_first_cop,
        )


class FromPriceOut(BaseModel):
    """The project's own "from" price, tied to no unit type; current=false is the last seen."""

    price_cop: int
    price_observed_on: date
    current: bool

    @classmethod
    def from_domain(cls, price: FromPrice | None) -> "FromPriceOut | None":
        if price is None:
            return None
        return cls(
            price_cop=price.price_cop, price_observed_on=price.observed_on, current=price.current
        )


def _advertised_as(housing_class: HousingClass) -> str | None:
    """What the developer advertises; None when its page says nothing, so the model is not told."""
    return None if housing_class is HousingClass.UNKNOWN else housing_class.value


class ProjectOut(BaseModel):
    """A project with the unit types that matched; not_published if none is still published."""

    slug: str
    name: str
    status: ProjectStatus
    developer: str
    municipality: str
    neighborhood: str | None = None
    source_url: str
    project_from_price: FromPriceOut | None = None
    advertised_as: str | None = None  # vis, vip, vis_vip or no_vis, as the developer says
    unit_types: list[UnitTypeOut]

    @classmethod
    def from_domain(cls, project: ProjectListing) -> "ProjectOut":
        return cls(
            slug=project.slug,
            name=project.name,
            status=project.status,
            developer=project.developer_name,
            municipality=project.municipality.value,
            neighborhood=project.neighborhood,
            source_url=project.source_url,
            project_from_price=FromPriceOut.from_domain(project.from_price),
            advertised_as=_advertised_as(project.housing_class),
            unit_types=[UnitTypeOut.from_domain(unit) for unit in project.unit_types],
        )


class SearchProjectsOut(BaseModel):
    """Result of search_projects; total counts every match, projects only the first `limit`."""

    total: int
    projects: list[ProjectOut]


class PriceChangeOut(BaseModel):
    """A day on which the price differs from the previous observation."""

    observed_on: date
    price_cop: int


class UnitTypeDetailOut(UnitTypeOut):
    """A unit type with a summary of its price history."""

    first_price_cop: int | None = None
    first_observed_on: date | None = None
    min_price_cop: int | None = None
    max_price_cop: int | None = None
    observations: int = 0
    price_changes: list[PriceChangeOut] = []  # last MAX_PRICE_CHANGES, oldest first


def price_changes(history: list[PricePoint]) -> list[PriceChangeOut]:
    """Days on which the price differs from the previous observation, last MAX_PRICE_CHANGES.

    Daily observations repeat the same price for weeks; keeping only the changes saves tokens.
    """
    changes = [
        PriceChangeOut(observed_on=current.observed_on, price_cop=current.price_cop)
        for previous, current in pairwise(history)
        if current.price_cop != previous.price_cop
    ]
    return changes[-MAX_PRICE_CHANGES:]


class ProjectDetailOut(ProjectOut):
    """A project whose unit types carry their price history summary."""

    unit_types: list[UnitTypeDetailOut]  # pyright: ignore[reportIncompatibleVariableOverride]

    @classmethod
    def from_detail(cls, detail: ProjectDetail) -> "ProjectDetailOut":
        project = detail.project
        units: list[UnitTypeDetailOut] = []
        for unit in detail.unit_types:
            prices = [point.price_cop for point in unit.history]
            first = unit.history[0] if unit.history else None
            units.append(
                UnitTypeDetailOut(
                    **UnitTypeOut.from_domain(unit.listing).model_dump(),
                    first_price_cop=first.price_cop if first else None,
                    first_observed_on=first.observed_on if first else None,
                    min_price_cop=min(prices) if prices else None,
                    max_price_cop=max(prices) if prices else None,
                    observations=len(prices),
                    price_changes=price_changes(unit.history),
                )
            )
        return cls(
            slug=project.slug,
            name=project.name,
            status=project.status,
            developer=project.developer_name,
            municipality=project.municipality.value,
            neighborhood=project.neighborhood,
            source_url=project.source_url,
            project_from_price=FromPriceOut.from_domain(project.from_price),
            advertised_as=_advertised_as(project.housing_class),
            unit_types=units,
        )


class GetProjectOut(BaseModel):
    """Result of get_project; found is false when the slug does not exist."""

    found: bool
    project: ProjectDetailOut | None = None


class ComparisonRowOut(UnitTypeOut):
    """One unit type of one compared project."""

    project_slug: str
    project_name: str
    municipality: str
    source_url: str


class ProjectPriceOut(BaseModel):
    """A compared project's own "from" price, when it has one."""

    project_slug: str
    source_url: str
    project_from_price: FromPriceOut


class BestPricePerM2Out(BaseModel):
    """The current unit type with the lowest price per m² among the compared ones."""

    project_slug: str
    unit_type: str
    price_per_m2_cop: int


class CompareProjectsOut(BaseModel):
    """Result of compare_projects."""

    rows: list[ComparisonRowOut]
    project_from_prices: list[ProjectPriceOut] = []
    lowest_price_per_m2: BestPricePerM2Out | None = None
    not_found: list[str] = []


class DeveloperOut(BaseModel):
    """A developer and how many projects it has."""

    slug: str
    name: str
    projects: int

    @classmethod
    def from_domain(cls, developer: DeveloperSummary) -> "DeveloperOut":
        return cls(slug=developer.slug, name=developer.name, projects=developer.projects)


class ListDevelopersOut(BaseModel):
    """Result of list_developers."""

    developers: list[DeveloperOut]


class MortgageSimulationOut(BaseModel):
    """Result of simulate_mortgage; payments are fixed and exclude insurance."""

    model_config = ConfigDict(from_attributes=True)

    price_cop: int
    down_payment_cop: int
    loan_cop: int
    months: int
    monthly_payment_cop: int
    total_paid_cop: int
    total_interest_cop: int
    min_monthly_income_cop: int

    @classmethod
    def from_domain(cls, result: MortgageSimulation) -> "MortgageSimulationOut":
        return cls.model_validate(result)


class AffordabilityOut(BaseModel):
    """Result of max_affordable_price; limited_by says which limit binds."""

    model_config = ConfigDict(from_attributes=True)

    max_monthly_payment_cop: int
    max_loan_cop: int
    max_price_by_income_cop: int
    max_price_by_savings_cop: int
    max_price_cop: int
    limited_by: Literal["income", "savings"]
    down_payment_cop: int  # down payment of max_price_cop
    loan_cop: int  # loan needed at max_price_cop (max_loan_cop is what the income supports)

    @classmethod
    def from_domain(cls, result: Affordability) -> "AffordabilityOut":
        return cls.model_validate(result)


class DownPaymentPlanOut(BaseModel):
    """Result of down_payment_plan."""

    model_config = ConfigDict(from_attributes=True)

    down_payment_cop: int
    upfront_cop: int
    months: int
    monthly_installment_cop: int
    loan_at_delivery_cop: int

    @classmethod
    def from_domain(cls, result: DownPaymentPlan) -> "DownPaymentPlanOut":
        return cls.model_validate(result)


# --- Regulations (SPEC 15a) ---

MAX_SMMLV_AMOUNT = 1000  # well above any cap (280 SMMLV) or subsidy (30 SMMLV)


class SearchRegulationsArgs(BaseModel):
    """Arguments of search_regulations."""

    query: str = Field(
        min_length=3,
        max_length=300,
        description="What to look for, in the user's words or as a short question in Spanish: "
        "a cap, a subsidy, a program, an article number.",
    )
    as_of: date | None = Field(
        None,
        description="Date the rules must be in force on (YYYY-MM-DD). Leave it empty for "
        "today; set it only when the user asks how something was on a past date.",
    )


class SmmlvToCopArgs(BaseModel):
    """Arguments of smmlv_to_cop."""

    amount: float = Field(
        gt=0, le=MAX_SMMLV_AMOUNT, description="Amount in minimum wages (SMMLV), e.g. 150."
    )
    year: int | None = Field(
        None,
        ge=2000,
        le=2100,
        description="Year of the minimum wage. Leave it empty for the current year; use the "
        "year of as_of when answering about a past date.",
    )


class RegulationDocumentOut(BaseModel):
    """The document a passage belongs to."""

    title: str
    kind: str
    number: str | None = None
    issuer: str
    issued_on: date | None = None
    status: str  # in_force, repealed, draft (a project) or announced (no regulation yet)
    source_url: str
    reviewed_on: date


class RegulationPassageOut(BaseModel):
    """One passage in force on as_of."""

    document: RegulationDocumentOut
    heading: str
    text: str
    valid_from: date
    valid_to: date | None = None
    amended_by: str | None = None
    source_url: str | None = None  # the amending norm, when it is not the document


class SearchRegulationsOut(BaseModel):
    """Result of search_regulations."""

    as_of: date
    passages: list[RegulationPassageOut]


class SmmlvToCopOut(BaseModel):
    """Result of smmlv_to_cop."""

    amount_smmlv: float
    year: int
    minimum_wage_cop: int
    amount_cop: int
    decree: str
    source_url: str


# --- Caja subsidy brackets (SPEC 15b) ---

MAX_MONTHLY_INCOME_COP = 1_000_000_000  # far above any household; refuses a typo, not a person


class CajaSubsidyBracketArgs(BaseModel):
    """Arguments of caja_subsidy_bracket: an income in pesos or a bracket code, not both."""

    monthly_household_income_cop: int | None = Field(
        None,
        ge=0,
        le=MAX_MONTHLY_INCOME_COP,
        description="The household's monthly income in pesos, as the user wrote it. Leave it "
        "empty when you pass bracket.",
    )
    bracket: Literal["up_to_2", "over_2_up_to_4", "over_4"] | None = Field(
        None,
        description="The bracket code of the user's subsidy profile. Leave it empty when you "
        "pass monthly_household_income_cop.",
    )
    year: int | None = Field(
        None,
        ge=2000,
        le=2100,
        description="Year of the minimum wage. Leave it empty for the current year.",
    )

    @model_validator(mode="after")
    def _exactly_one(self) -> "CajaSubsidyBracketArgs":
        if (self.monthly_household_income_cop is None) == (self.bracket is None):
            raise ValueError("pass exactly one of monthly_household_income_cop and bracket")
        return self


class CajaSubsidyBracketOut(BaseModel):
    """Result of caja_subsidy_bracket: the bracket, its limits and its maximum subsidy.

    Income limits are (min, max]; over_4 has no maximum and no caja subsidy row.
    """

    bracket: str
    min_income_smmlv: float
    max_income_smmlv: float | None
    min_income_cop: int
    max_income_cop: int | None
    max_subsidy_smmlv: float | None  # None over 4 SMMLV: the table has no row
    max_subsidy_cop: int | None
    max_price_share_pct: float  # the subsidy never exceeds this share of the home's price
    year: int
    minimum_wage_cop: int
    decree: str  # the decree of the minimum wage
    decree_url: str
    document: str  # the norm behind the table
    heading: str
    source_url: str
    valid_from: date

"""The fictitious catalogs under the publication rule of SPEC 13: one retired project each."""

from collections import defaultdict
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sobreplano.domain.listings import (
    LatestPrice,
    PublicationStatus,
    publication_cutoff,
    unit_type_status,
)
from sobreplano.domain.pricing import ObservationSource
from sobreplano.interface.cli.seed import load_seed
from sobreplano.interface.cli.seed_schema import SeedFile, SeedProject

REPO_ROOT = Path(__file__).resolve().parents[3]
EVALS_CATALOG = REPO_ROOT / "evals" / "advisor" / "catalog.json"
WEB_CATALOG = REPO_ROOT / "web" / "tests" / "fixtures" / "catalog.json"
BOGOTA = ZoneInfo("America/Bogota")  # observed_on is the day in Bogotá, as the seed records it


def statuses(seed: SeedFile) -> dict[tuple[str, str], PublicationStatus]:
    """Status of every unit type, keyed (project slug, unit type name), as the API computes it."""
    days: dict[str, list[date]] = defaultdict(list)
    for project in seed.projects:
        for unit in project.unit_types:
            days[project.developer.slug] += [
                o.observed_at.astimezone(BOGOTA).date() for o in unit.observations()
            ]
    result: dict[tuple[str, str], PublicationStatus] = {}
    for project in seed.projects:
        cutoff = publication_cutoff(days[project.developer.slug])
        for unit in project.unit_types:
            last = unit.observation
            latest = (
                None
                if last is None
                else LatestPrice(
                    last.price_cop,
                    last.observed_at.astimezone(BOGOTA).date(),
                    ObservationSource.MANUAL,
                )
            )
            result[project.slug, unit.name] = unit_type_status(
                latest, cutoff, sold=unit.sold_on is not None
            )
    return result


def retired_projects(seed: SeedFile) -> list[str]:
    """Slugs of the projects with a price and no current unit type nor "from" price."""
    by_unit = statuses(seed)
    return [
        project.slug
        for project in seed.projects
        if PublicationStatus.NOT_PUBLISHED in _of(project, by_unit)
        and PublicationStatus.CURRENT not in _of(project, by_unit)
        and project.from_price is None
    ]


def _of(
    project: SeedProject, by_unit: dict[tuple[str, str], PublicationStatus]
) -> set[PublicationStatus]:
    return {by_unit[project.slug, unit.name] for unit in project.unit_types}


@pytest.mark.parametrize(
    ("catalog", "retired"),
    [(EVALS_CATALOG, "terraza-de-ensayo"), (WEB_CATALOG, "portal-de-los-sauces")],
)
def test_each_catalog_retires_exactly_one_project_on_purpose(catalog: Path, retired: str) -> None:
    # Any other retired project would be an accident of misaligned days.
    assert retired_projects(load_seed(catalog)) == [retired]


def test_the_retired_evals_project_is_cheaper_than_the_current_ones_of_its_municipality() -> None:
    seed = load_seed(EVALS_CATALOG)
    by_unit = statuses(seed)
    [retired] = [p for p in seed.projects if p.slug == "terraza-de-ensayo"]

    def prices(status: PublicationStatus) -> list[int]:
        return [
            unit.observation.price_cop
            for project in seed.projects
            if project.municipality == retired.municipality
            for unit in project.unit_types
            if unit.observation is not None and by_unit[project.slug, unit.name] == status
        ]

    current = prices(PublicationStatus.CURRENT)
    assert current
    assert max(prices(PublicationStatus.NOT_PUBLISHED)) < min(current)


def test_the_site_catalog_keeps_one_retired_unit_type_inside_a_current_project() -> None:
    by_unit = statuses(load_seed(WEB_CATALOG))

    retired = {key for key, status in by_unit.items() if status == PublicationStatus.NOT_PUBLISHED}
    assert retired == {
        ("distrito-laureles", "Estudio"),
        ("portal-de-los-sauces", "Tipo A"),
        ("portal-de-los-sauces", "Tipo B"),
        ("jardines-de-san-cristobal", "Tipo 1"),  # its project keeps its own "from" price (SPEC 16)
    }
    assert by_unit["distrito-laureles", "Tipo 2"] == PublicationStatus.CURRENT

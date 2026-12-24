"""The search rules in Python, against the vectors web/tests/unit/search-vectors.test.ts shares."""

import pytest

from sobreplano.domain.catalog import Municipality
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.search import SearchCriteria, matches_search
from sobreplano.interface.cli.search_vectors import (
    CASES,
    PROJECTS,
    VECTORS_PATH,
    SearchCase,
    render_vectors,
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_a_search_finds_what_the_site_finds(case: SearchCase) -> None:
    found = sorted(p.slug for p in PROJECTS if matches_search(p, case.criteria))
    assert found == list(case.expected)


def test_the_vectors_in_the_repo_are_current() -> None:
    rerun = "run: uv run python -m sobreplano.interface.cli.search_vectors"
    assert VECTORS_PATH.exists(), rerun
    assert VECTORS_PATH.read_text(encoding="utf-8") == render_vectors(), f"stale; {rerun}"


@pytest.mark.parametrize(
    "values",
    [
        {"q": "x" * 81},
        {"developer": "No Es Un Slug"},
        {"price_min": -1},
        {"price_min": 2, "price_max": 1},
        {"bedrooms_min": 0},
        {"bathrooms_min": 6},
        {"area_min": 90, "area_max": 80},
        {"area_max": 100_001},
    ],
)
def test_a_search_out_of_range_is_refused(values: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        SearchCriteria(**values)  # pyright: ignore[reportArgumentType]


def test_one_search_is_written_one_way() -> None:
    bello, medellin = Municipality.BELLO, Municipality.MEDELLIN
    messy = SearchCriteria(q="  torre   sur ", municipalities=(bello, medellin, bello))
    assert messy.normalized() == SearchCriteria(q="torre sur", municipalities=(medellin, bello))
    assert SearchCriteria(q="  ").is_empty
    assert not SearchCriteria(vis=True).is_empty

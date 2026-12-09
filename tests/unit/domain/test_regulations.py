"""Unit tests for the regulations corpus types and the validity of passage versions."""

from dataclasses import replace
from datetime import date

import pytest

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.regulations import (
    DocumentKind,
    DocumentStatus,
    LegalDocument,
    PassageVersion,
    is_in_force,
    needs_review,
)

DECREE = LegalDocument(
    slug="decreto-1077-2015",
    kind=DocumentKind.DECREE,
    title="Decreto 1077 de 2015",
    issuer="Presidencia de la República",
    status=DocumentStatus.IN_FORCE,
    source_url="https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=77216",
    reviewed_on=date(2026, 12, 8),
    number="1077",
    issued_on=date(2015, 5, 26),
    review_by=date(2027, 3, 31),
)
OLD = PassageVersion(
    heading="Artículo 2.1.11.1",
    version=1,
    text="La primera cuota no podrá superar el treinta por ciento de los ingresos.",
    valid_from=date(2021, 3, 9),
    valid_to=date(2025, 5, 30),
    amended_by="Decreto 257 de 2021",
)
CURRENT = PassageVersion(
    heading="Artículo 2.1.11.1",
    version=2,
    text="La primera cuota no podrá superar el cuarenta por ciento de los ingresos.",
    valid_from=date(2025, 5, 30),
    amended_by="Decreto 0583 de 2025, art. 1",
)


@pytest.mark.parametrize(
    ("as_of", "old", "current"),
    [
        (date(2025, 3, 1), True, False),
        (date(2025, 5, 29), True, False),
        (date(2025, 5, 30), False, True),  # valid_to is exclusive: one version per day
        (date(2026, 12, 8), False, True),
        (date(2021, 3, 8), False, False),  # before the first version
    ],
)
def test_one_version_rules_each_day(as_of: date, old: bool, current: bool) -> None:
    assert is_in_force(OLD, DECREE, as_of) is old
    assert is_in_force(CURRENT, DECREE, as_of) is current


def test_a_future_version_does_not_rule_yet() -> None:
    future = replace(CURRENT, version=3, valid_from=date(2027, 1, 1))
    assert not is_in_force(future, DECREE, date(2026, 12, 8))
    assert is_in_force(future, DECREE, date(2027, 1, 1))


@pytest.mark.parametrize("status", [DocumentStatus.DRAFT, DocumentStatus.ANNOUNCED])
def test_drafts_and_announcements_always_enter(status: DocumentStatus) -> None:
    document = replace(DECREE, kind=DocumentKind.DRAFT, status=status)
    passage = replace(CURRENT, valid_from=date(2026, 1, 9))
    assert is_in_force(passage, document, date(2026, 12, 8))
    assert is_in_force(passage, document, date(2025, 3, 1))


def test_a_repealed_document_only_answers_before_its_repeal() -> None:
    repealed = replace(DECREE, status=DocumentStatus.REPEALED)
    assert is_in_force(OLD, repealed, date(2025, 3, 1))
    assert not is_in_force(OLD, repealed, date(2026, 12, 8))
    # An open-ended passage of a repealed document is a data error: never quote it.
    assert not is_in_force(CURRENT, repealed, date(2026, 12, 8))


@pytest.mark.parametrize(
    ("today", "due"),
    [(date(2027, 3, 30), False), (date(2027, 3, 31), True), (date(2027, 4, 1), True)],
)
def test_needs_review_from_its_review_date(today: date, due: bool) -> None:
    assert needs_review(DECREE, today) is due


def test_a_document_without_review_date_never_needs_review() -> None:
    assert not needs_review(replace(DECREE, review_by=None), date(2030, 1, 1))


@pytest.mark.parametrize(
    "changes",
    [
        {"slug": " "},
        {"title": ""},
        {"source_url": "http://www.minvivienda.gov.co/x.pdf"},
        {"review_by": date(2026, 12, 7)},
    ],
)
def test_document_rejects_invalid_values(changes: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        replace(DECREE, **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "changes",
    [
        {"heading": ""},
        {"text": "  "},
        {"version": 0},
        {"valid_to": date(2025, 5, 30), "valid_from": date(2025, 5, 30)},
    ],
)
def test_passage_rejects_invalid_values(changes: dict[str, object]) -> None:
    with pytest.raises(DomainValidationError):
        replace(CURRENT, **changes)  # type: ignore[arg-type]

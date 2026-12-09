"""Unit tests for reading COP amounts and percentages out of an answer."""

from decimal import Decimal

import pytest

from sobreplano.domain.figures import (
    Figure,
    all_numbers,
    find_citations,
    find_figures,
    find_links,
    find_smmlv_amounts,
    parse_number,
    ungrounded_citations,
    ungrounded_figures,
    ungrounded_links,
    ungrounded_smmlv,
)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Desde $445.000.000", 445_000_000),
        ("cuesta 445.000.000 COP", 445_000_000),
        ("unos 445 millones", 445_000_000),
        ("445M", 445_000_000),
        ("cuota de 5.562.500 al mes", 5_562_500),
        ("from $445,000,000", 445_000_000),
        ("about 1.5 million pesos", 1_500_000),
        ("5,56 millones", 5_560_000),
        ("1 millón", 1_000_000),
        ("1,2 mil millones", 1_200_000_000),
        ("cuota de $2.964.145", 2_964_145),
    ],
)
def test_amounts(text: str, value: int) -> None:
    assert find_figures(text) == [Figure("amount", Decimal(value), find_figures(text)[0].raw)]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("una tasa del 8,54 %", "8.54"),
        ("rate of 8.54%", "8.54"),
        ("12 % EA", "12"),
        ("subió 8,6%", "8.6"),
    ],
)
def test_percents(text: str, value: str) -> None:
    [figure] = find_figures(text)
    assert (figure.kind, figure.value) == ("percent", Decimal(value))


@pytest.mark.parametrize(
    "text",
    [
        "a 20 años",
        "entrega en 2026",
        "3 alcobas y 2 baños",
        "58 m² de área privada",
        "58 m2",
        "24 meses",
        "999.999 pesos",
        "5 mm de espesor",
    ],
)
def test_small_numbers_years_and_areas_are_ignored(text: str) -> None:
    assert find_figures(text) == []


def test_several_figures_keep_their_order_and_raw_text() -> None:
    figures = find_figures("Tipo A: $380.000.000 (subió 8,57 %); Tipo B: 445 millones.")
    assert [(f.kind, f.value, f.raw) for f in figures] == [
        ("amount", Decimal(380_000_000), "380.000.000"),
        ("percent", Decimal("8.57"), "8,57 %"),
        ("amount", Decimal(445_000_000), "445 millones"),
    ]


@pytest.mark.parametrize(
    ("token", "value"),
    [
        ("445000000", "445000000"),
        ("445.000.000", "445000000"),
        ("445,000,000", "445000000"),
        ("8,54", "8.54"),
        ("8.54", "8.54"),
        ("1.234,5", "1234.5"),
        ("1,234.5", "1234.5"),
        ("8.540", "8540"),
    ],
)
def test_parse_number(token: str, value: str) -> None:
    assert parse_number(token) == Decimal(value)


def test_all_numbers_reads_json_tool_results_and_user_messages() -> None:
    tool_result = '{"price_cop":445000000,"years":20,"annual_rate_ea_pct":12.0}'
    assert all_numbers(tool_result) == [Decimal(445_000_000), Decimal(20), Decimal("12.0")]
    assert all_numbers("Gano 12 millones y tengo 150 ahorrados") == [
        Decimal(12_000_000),
        Decimal(150),
    ]


def test_ungrounded_figures_returns_only_figures_without_a_source() -> None:
    sources = all_numbers('{"price": 445000000}')
    reply = "Cuesta $445.000.000 y subió 12 %."
    assert [f.raw for f in ungrounded_figures(reply, sources)] == ["12 %"]


def test_ungrounded_figures_accepts_a_rounded_amount_within_tolerance() -> None:
    sources = [Decimal(445_000_000)]
    assert ungrounded_figures("Unos 445,5 millones", sources) == []
    assert ungrounded_figures("Unos 450 millones", sources) != []
    assert ungrounded_figures("Unos 450 millones", sources, tolerance=Decimal("0.02")) == []


# SPEC 15a: SMMLV amounts, citations of norms and links.


def test_smmlv_amounts_in_their_usual_spellings() -> None:
    text = "Hasta 30 SMMLV, 135 SMLMV, ciento cincuenta (150) salarios mínimos o 0,6 SMMLV."
    assert [f.value for f in find_smmlv_amounts(text)] == [
        Decimal(30),
        Decimal(135),
        Decimal(150),
        Decimal("0.6"),
    ]
    assert find_smmlv_amounts("20 minimum wages")[0].value == Decimal(20)


def test_an_smmlv_amount_needs_the_exact_number_in_a_source() -> None:
    sources = [Decimal(150), Decimal(30)]
    assert ungrounded_smmlv("Tope de 150 SMMLV y subsidio de 30 SMMLV.", sources) == []
    [invented] = ungrounded_smmlv("Subsidio de 31 SMMLV.", sources)
    assert invented.raw == "31 SMMLV"


def test_citations_compare_type_number_without_zeros_and_year() -> None:
    sources = ["Decreto 0583 de 2025, art. 1", "artículo 33 de la Ley 546 de 1999"]
    assert ungrounded_citations("El Decreto 583 de 2025 y la Ley 546 de 1999.", sources) == []
    assert ungrounded_citations("Decree 583 of 2025", sources) == []
    invented = ungrounded_citations(
        "La Ley 583 de 2025, el Decreto 583 de 2024 y la Circular Externa 004 de 2024.", sources
    )
    assert [c.raw for c in invented] == [
        "Ley 583 de 2025",
        "Decreto 583 de 2024",
        "Circular Externa 004 de 2024",
    ]


def test_citation_kinds_and_long_dates() -> None:
    [resolution, legislative] = find_citations(
        "la Resolución 0101 del 16 de febrero de 2024 y el Decreto Legislativo 1379 de 2026"
    )
    assert (resolution.kind, resolution.number, resolution.year) == ("resolution", 101, 2024)
    assert (legislative.kind, legislative.number, legislative.year) == ("decree", 1379, 2026)


def test_links_must_come_from_a_source() -> None:
    sources = ['{"source_url":"https://www.minvivienda.gov.co/c0012.pdf"}']
    reply = (
        "Ver [la circular](https://www.minvivienda.gov.co/c0012.pdf). "
        "Y https://www.minvivienda.gov.co/otra.pdf."
    )
    assert find_links(reply) == [
        "https://www.minvivienda.gov.co/c0012.pdf",
        "https://www.minvivienda.gov.co/otra.pdf",
    ]
    assert ungrounded_links(reply, sources) == ["https://www.minvivienda.gov.co/otra.pdf"]

"""Unit tests for the watch of the corpus: noise, keys, headings, pages, windows and wages."""

from datetime import date

import pytest

from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.watch import (
    MAX_EXCERPT_CHARS,
    DocumentText,
    ItemKind,
    WatchItem,
    WatchMode,
    decree_section,
    excerpt,
    first_monday,
    is_noise,
    normalize_page_text,
    page_diff,
    page_fingerprint,
    page_snapshot,
    parse_norm_heading,
    read_minimum_wage,
    wage_decree_numbers,
    wage_year,
    watch_key,
    windows,
)

# Real items of minvivienda.gov.co/normativa, read on 2026-12-20: heading and epígrafe (cut).
# The household's name in Resolución 0935 is left out on purpose: no personal data in the repo.
NOISE = [
    (
        "Resolución 1058 - 2026",
        "Por la cual se modifica parcialmente la Resolución No. 1311 del 31 de diciembre de 2025 "
        "“Por la cual se asignan setenta y siete (77) subsidios familiares de vivienda en el "
        "marco del Programa de mejoramiento de vivienda rural bajo la Modalidad III",
    ),
    (
        "Resolución 1057 - 2026",
        "Por la cual se asignan ciento siete (107) subsidios familiares de vivienda en el marco "
        "del Programa de mejoramiento de vivienda rural bajo las modalidades: Modalidad I \u2013 "
        "Gestión Social y Modalidad III - Gestión Asociada.",
    ),
    (
        "Resolución 1054 - 2026",
        "Por medio de la cual se cancelan unas limitaciones al derecho real de dominio.",
    ),
    (
        "Resolución 1036 - 2026",
        "Por medio de la cual se cancelan una limitación al derecho real de dominio.",
    ),
    (
        "Resolución 0952 - 2026",
        "Por la cual se efectúa una modificación al anexo del Decreto de Liquidación en el "
        "Presupuesto de Gastos de Funcionamiento del Ministerio de Vivienda, Ciudad y Territorio "
        "para la vigencia fiscal 2026",
    ),
    (
        "Resolución 1049 - 2026",
        "Por la cual se asignan dos (2) subsidios familiares de vivienda en el marco del "
        "Programa de Mejoramiento de Vivienda urbana bajo el Esquema asociativo.",
    ),
    (
        "Resolución 1047 - 2026",
        "Por medio de la cual se declara la pérdida parcial de ejecutoriedad de la Resolución "
        "nro. 1423 del 3 de agosto de 2022.",
    ),
    (
        "Resolución 1046 - 2026",
        "Por la cual se corrige la resolución 0963 del 26 de noviembre de 2026 “Por la cual se "
        "modifica la resolución de asignación de subsidios familiares de vivienda N° 0694 del "
        "16 de julio de 2026 “Por la cual se asignan cuatrocientos sesenta y nueve (469) "
        "subsidios",
    ),
    (
        "Resolución 1012 - 2026",
        "Por medio de la cual se aceptan una (01) renuncia al Subsidio Familiar de Vivienda en "
        "el marco del Programa de mejoramiento de vivienda y se modifica parcialmente las "
        "Resoluciones 106 del 12 de febrero de 2026.",
    ),
    (
        "Resolución 1013 - 2026",
        "Por medio de la cual se acepta una (01) renunciaa al Subsidio Familiar de Vivienda en "
        "el marco del Programa de mejoramiento de vivienda",
    ),
    (
        "Resolución 1014 - 2026",
        "Por medio de la cual se declara la pérdida de ejecutoriedad de un (1) Subsidio "
        "Familiar de Vivienda en el marco del Programa de Mejoramiento de Vivienda y se "
        "modifica parcialmente la resolución 0106 del 12 de febrero de 2026.",
    ),
    (
        "Resolución 1011 - 2026",
        "Por medio de la cual se acepta la renuncia de un (1) Subsidio Familiar de Vivienda en "
        "el marco del Programa de Mejoramiento de Vivienda urbana bajo la modalidad de gestión "
        "asociada",
    ),
    (
        "Resolución 1008 - 2026",
        "Por la cual se da cumplimiento a órdenes judiciales en el marco de la Jurisdicción de "
        "Restitución de Tierras y se asignan dos (2) Subsidios Familiares de Vivienda Rural",
    ),
    (
        "Resolución 0992 - 2026",
        "Por la cual se indexan ciento catorce (114) Subsidios Familiares de Vivienda de Interés "
        "Social Urbano a hogares beneficiarios de los proyectos de vivienda Urbanización La "
        "Gloria Etapa I y Urbanización La Gloria Etapa II",
    ),
    (
        "Resolución 0973 - 2026",
        "Por la cual se asignan dos (2) Subsidios Familiares de Vivienda en Especie, por lista "
        "de espera, en el marco del Programa de Vivienda Gratuita Fase I",
    ),
    (
        "Resolución 0875 - 2026",
        "Por la cual se reconoce y ordena el pago de Pasivos Exigibles - Vigencias Expiradas.",
    ),
    (
        "Resolución 0867 - 2026",
        "Por la cual se otorga el subsidio comunitario en la prestación del servicio público de "
        "acueducto a noventa y dos (92) gestores comunitarios",
    ),
    (
        "Resolución 0942 - 2026",
        "Por medio de la cual se reconoce un gasto y se ordena un pago en cumplimiento de una "
        "sentencia.",
    ),
    (
        "Resolución 0936 - 2026",
        "Por la cual se designa el administrador del Sistema Único de Gestión e Información de "
        "la Actividad Litigiosa del Estado e-KOGUI.",
    ),
    (
        "Resolución 0935 - 2026",
        "Por medio de la cual se formula pliego de cargos en contra del hogar encabezado por",
    ),
]

NOT_NOISE = [
    (
        "Resolución 0927 - 2026",
        "Por la cual se adoptan medidas transitorias para la postulación, priorización, "
        "asignación y ejecución de subsidios familiares de vivienda en el marco del Programa "
        "de Mejoramiento de Vivienda",
    ),
    (
        "Resolución 0981 - 2026",
        "Por la cual se fija fecha de cierre de la convocatoria para la postulación al Subsidio "
        "Familiar de Vivienda urbana, para hogares afectados por situación de calamidad "
        "pública en el municipio de Manizales (Caldas).",
    ),
    (
        "Resolución 0897 - 2026",
        "Por la cual se establecen, con carácter excepcional y transitorio, los requisitos y las "
        "condiciones operativas del Subsidio Familiar de Vivienda en la modalidad de "
        "adquisición de vivienda nueva urbana",
    ),
    (
        "Resolución 0962 - 2026",
        "Por la cual se modifica la Resolución 0751 del 10 de octubre de 2024 \u2018Por la cual se "
        "asignan cupos de recursos disponibles para la atención de 310 hogares potenciales en "
        "vivienda nueva rural",
    ),
    (
        "Resolución 0869 - 2026",
        "Por la cual se reglamentan las medidas extraordinarias a cargo de! Ministerio de "
        "Vivienda, Ciudad y Territorio, del Fondo Nacional de Vivienda - Fonvivienda, de la "
        "Superintendencia del Subsidio Familiar y de las Cajas de Compensación Familiar",
    ),
    (
        "Resolución 0928 - 2026",
        "Por la cual se modifica el artículo 8 de la Resolución 3041 del 13 de octubre de 2021.",
    ),
    (
        "Resolución 1048 - 2026",
        "Por medio de la cual se revoca parcialmente la Resolución nro. 1723 del 09 de "
        "septiembre de 2022.",
    ),
    (
        "Circular 0015 - 2026",
        "Modificación No. 2 de la Circular No. 0007 del 1 de diciembre de 2026, en lo "
        "relacionado con las condiciones para la concurrencia y aplicación conjunta de "
        "subsidios familiares de vivienda",
    ),
    (
        "Circular 0012 - 2026",
        "Convocatoria para habilitación de oferta de vivienda de interés social urbana nueva "
        "terminada, en construcción y sin iniciar, en los departamentos de Chocó, Caldas, "
        "Quindío, Risaralda y Valle del Cauca",
    ),
    (
        "Circular 0011 - 2026",
        "Ampliación del plazo de postulación de hogares. Modificación del primer párrafo del "
        "numeral 1.5 de la Circular Externa 0007 del 1 de diciembre de 2026.",
    ),
    (
        "Circular 0007 - 2026",
        "Convocatoria para la postulación al Subsidio Familiar de Vivienda en la modalidad de "
        "adquisición de vivienda nueva urbana y/u otros beneficios económicos en el marco del "
        "convenio 011 de 2026/ FNV 003 de 2026, suscrito por Fonvivienda y el Fondo Milagro.",
    ),
    (
        "Circular 0005 - 2026",
        "Cierre de plataforma operativa para solicitud de asignación de los cupos reservados "
        "mediante el esquema de preasignación para la vigencia 2026",
    ),
    (
        "Circular 0004 - 2026",
        "Aclaración del proceso de cobro de Subsidios Familiares de Vivienda asignados en el "
        "marco de la Convocatoria reglamentada mediante la Circular 0016 del 24 de octubre de "
        "2025.",
    ),
    (
        "Circular 0016 - 2025",
        "Convocatoria abierta en el marco de la “Estrategia de postulación, calificación, "
        "asignación y legalización del Subsidio Familiar de Vivienda urbana en la modalidad de "
        "adquisición de vivienda nueva”",
    ),
    (
        "DECRETO 1422 - 2026",
        "Por eI cuaI se adoptan medidas extraordinarias en materia de vivienda,hábitat y "
        "ordenamiento territorial en el marco del Estado de Emergencia Económica, Social y "
        "Ecológica",
    ),
    (
        "Decreto 0994 - 2026",
        "Por el cual se modifica y adiciona la Sección 7 del Capítulo 1 del Título 1 de la Parte "
        "1 del Libro 2 del Decreto 1077 de 2015 en relación con las condiciones especiales de "
        "acceso al subsidio familiar de vivienda de interés social",
    ),
    (
        "Decreto 0775 - 2025",
        "Por el cual se modifican y/o adicionan los artículos 2.1.1.1.1.1.2, 2.1.1.1.1.1.7, "
        "2.1.1.1.1.1.8, 2.1.1.1.13.3, 2.1.1.1.13.4 del Capítulo 1 del Título 1 de la Parte 1 "
        "del Libro 2",
    ),
    (
        "Decreto 0584 - 2025",
        "Por el cual se modifica el Decreto 1077 de 2015 en relación con el valor máximo de la "
        "Vivienda de Interés Social Rural para el departamento de San Andrés, Providencia y "
        "Santa Catalina y se dictan otras disposiciones.",
    ),
    (
        "Decreto 0583 - 2025",
        "Por el cual se modifica parcialmente el artículo 2.1.11.1 del Título 11, Parte 1 del "
        "Libro 2 del Decreto 1077 de 2015 en relación con el límite para la primera cuota de "
        "los créditos de vivienda individual a largo plazo.",
    ),
    (
        "Decreto 1470 - 2024",
        "Por el cual se reglamenta el artículo 298 de la ley 2294 de 2023 y se dictan otras "
        "disposiciones.",
    ),
]


def _item(heading: str, summary: str = "", **changes: object) -> WatchItem:
    parsed = parse_norm_heading(heading)
    assert parsed is not None
    kind, number, year = parsed
    fields: dict[str, object] = {
        "source": "minvivienda",
        "external_id": heading,
        "kind": kind,
        "title": heading,
        "url": "https://www.minvivienda.gov.co/normativa",
        "number": number,
        "issued_on": date(year, 1, 1) if year else None,
        "excerpt": summary,
    }
    fields.update(changes)
    return WatchItem(**fields)  # pyright: ignore[reportArgumentType]


def test_the_labelled_titles_are_balanced() -> None:
    assert len(NOISE) == 20
    assert len(NOT_NOISE) == 20


@pytest.mark.parametrize(("heading", "summary"), NOISE)
def test_household_and_internal_acts_are_noise(heading: str, summary: str) -> None:
    assert is_noise(_item(heading, summary))


@pytest.mark.parametrize(("heading", "summary"), NOT_NOISE)
def test_rules_calls_and_closings_are_not_noise(heading: str, summary: str) -> None:
    assert not is_noise(_item(heading, summary))


def test_a_decree_is_never_noise_even_if_it_assigns_subsidies() -> None:
    item = _item("Decreto 0100 - 2026", "Por el cual se asignan subsidios familiares de vivienda")
    assert not is_noise(item)


# The operative part of Resolución 1048 de 2026 (issue #74), with the household left out.
REVOCATION = (
    "Revocar parcialmente de oficio la Resolución nro. 1723 del 9 de septiembre de 2022, "
    "exclusivamente en lo relacionado con la modificación del valor del subsidio familiar de "
    "vivienda asignado al hogar con ID [ID], correspondiente a la señora [NOMBRE], identificada "
    "con cédula de ciudadanía nro. [NÚMERO]"
)


@pytest.mark.parametrize(
    "document",
    [
        REVOCATION,
        "a la señora [NOMBRE], identificada con cédula de ciudadanía No. [NÚMERO]",
        "al señor [NOMBRE], identificado con la cédula de extranjería número [NÚMERO]",
        "se encuentra el hogar con ID [ID], correspondiente a la señora [NOMBRE]",
    ],
)
def test_an_act_that_names_a_person_or_household_in_its_pdf_is_noise(document: str) -> None:
    item = _item(
        "Resolución 1048 - 2026",
        "Por medio de la cual se revoca parcialmente la "
        "Resolución nro. 1723 del 09 de septiembre de 2022",
    )
    assert not is_noise(item)
    assert is_noise(item, document)


@pytest.mark.parametrize(
    "document",
    [
        "Los hogares cuyos miembros estén identificados con cédula de ciudadanía podrán postularse",
        "El hogar deberá identificarse con el ID asignado por la plataforma",
        "cada integrante identificado con cédula de ciudadanía o de extranjería vigente",
    ],
)
def test_general_rules_about_documents_are_not_noise(document: str) -> None:
    assert not is_noise(_item("Circular 0005 - 2026", "Condiciones de la convocatoria"), document)


def test_the_pdf_never_makes_a_decree_noise() -> None:
    assert not is_noise(_item("Decreto 0100 - 2026"), REVOCATION)


def test_a_document_excerpt_is_its_first_page_or_half_and_half() -> None:
    first = "Primera página. " * 300
    assert DocumentText(first).excerpt().startswith("Primera página.")
    assert len(DocumentText(first).excerpt()) == MAX_EXCERPT_CHARS
    both = DocumentText(first, "RESUELVE: Artículo 1. " * 200).excerpt()
    assert len(both) <= MAX_EXCERPT_CHARS
    head, operative = both.split("\n\n")
    assert head.startswith("Primera página.")
    assert operative.startswith("RESUELVE: Artículo 1.")
    assert abs(len(head) - len(operative)) <= 1


def test_noise_ignores_accents_and_case() -> None:
    item = _item("Resolución 0001 - 2026", "POR LA CUAL SE ASIGNAN DOS (2) SUBSIDIOS FAMILIARES")
    assert is_noise(item)


@pytest.mark.parametrize(
    ("heading", "expected"),
    [
        ("Resolución 1058 - 2026", (ItemKind.RESOLUTION, "1058", 2026)),
        ("Resolución 1045 de 2026", (ItemKind.RESOLUTION, "1045", 2026)),
        ("DECRETO 1422 - 2026", (ItemKind.DECREE, "1422", 2026)),
        ("Decreto 0159 de 2026", (ItemKind.DECREE, "0159", 2026)),
        ("Circular 0048 de 2026", (ItemKind.CIRCULAR, "0048", 2026)),
        ("Circular Externa 028 - 2026", (ItemKind.CIRCULAR, "028", 2026)),
        (
            "Circular Externa 10002026E4000069 de 2026",
            (ItemKind.CIRCULAR, "10002026E4000069", 2026),
        ),
        ("Circular 2026EE0055159", (ItemKind.CIRCULAR, "2026EE0055159", None)),
        ("Ley 2294 de 2023", (ItemKind.LAW, "2294", 2023)),
        ("Decreto No. 1469 del 2025", (ItemKind.DECREE, "1469", 2025)),
    ],
)
def test_parse_norm_heading(heading: str, expected: tuple[ItemKind, str, int | None]) -> None:
    assert parse_norm_heading(heading) == expected


def test_parse_norm_heading_refuses_other_text() -> None:
    assert parse_norm_heading("Agenda regulatoria 2027") is None
    assert parse_norm_heading("Auto 0004 de 2026") is None


def test_one_key_per_norm_whatever_the_source() -> None:
    from_list = _item("Decreto 0159 - 2026", source="minvivienda", external_id="a")
    from_croma = _item("Decreto 159 de 2026", source="croma", external_id="273000")
    assert watch_key(from_list) == watch_key(from_croma) == "decreto-159-2026"


def test_items_without_a_number_are_keyed_by_source_and_id() -> None:
    page = WatchItem(
        source="page",
        external_id="fna-credito:abc123",
        kind=ItemKind.PAGE,
        title="FNA, crédito hipotecario",
        url="https://www.fna.gov.co/personas/vivienda/credito-hipotecario",
    )
    assert watch_key(page) == "page:fna-credito:abc123"


def test_a_watch_item_refuses_bad_values() -> None:
    with pytest.raises(DomainValidationError):
        _item("Decreto 0001 - 2026", url="ftp://example.org")
    with pytest.raises(DomainValidationError):
        _item("Decreto 0001 - 2026", title=" ")
    with pytest.raises(DomainValidationError):
        _item("Decreto 0001 - 2026", "x" * (MAX_EXCERPT_CHARS + 1))


def test_volatile_lines_do_not_change_the_fingerprint() -> None:
    monday = "Crédito Hipotecario\n\nÚltima actualización 18 de diciembre de 2026\nRequisitos"
    tuesday = "Crédito  Hipotecario\nÚltima actualización 22 de diciembre de 2026\n Requisitos "
    url = "https://www.fna.gov.co/personas/vivienda/credito-hipotecario"
    assert page_snapshot(url, monday) == page_snapshot(url, tuesday)
    assert page_snapshot(url, monday).text == "Crédito Hipotecario\nRequisitos"


def test_page_specific_volatile_patterns() -> None:
    text = "Subsidios\nZ7_5Q541OG04HQF806R4I55I41CJ7\nWeb Content Viewer\nRequisitos"
    normalized = normalize_page_text(text, volatile=(r"^z7_\w+$", r"^web content viewer$"))
    assert normalized == "Subsidios\nRequisitos"


def test_a_real_change_changes_the_fingerprint() -> None:
    before = normalize_page_text("Tope: 30 SMMLV\nRequisitos")
    after = normalize_page_text("Tope: 20 SMMLV\nRequisitos")
    assert page_fingerprint(before) != page_fingerprint(after)
    assert page_diff(before, after) == "+ Tope: 20 SMMLV\n- Tope: 30 SMMLV"


def test_page_diff_is_cut() -> None:
    new = "\n".join(f"línea {n}" for n in range(1_000))
    diff = page_diff("", new, max_chars=100)
    assert len(diff) == 100
    assert diff.endswith("…")


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2026, 12, 14), {WatchMode.WEEKLY}),  # the Monday before the window
        (date(2026, 12, 15), {WatchMode.DAILY}),
        (date(2027, 1, 20), {WatchMode.DAILY}),
        (date(2027, 1, 21), set[WatchMode]()),
        (date(2027, 2, 1), {WatchMode.WEEKLY, WatchMode.MONTHLY}),  # Monday the 1st
        (date(2027, 3, 1), {WatchMode.WEEKLY, WatchMode.MONTHLY}),
        (date(2026, 9, 7), {WatchMode.WEEKLY, WatchMode.MONTHLY}),  # Monday the 7th
        (date(2026, 9, 14), {WatchMode.WEEKLY}),
        (date(2026, 12, 21), {WatchMode.WEEKLY, WatchMode.DAILY}),
        (date(2027, 1, 4), {WatchMode.WEEKLY, WatchMode.MONTHLY, WatchMode.DAILY}),
    ],
)
def test_windows(today: date, expected: set[WatchMode]) -> None:
    assert windows(today) == expected


def test_wage_year() -> None:
    assert wage_year(date(2026, 12, 15)) == 2027
    assert wage_year(date(2027, 1, 20)) == 2027
    assert wage_year(date(2026, 7, 6)) == 2026


def test_first_monday() -> None:
    assert first_monday(2027, 2) == date(2027, 2, 1)
    assert first_monday(2026, 9) == date(2026, 9, 7)


# Real text of the decrees (Diario Oficial pages hosted by the SIDN, and Función Pública for
# 2292 de 2023), cut to the clauses that matter: last year's amount in the considerandos, the
# transitory decree, the transport allowance printed on the same page.
DECRETO_1469_2025 = (
    "Que el salario mínimo legal mensual vigente para el año 2025, fijado mediante el Decreto "
    "número 1572 del 24 de diciembre de 2024, corresponde a la suma de un millón cuatrocientos "
    "veintitrés mil quinientos pesos ($1.423.500), valor que se adopta como base para el "
    "cálculo del incremento del salario mínimo legal mensual aplicable para el año 2026. "
    "Que, en este contexto, se determinó fijar el salario mínimo legal mensual vigente para el "
    "año 2026 en la suma de un millón setecientos cincuenta mil novecientos cinco pesos "
    "($1.750.905), lo que representa un incremento del veintitrés por ciento (23%) respecto del "
    "salario mínimo legal mensual vigente para el año 2025, equivalente a un aumento nominal de "
    "trescientos veintisiete mil cuatrocientos cinco pesos ($327.405). "
    "Artículo 1°. Salario Mínimo Legal Mensual vigente para el año 2026. Fijar a partir del "
    "primero (1º) de enero de 2026 como Salario Mínimo Legal Mensual, la suma de un millón "
    "setecientos cincuenta mil novecientos cinco pesos ($1.750.905). Artículo 2°. Vigencia y "
    "derogatoria. Este decreto rige a partir del primero (1º) de enero de 2026 y deroga el "
    "Decreto número 1572 del 24 de diciembre de 2024."
)
DECRETO_0159_2026 = (
    "procedió a fijar mediante el Decreto número 1469 del 29 de diciembre de 2025, el monto del "
    "salario mínimo legal mensual vigente para el año 2026, en la suma de un millón setecientos "
    "cincuenta mil novecientos cinco pesos ($1.750.905), lo que representa un incremento del "
    "veintitrés por ciento (23%) respecto del salario mínimo legal mensual vigente para el año "
    "2025. Salario mínimo mensual legal vigente 2025 en pesos $ 1.423.500 A) Inflación 2025 "
    "esperada (Banco de la República, expectativas) 5,30%. "
    "Fijar transitoriamente a partir de la fecha de publicación del presente decreto como "
    "Salario Mínimo Legal Mensual para el año 2026, la suma de un millón setecientos cincuenta "
    "mil novecientos cinco pesos ($1.750.905). Artículo 2°. Vigencia y derogatoria."
)
DECRETO_2292_2023 = (
    "ARTÍCULO 1. Salario Mínimo Legal Mensual vigente para el año 2024. Fijar a partir del "
    "primero (1°) de enero de 2024 como Salario Mínimo Legal Mensual, la suma de UN MILLÓN "
    "TRESCIENTOS MIL PESOS ($ 1.300.000.00). ARTÍCULO 2. Vigencia y derogatoria ."
)
DECRETOS_2613_Y_2614_2022 = (
    "DECRETO NÚMERO 2613 DE 2022 (diciembre 28) por el cual se fija el salario mínimo mensual "
    "legal. "
    "acuerdan fijar como porcentaje del salario mínimo y el auxilio de transporte que regirán a "
    "partir del 1º de enero de 2023, los siguientes porcentajes: - SALARIO MÍNIMO: Un millón "
    "ciento sesenta mil pesos ($1.160.000) \u2013 16% - AUXILIO DE TRANSPORTE: Ciento cuarenta mil "
    "seiscientos seis pesos ($140.606) - 20%” En mérito de lo expuesto, DECRETA: "
    "Artículo 1º. Salario Mínimo Legal Mensual vigente para el año 2023. Fijar a partir del "
    "primero (1º) de enero de 2023 como Salario Mínimo Legal Mensual, la suma de un millón "
    "ciento sesenta mil pesos ($1.160.000). Artículo 2º. Vigencia y derogatoria. "
    "DECRETO NÚMERO 2614 DE 2022 (diciembre 28) por el cual se fija el auxilio de transporte. "
    "Artículo 1º. Auxilio de transporte para 2023. Fijar a partir del primero (1º) de enero de "
    "dos mil veintitrés (2023), el auxilio de transporte a que tienen derecho los servidores "
    "públicos y los trabajadores particulares que devengan hasta dos (2) veces el salario "
    "mínimo legal mensual vigente, en la suma de ciento cuarenta mil seiscientos seis pesos "
    "($140.606), que se pagará por los empleadores en todos los lugares del país."
)
# Cancillería's normograma writes the day with a dot, "(1º.)", and the amount with ".00".
CANCILLERIA_2613_2022 = (
    "ARTÍCULO 1o. SALARIO MÍNIMO LEGAL MENSUAL VIGENTE PARA EL AÑO 2023. <Decreto derogado por "
    "el artículo 2 del Decreto 2292 de 2023> Fijar a partir del primero (1º.) de enero de 2023 "
    "como Salario Mínimo Legal Mensual, la suma de UN MILLÓN CIENTO SESENTA MIL PESOS "
    "($1.160.000.00). Notas del Editor ARTÍCULO 2o. VIGENCIA Y DEROGATORIA."
)
FUNCION_PUBLICA_2613_SUMMARY = (
    "Fija a partir del primero (1 º) de enero de 2023 como Salario Mínimo Legal Mensual, la "
    "suma de un millón ciento sesenta mil pesos ($1.160.000.oo)."
)


@pytest.mark.parametrize(
    ("text", "year", "amount"),
    [
        (DECRETO_1469_2025, 2026, 1_750_905),
        (DECRETO_0159_2026, 2026, 1_750_905),
        (DECRETO_2292_2023, 2024, 1_300_000),
        (DECRETOS_2613_Y_2614_2022, 2023, 1_160_000),
        (FUNCION_PUBLICA_2613_SUMMARY, 2023, 1_160_000),
        (CANCILLERIA_2613_2022, 2023, 1_160_000),
    ],
)
def test_read_minimum_wage(text: str, year: int, amount: int) -> None:
    assert read_minimum_wage(text, year) == amount


def test_read_minimum_wage_wants_the_year() -> None:
    assert read_minimum_wage(DECRETO_1469_2025, 2025) is None
    assert read_minimum_wage(DECRETO_1469_2025, 2027) is None


def test_read_minimum_wage_refuses_two_amounts() -> None:
    other = DECRETO_2292_2023.replace("1.300.000.00", "1.350.000")
    assert read_minimum_wage(f"{DECRETO_2292_2023} {other}", 2024) is None


def test_read_minimum_wage_without_a_clause() -> None:
    assert read_minimum_wage("Por el cual se fija el auxilio de transporte.", 2026) is None


def test_excerpt_joins_and_cuts() -> None:
    assert excerpt(["  Uno  dos ", None, "", "tres"]) == "Uno dos\n\ntres"
    assert len(excerpt(["x" * 3_000])) == MAX_EXCERPT_CHARS


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Cuatrecasas, 2025-12-30, as Tavily returned it.
        (
            "El Gobierno Nacional a través del Decreto 1469 del 29 de diciembre de 2025, fijó el "
            "salario mínimo legal para el año 2026 en un valor de COP $1.750.905",
            [("1469", 2025)],
        ),
        ("Decreto número 0159 de 2026, salario mínimo transitorio", [("159", 2026)]),
        ("El Decreto 1077 de 2015 no fija el salario mínimo", []),  # too old for 2026
        ("El Decreto 1469 de 2025 fija el auxilio de conectividad", []),  # no salario mínimo
    ],
)
def test_wage_decree_numbers(text: str, expected: list[tuple[str, int]]) -> None:
    assert wage_decree_numbers(text, 2026) == expected


def test_each_decree_of_a_diario_oficial_page_is_read_alone() -> None:
    wage = decree_section(DECRETOS_2613_Y_2614_2022, "2613", 2022)
    transport = decree_section(DECRETOS_2613_Y_2614_2022, "2614", 2022)
    assert read_minimum_wage(wage, 2023) == 1_160_000
    assert transport.startswith("DECRETO NUMERO 2614 DE 2022")
    assert read_minimum_wage(transport, 2023) is None  # it only mentions the wage


def test_a_decree_section_needs_the_heading_in_capitals() -> None:
    # A mention in the text ("el Decreto 1572 de 2024") is not a heading.
    assert decree_section(DECRETO_1469_2025, "1572", 2024) == decree_section(
        DECRETO_1469_2025, "9999", 2025
    )

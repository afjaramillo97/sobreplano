"""The health checks that need no database: galleries, and the email with and without findings."""

from dataclasses import replace
from datetime import date
from uuid import uuid4

from sobreplano.application.catalog_health import account_lines, health_email
from sobreplano.domain.catalog import GeoPoint, Municipality
from sobreplano.domain.catalog_health import (
    CatalogEntry,
    Finding,
    HealthReport,
    check_catalog,
    snapshot_of,
)
from sobreplano.domain.events import SiteEventKind, SiteTotals
from sobreplano.domain.listings import FromPrice, ProjectListing
from sobreplano.domain.media import MediaKind, ProjectMedia

TODAY = date(2026, 12, 21)
LAST_WEEK = date(2026, 12, 14)


def entry(images: int) -> CatalogEntry:
    listing = ProjectListing(
        id=uuid4(),
        slug="mazzi",
        name="Mazzi",
        developer_name="Ejemplo",
        developer_slug="ejemplo",
        municipality=Municipality.SABANETA,
        neighborhood=None,
        location=GeoPoint(lat=6.15, lon=-75.61),
        source_url="https://example.com/mazzi",
        unit_types=[],
        media=tuple(
            ProjectMedia(kind=MediaKind.IMAGE, url=f"https://example.com/{i}.jpg", position=i)
            for i in range(images)
        ),
        from_price=FromPrice(400_000_000, TODAY, current=True),
    )
    return CatalogEntry(listing, TODAY)


def check(now: CatalogEntry, before: CatalogEntry) -> HealthReport:
    return check_catalog(
        [now],
        {"ejemplo": [TODAY]},
        1_750_905,
        snapshot_of([before]),
        taken_on=TODAY,
        compared_with=LAST_WEEK,
    )


def test_a_gallery_is_reported_only_below_half() -> None:
    assert check(entry(5), entry(10)).total == 0
    [finding] = check(entry(4), entry(10)).shrunk_galleries
    assert finding.detail == "pasó de 10 a 4 fotos"


def test_without_findings_the_email_is_one_line() -> None:
    email = health_email(check(entry(5), entry(5)))
    assert email.text == "Sin novedades."
    assert email.subject == "Salud del catálogo, 2026-12-21: sin novedades"


def test_the_email_counts_the_findings_and_escapes_the_developers_names() -> None:
    report = replace(
        HealthReport(taken_on=TODAY, compared_with=LAST_WEEK),
        without_price=[Finding("x", "<b>Velvet</b>", "nunca le hemos visto un precio")],
    )
    email = health_email(report)
    assert email.subject.endswith("1 por revisar")
    assert "<strong>&lt;b&gt;Velvet&lt;/b&gt;</strong>" in email.html
    assert "- <b>Velvet</b>: nunca" in email.text


def test_a_week_without_invitations_adds_nothing_to_the_email() -> None:
    week = SiteTotals(date(2026, 10, 12), date(2026, 10, 18), project_views=40, counts={})
    assert account_lines(week) == []


def test_a_quiet_catalog_still_tells_the_accounts() -> None:
    counts = {
        (SiteEventKind.AUTH_PROMPT, "header"): 3,
        (SiteEventKind.ACCOUNT_CREATED, "header"): 1,
    }
    week = SiteTotals(date(2026, 10, 12), date(2026, 10, 18), project_views=0, counts=counts)
    email = health_email(check(entry(5), entry(5)), account_lines(week))
    assert email.subject.endswith("sin novedades")
    assert email.text.startswith("Sin novedades.\n\nCuentas del 2026-10-12 al 2026-10-18\n")
    # Without views there is no rate to divide by.
    assert "- Cabecera: 3 invitaciones, 1 cuentas\n" in email.text

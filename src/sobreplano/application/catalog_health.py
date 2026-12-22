"""The weekly health report of the catalog (SPEC 16): check, email it, keep the snapshot."""

from datetime import date
from html import escape

from sobreplano.domain.catalog_health import (
    Finding,
    HealthReport,
    check_catalog,
    snapshot_of,
)
from sobreplano.domain.mail import Email
from sobreplano.domain.ports import (
    CatalogHealthSource,
    CatalogSnapshotRepository,
    Mailer,
    MinimumWageQuery,
)

NOTHING_NEW = "Sin novedades."


class ReportCatalogHealth:
    """Checks the catalog against its rules and last week's snapshot, and emails the result."""

    def __init__(
        self,
        source: CatalogHealthSource,
        snapshots: CatalogSnapshotRepository,
        wages: MinimumWageQuery,
        mailer: Mailer,
    ) -> None:
        self._source = source
        self._snapshots = snapshots
        self._wages = wages
        self._mailer = mailer

    def run(self, today: date) -> HealthReport:
        """Send the report of today and return it.

        The snapshot is saved after the email: if sending fails, the retry compares against
        the same week. Raises whatever the ports raise (MailError, database errors).
        """
        entries = self._source.entries()
        previous = self._snapshots.latest_before(today)
        wage = self._wages.get_wage(today.year)
        report = check_catalog(
            entries,
            self._source.run_days(),
            wage.amount_cop if wage else None,
            previous[1] if previous else None,
            taken_on=today,
            compared_with=previous[0] if previous else None,
        )
        self._mailer.send(health_email(report))
        self._snapshots.save(today, snapshot_of(entries))
        return report


def health_email(report: HealthReport) -> Email:
    """The report as an email in Spanish; one line when there is nothing to tell."""
    subject = f"Salud del catálogo, {report.taken_on.isoformat()}: " + (
        "sin novedades" if report.total == 0 else f"{report.total} por revisar"
    )
    if report.total == 0:
        return Email(subject=subject, text=NOTHING_NEW, html=f"<p>{NOTHING_NEW}</p>")
    since = f" desde el {report.compared_with.isoformat()}" if report.compared_with else ""
    sections: list[tuple[str, list[Finding]]] = [
        ("Siguen publicados, pero sin precio", report.without_price),
        (f"Cambios de estado o de VIS{since}", report.changes),
        ("Galerías que bajaron más de la mitad", report.shrunk_galleries),
        ("Dicen VIS y pasan el tope", report.over_vis_cap),
        ("Sin ubicación", report.without_location),
        ("Tipologías vigentes sin habitaciones", report.without_rooms),
    ]
    text: list[str] = []
    html: list[str] = []
    for title, findings in sections:
        if not findings:
            continue
        text += [
            f"{title} ({len(findings)})",
            *(f"- {f.project}: {f.detail}" for f in findings),
            "",
        ]
        # The names come from the developers' pages: untrusted, so escaped.
        items = "".join(
            f"<li><strong>{escape(f.project)}</strong>: {escape(f.detail)}</li>" for f in findings
        )
        html.append(f"<h2>{escape(title)} ({len(findings)})</h2><ul>{items}</ul>")
    return Email(subject=subject, text="\n".join(text).rstrip(), html="".join(html))

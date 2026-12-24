"""The weekly health report of the catalog (SPEC 16): check, email it, keep the snapshot.

It also tells how the invitations to open an account did that week (SPEC 17a).
"""

from collections.abc import Sequence
from datetime import date, timedelta
from html import escape

from sobreplano.domain.accounts import PromptReason, SignInMethod
from sobreplano.domain.catalog_health import (
    Finding,
    HealthReport,
    check_catalog,
    snapshot_of,
)
from sobreplano.domain.events import SiteEventKind, SiteTotals
from sobreplano.domain.mail import Email
from sobreplano.domain.ports import (
    CatalogHealthSource,
    CatalogSnapshotRepository,
    Mailer,
    MinimumWageQuery,
    SiteEventRepository,
)

NOTHING_NEW = "Sin novedades."
_REASONS = {
    PromptReason.HEADER: "Cabecera",
    PromptReason.ADVISOR_QUOTA: "Cupo del asesor",
    PromptReason.ADVISOR_BUDGET: "Presupuesto del asesor",
    PromptReason.FOLLOW: "Seguir un proyecto",
    PromptReason.SAVED_SEARCH: "Guardar una búsqueda",
    PromptReason.TOPIC: "Noticias",
}


class ReportCatalogHealth:
    """Checks the catalog against its rules and last week's snapshot, and emails the result."""

    def __init__(
        self,
        source: CatalogHealthSource,
        snapshots: CatalogSnapshotRepository,
        wages: MinimumWageQuery,
        site_events: SiteEventRepository,
        mailer: Mailer,
    ) -> None:
        self._source = source
        self._snapshots = snapshots
        self._wages = wages
        self._site_events = site_events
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
        # The seven whole days before today: a day in course would count short.
        week = self._site_events.totals(today - timedelta(days=7), today - timedelta(days=1))
        self._mailer.send(health_email(report, account_lines(week)))
        self._snapshots.save(today, snapshot_of(entries))
        return report


def account_lines(week: SiteTotals) -> list[str]:
    """How each reason to open an account did, in Spanish; empty in a week without any."""
    if not week.counts:
        return []
    lines: list[str] = []
    for reason, label in _REASONS.items():
        shown = week.of(SiteEventKind.AUTH_PROMPT, reason)
        created = week.of(SiteEventKind.ACCOUNT_CREATED, reason)
        line = f"{label}: {shown} invitaciones, {created} cuentas"
        if week.project_views:
            rate = f"{created * 1000 / week.project_views:.1f}".replace(".", ",")
            line += f", {rate} por cada 1.000 vistas de fichas"
        lines.append(line)
    google = week.of(SiteEventKind.SIGN_IN_METHOD, SignInMethod.GOOGLE)
    email = week.of(SiteEventKind.SIGN_IN_METHOD, SignInMethod.EMAIL)
    lines.append(f"Cuentas con Google: {google}; con código por correo: {email}")
    return [f"Cuentas del {week.since.isoformat()} al {week.until.isoformat()}", *lines]


def health_email(report: HealthReport, accounts: Sequence[str] = ()) -> Email:
    """The report as an email in Spanish; one line when there is nothing to tell.

    accounts is a title and its lines (account_lines), told after the findings.
    """
    subject = f"Salud del catálogo, {report.taken_on.isoformat()}: " + (
        "sin novedades" if report.total == 0 else f"{report.total} por revisar"
    )
    if report.total == 0:
        return _with_accounts(subject, [NOTHING_NEW, ""], [f"<p>{NOTHING_NEW}</p>"], accounts)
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
    return _with_accounts(subject, text, html, accounts)


def _with_accounts(
    subject: str, text: list[str], html: list[str], accounts: Sequence[str]
) -> Email:
    if accounts:
        title, *lines = accounts
        text = [*text, title, *(f"- {line}" for line in lines)]
        html = [*html, f"<h2>{title}</h2><ul>{''.join(f'<li>{line}</li>' for line in lines)}</ul>"]
    return Email(subject=subject, text="\n".join(text).rstrip(), html="".join(html))

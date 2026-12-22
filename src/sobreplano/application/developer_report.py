"""The monthly report of each developer (SPEC 16): build it, keep it, email it to the owner."""

import csv
import io
from html import escape

from sobreplano.domain.developer_report import DeveloperReport, Month, ProjectActivity
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.events import EventKind
from sobreplano.domain.mail import Attachment, Email
from sobreplano.domain.ports import DeveloperReportSource, Mailer, ReportStore

METHOD_NOTE = (
    "Conteos agregados sin cookies ni datos personales; una persona puede sumar varios clics. "
    "El único control contra clics repetidos es un límite por conexión y un filtro de bots."
)
HTML = "text/html"
CSV = "text/csv"
_LABELS = {
    EventKind.VIEW: "Vistas de la ficha",
    EventKind.SITE: "Sitio de la constructora",
    EventKind.WHATSAPP: "WhatsApp",
    EventKind.TOUR: "Recorrido",
    EventKind.VIDEO: "Video",
    EventKind.PLAN: "Plano",
    EventKind.ADVISOR_LINK: "Desde el asesor",
}
_MONTHS = [
    *("enero", "febrero", "marzo", "abril", "mayo", "junio"),
    *("julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"),
]
_STYLE = (
    "body{font:15px/1.5 system-ui,sans-serif;color:#1d2433;max-width:960px;margin:32px auto;"
    "padding:0 16px}table{border-collapse:collapse;width:100%}th,td{padding:6px 10px;"
    "border-bottom:1px solid #dfe3ea;text-align:right}th:first-child,td:first-child"
    "{text-align:left}small{color:#5b6475}h2{margin-top:32px}"
)
# A spreadsheet runs a cell that starts with one of these as a formula.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


class ReportDevelopers:
    """Builds the month's report of every developer, or of one, and stores it as HTML and CSV."""

    def __init__(self, source: DeveloperReportSource, store: ReportStore, mailer: Mailer) -> None:
        self._source = source
        self._store = store
        self._mailer = mailer

    def run(self, month: Month, developer: str | None = None) -> list[str]:
        """Store the reports, send them in one email and return where each file is.

        Raises:
            DomainValidationError: if there is no such developer.
            MailError: if the email cannot be sent; the files are already stored.
        """
        reports = self._source.reports(month)
        if developer is not None:
            known = ", ".join(report.slug for report in reports)
            reports = [report for report in reports if report.slug == developer]
            if not reports:
                raise DomainValidationError(f"no developer {developer!r}; there are: {known}")
        stored: list[str] = []
        attachments: list[Attachment] = []
        for report in reports:
            html = report_html(report)
            stored.append(self._store.save(f"{month}/{report.slug}.html", html, HTML))
            stored.append(self._store.save(f"{month}/{report.slug}.csv", report_csv(report), CSV))
            attachments.append(Attachment(f"sobreplano-{month}-{report.slug}.html", HTML, html))
        self._mailer.send(_email(month, reports, tuple(attachments)))
        return stored


def month_name(month: Month) -> str:
    """ "diciembre de 2026"."""
    return f"{_MONTHS[month.start.month - 1]} de {month.start.year}"


def report_csv(report: DeveloperReport) -> str:
    """One row per project and kind, with the month's total and the previous month's."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["mes", "proyecto", "slug", "tipo", "total", "mes_anterior"])
    for project in report.projects:
        for kind in EventKind:
            count, before = project.counts.get(kind, 0), project.previous.get(kind, 0)
            if count or before:
                previous = before if report.has_previous else ""
                writer.writerow(
                    [report.month, _cell(project.name), project.slug, kind, count, previous]
                )
    # The mark makes Excel read the accents as UTF-8.
    return "\ufeff" + out.getvalue()


def report_html(report: DeveloperReport) -> str:
    """The report as one page that stands alone, ready to forward. Names come from the
    developers' pages, so they are escaped."""
    title = f"{report.name} en Sobreplano, {month_name(report.month)}"
    compared = (
        f" Entre paréntesis, la variación frente a {month_name(report.month.previous)}."
        if report.has_previous
        else " Es el primer mes con conteos, así que no hay con qué comparar."
    )
    parts = [
        f"<h1>{escape(title)}</h1>",
        f"<p>{report.total(EventKind.VIEW)} vistas de sus fichas y {report.clicks_out} clics "
        f"hacia la constructora (sitio, WhatsApp y recorridos).{compared}</p>",
        "<h2>Vistas y clics por proyecto</h2>",
        _activity_table(report) if report.projects else "<p>Sin vistas ni clics este mes.</p>",
    ]
    if top := report.top():
        rows = "".join(f"<li>{escape(p.name)}: {p.clicks_out}</li>" for p in top)
        parts.append(f"<h2>Con más clics hacia la constructora</h2><ol>{rows}</ol>")
    parts += [
        "<h2>Lo que Sobreplano registró de su catálogo</h2>",
        f"<ul><li>Proyectos publicados: {report.listed_projects}</li>"
        f"<li>Precios observados: {report.observed_prices}</li>"
        f"<li>Cambios de precio: {len(report.price_changes)}</li></ul>",
        _changes_table(report),
        f"<h2>Método</h2><p>{METHOD_NOTE}</p>",
        '<p><a href="https://viviendasobreplano.com">viviendasobreplano.com</a></p>',
    ]
    return (
        f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>{escape(title)}'
        f"</title><style>{_STYLE}</style></head><body>{''.join(parts)}</body></html>"
    )


def _activity_table(report: DeveloperReport) -> str:
    def counts(count: int, before: int) -> str:
        # "+3", "-2" or a plain "0".
        change = f" <small>({count - before:{'+' if count != before else ''}d})</small>"
        change = change if report.has_previous else ""
        return f"<td>{count}{change}</td>"

    def row(project: ProjectActivity) -> str:
        cells = "".join(
            counts(project.counts.get(kind, 0), project.previous.get(kind, 0)) for kind in EventKind
        )
        return f"<tr><td>{escape(project.name)}</td>{cells}</tr>"

    head = "".join(f"<th>{_LABELS[kind]}</th>" for kind in EventKind)
    totals = "".join(counts(report.total(kind), report.previous_total(kind)) for kind in EventKind)
    return (
        f"<table><thead><tr><th>Proyecto</th>{head}</tr></thead><tbody>"
        f"{''.join(row(project) for project in report.projects)}</tbody>"
        f"<tfoot><tr><th>Total</th>{totals}</tr></tfoot></table>"
    )


def _changes_table(report: DeveloperReport) -> str:
    if not report.price_changes:
        return ""
    rows = "".join(
        f"<tr><td>{escape(c.project)}</td><td>{escape(c.unit_type or 'Precio del proyecto')}</td>"
        f"<td>{c.observed_on.isoformat()}</td><td>{_cop(c.before_cop)}</td>"
        f"<td>{_cop(c.after_cop)}</td><td>{(c.after_cop / c.before_cop - 1) * 100:+.1f} %</td></tr>"
        for c in report.price_changes
    )
    return (
        "<table><thead><tr><th>Proyecto</th><th>Tipología</th><th>Visto el</th><th>Antes</th>"
        f"<th>Después</th><th>Cambio</th></tr></thead><tbody>{rows}</tbody></table>"
    )


def _email(
    month: Month, reports: list[DeveloperReport], attachments: tuple[Attachment, ...]
) -> Email:
    lines = [
        f"{report.name}: {report.total(EventKind.VIEW)} vistas y {report.clicks_out} clics hacia "
        f"la constructora; {len(report.price_changes)} cambios de precio."
        for report in reports
    ]
    intro = "Los reportes van adjuntos, listos para reenviar."
    return Email(
        subject=f"Reporte de clics por constructora, {month_name(month)}",
        text="\n".join([intro, "", *lines, "", METHOD_NOTE]),
        html=f"<p>{intro}</p><ul>{''.join(f'<li>{escape(line)}</li>' for line in lines)}</ul>"
        f"<p>{METHOD_NOTE}</p>",
        attachments=attachments,
    )


def _cell(text: str) -> str:
    return f"'{text}" if text.startswith(_FORMULA_STARTS) else text


def _cop(amount: int) -> str:
    return "$" + f"{amount:,}".replace(",", ".")

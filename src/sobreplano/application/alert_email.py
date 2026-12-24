"""The words of the alerts (SPEC 17b): the daily email, and the owner's email of held changes.

Text and HTML in Spanish, with no image, no tracking and the kit's colors. Every name comes from
a developer's page or from a person, so it is escaped.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from html import escape

from sobreplano.domain.changes import Change, ChangeKind, HoldReason
from sobreplano.domain.digest import Digest, FoundProject, ProjectNews
from sobreplano.domain.mail import Email

SITE = "https://viviendasobreplano.com"
CONFIRM = "Precios que publica la constructora. Confírmalos con su sala de ventas."
NBSP = "\u00a0"
_MINUS = "\u2212"  # the hyphen reads as a dash before a number
_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
_REASONS = {
    HoldReason.BIG_MOVE: "un precio se movió más de 25 %",
    HoldReason.MANY_REPRICED: "cambiaron de precio más de 30 % de sus proyectos vigentes",
    HoldReason.MANY_LEAVING: "3 o más proyectos salieron o vendieron el mismo día",
}
# The kit's colors (web/src/styles/tokens.css); the system's font, since mail clients do not
# load Plus Jakarta Sans reliably.
_FONT = "font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
_INK, SOFT, PURPLE, _LINE = "#000929", "#4D5369", "#5245ED", "#F0EFFB"


@dataclass(frozen=True)
class AlertLinks:
    """Where the footer goes: what stops the emails, and where to choose them."""

    unsubscribe: str  # the page with the button: mail filters open the links by themselves
    one_click: str  # what the mail client's own button posts to (RFC 8058)
    choose: str = f"{SITE}/cuenta/#avisos"


def cop(amount: int) -> str:
    """Pesos as the site writes them: "$ 310.000.000", with a hard space."""
    return f"${NBSP}{amount:,}".replace(",", ".")


def short_date(day: date) -> str:
    """ "24 dic 2026"."""
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _day_before(day: date, change: date) -> str:
    """ "10 dic", with its year only if it is not the change's."""
    return short_date(day) if day.year != change.year else f"{day.day} {_MONTHS[day.month - 1]}"


def area(value: Decimal) -> str:
    """ "54,26 m²"; no decimals when there are none."""
    number = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{number}{NBSP}m²"


def percent(move: Decimal) -> str:
    """A signed percent with one decimal and a comma, as the site writes it."""
    value = (move * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
    return f"{_MINUS if value < 0 else '+'}{abs(value)}{NBSP}%".replace(".", ",")


def change_line(change: Change, *, named: bool = False) -> str:
    """One change in words. named adds the unit type's name, to tell two of one area apart."""
    size = area(change.area_m2) if change.area_m2 is not None else None
    if named and size and change.unit:
        size = f"{size} ({change.unit})"
    new = cop(change.new_price_cop) if change.new_price_cop is not None else ""
    match change.kind:
        case ChangeKind.PRICE_DOWN | ChangeKind.PRICE_UP:
            verb = "bajó" if change.kind is ChangeKind.PRICE_DOWN else "subió"
            old = cop(change.old_price_cop or 0)
            who = "El precio «desde»"
            if change.unit_id is not None:
                who = f"Apartamento {size}:" if size else f"{change.unit}:"
            if change.had_it_on is not None:
                day = _day_before(change.had_it_on, change.day)
                move = percent(change.move or Decimal(0))
                return (
                    f"{who} volvió a {new}, el precio que tenía el {day} (estaba en {old}, {move})"
                )
            return f"{who} {verb} de {old} a {new} ({percent(change.move or Decimal(0))})"
        case ChangeKind.FIRST_PRICE:
            return f"Ya tiene precio: desde {new}"
        case ChangeKind.NEW_UNIT:
            return f"Nueva tipología: {size or change.unit}, {new}"
        case ChangeKind.UNIT_SOLD:
            return f"Se vendió la tipología {f'de {size}' if size else change.unit}"
        case ChangeKind.ON_SALE:
            return "Pasó de lanzamiento a venta"
        case ChangeKind.SOLD_OUT:
            return "La constructora lo da por vendido"
        case ChangeKind.WITHDRAWN:
            return "Ya no aparece en el sitio de la constructora"
        case ChangeKind.BACK:
            return "Volvió al catálogo"


def subject_line(digest: Digest) -> str:
    """The subject: the fact when there is only one, else how many."""
    changes = sum(len(news.changes) for news in digest.projects)
    found = sum(len(news.projects) for news in digest.searches)
    if changes == 1 and not found:
        return _one_line(_single(digest.projects[0]))
    if not changes:
        if found == 1:
            search = digest.searches[0]
            return _one_line(f"{search.projects[0].project} cumple tu búsqueda «{search.name}»")
        return f"{found} proyectos nuevos en tus búsquedas"
    subject = f"{changes} {'cambio' if changes == 1 else 'cambios'} en tus proyectos"
    if found:
        nuevos = "proyecto nuevo" if found == 1 else "proyectos nuevos"
        subject += f" y {found} {nuevos} en tus búsquedas"
    return subject


def alert_links(token: str) -> AlertLinks:
    """The links of an account. In the page's, the token goes after #: no server logs it."""
    return AlertLinks(
        unsubscribe=f"{SITE}/alertas/baja/#{token}",
        one_click=f"{SITE}/api/alerts/unsubscribe?token={token}",
    )


def alert_email(digest: Digest, links: AlertLinks | None, to: str | None = None) -> Email:
    """The email of a digest. Without links (the owner's shadow copy) it has no footer."""
    text: list[str] = []
    html: list[str] = []
    for news in digest.projects:
        url = f"{SITE}/proyectos/{news.slug}/"
        lines = _lines(news)
        text += [news.project, *(f"- {line}" for line in lines), url, ""]
        items = "".join(f'<li style="margin:0 0 6px">{escape(line)}</li>' for line in lines)
        html.append(card(news.project, url, f'<ul style="margin:0;padding-left:18px">{items}</ul>'))
    for search in digest.searches:
        title = f"Empezaron a cumplir «{search.name}»"
        text += [title]
        items = ""
        for project in search.projects:
            url = f"{SITE}/proyectos/{project.slug}/"
            text += [f"- {project.project}, {from_price(project)}", f"  {url}"]
            items += (
                f'<li style="margin:0 0 6px"><a href="{escape(url)}" style="color:{PURPLE}">'
                f"{escape(project.project)}</a>, {escape(from_price(project))}</li>"
            )
        text.append("")
        html.append(card(title, None, f'<ul style="margin:0;padding-left:18px">{items}</ul>'))
    text.append(CONFIRM)
    html.append(f'<p style="margin:24px 0 0;color:{SOFT};font-size:14px">{CONFIRM}</p>')
    return finished(subject_line(digest), text, html, links, to)


def finished(
    subject: str, text: list[str], html: list[str], links: AlertLinks | None, to: str | None
) -> Email:
    """The email with the way out at its foot. Without links, a copy for the owner, it has none."""
    if links is None:
        return Email(subject, "\n".join(text), page("".join(html)), to=to)
    text = [
        *text,
        "",
        "Recibes este correo porque pediste avisos en Sobreplano.",
        f"Elegir qué me llega: {links.choose}",
        f"No quiero más avisos: {links.unsubscribe}",
    ]
    style = f"color:{SOFT}"
    foot = (
        f'<p style="margin:16px 0 0;color:{SOFT};font-size:14px">'
        "Recibes este correo porque pediste avisos en Sobreplano.<br>"
        f'<a href="{escape(links.choose)}" style="{style}">Elegir qué me llega</a> · '
        f'<a href="{escape(links.unsubscribe)}" style="{style}">No quiero más avisos</a></p>'
    )
    body = page("".join([*html, foot]))
    return Email(subject, "\n".join(text), body, to=to, headers=unsubscribe_headers(links))


def unsubscribe_headers(links: AlertLinks) -> dict[str, str]:
    """What makes Gmail and the others show their own unsubscribe button (RFC 8058)."""
    return {
        "List-Unsubscribe": f"<{links.one_click}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


def page(body: str) -> str:
    """The frame of every alert: one column that fits a phone."""
    return (
        '<!doctype html><html lang="es"><body style="margin:0;background:#FFFFFF">'
        f'<div style="max-width:560px;margin:0 auto;padding:24px 16px;color:{_INK};'
        f'font-size:16px;line-height:1.5;{_FONT}">{body}</div></body></html>'
    )


def held_email(changes: Sequence[Change], today: date) -> Email:
    """The held changes of a day, for the owner, with the commands that decide about them."""
    by_developer: dict[str, list[Change]] = defaultdict(list)
    for change in changes:
        by_developer[change.developer_slug].append(change)
    text: list[str] = []
    html: list[str] = []
    for developer, own in sorted(by_developer.items()):
        reasons = "; ".join(sorted({_REASONS[c.held] for c in own if c.held is not None}))
        lines = [f"{c.project}: {change_line(c, named=True)}" for c in own]
        base = f"release_changes --developer {developer} --day {today.isoformat()}"
        commands = [f"{base} --release", f"{base} --discard"]
        text += [f"{developer}: {reasons}", *(f"- {line}" for line in lines), "", *commands, ""]
        items = "".join(f"<li>{escape(line)}</li>" for line in lines)
        html.append(
            f"<h2>{escape(developer)}</h2><p>{escape(reasons)}</p><ul>{items}</ul>"
            f"<pre>{escape(chr(10).join(commands))}</pre>"
        )
    count = f"{len(changes)} {'cambio retenido' if len(changes) == 1 else 'cambios retenidos'}"
    return Email(f"Avisos, {today.isoformat()}: {count}", "\n".join(text), page("".join(html)))


def _lines(news: ProjectNews) -> list[str]:
    return [
        f"{change_line(change, named=_shared(change, news))} · {short_date(change.day)}"
        for change in news.changes
    ]


def _shared(change: Change, news: ProjectNews) -> bool:
    """Whether another unit type of the same area changed too, so the area does not name it."""
    if change.area_m2 is None:
        return False
    return len({c.unit_id for c in news.changes if c.area_m2 == change.area_m2}) > 1


def _single(news: ProjectNews) -> str:
    change, name = news.changes[0], news.project
    price = cop(change.new_price_cop) if change.new_price_cop is not None else ""
    if change.had_it_on is not None:
        return f"{name} volvió a {price}"
    return {
        ChangeKind.PRICE_DOWN: f"{name} bajó a {price}",
        ChangeKind.PRICE_UP: f"{name} subió a {price}",
        ChangeKind.FIRST_PRICE: f"{name} ya tiene precio: desde {price}",
        ChangeKind.NEW_UNIT: f"{name} tiene una tipología nueva",
        ChangeKind.UNIT_SOLD: f"Se vendió una tipología de {name}",
        ChangeKind.ON_SALE: f"{name} pasó de lanzamiento a venta",
        ChangeKind.SOLD_OUT: f"La constructora da por vendido {name}",
        ChangeKind.WITHDRAWN: f"{name} ya no aparece en el sitio de la constructora",
        ChangeKind.BACK: f"{name} volvió al catálogo",
    }[change.kind]


def from_price(project: FoundProject) -> str:
    """ "desde $ 245.000.000 · 24 dic 2026"."""
    if project.from_price_cop is None or project.seen_on is None:
        return "sin precio publicado"
    return f"desde {cop(project.from_price_cop)} · {short_date(project.seen_on)}"


def card(title: str, url: str | None, body: str) -> str:
    """A box with a heading, which links to the project's page if there is one."""
    heading = escape(title)
    if url is not None:
        heading = f'<a href="{escape(url)}" style="color:{_INK};text-decoration:none">{heading}</a>'
    link = (
        ""
        if url is None
        else (
            f'<p style="margin:12px 0 0"><a href="{escape(url)}" '
            f'style="color:{PURPLE};font-weight:600">Ver la ficha</a></p>'
        )
    )
    return (
        f'<div style="margin:0 0 16px;padding:16px;border:2px solid {_LINE};border-radius:8px">'
        f'<h2 style="margin:0 0 8px;font-size:18px">{heading}</h2>{body}{link}</div>'
    )


def _one_line(text: str) -> str:
    """A header takes no line break, and the names are not ours."""
    return " ".join(text.replace(NBSP, "\0").split()).replace("\0", NBSP)


def held_lines(changes: Iterable[Change]) -> list[str]:
    """One line per held change, for the command that releases them."""
    return [
        f"{c.day} {c.developer_slug} {c.project}: {change_line(c, named=True)}" for c in changes
    ]

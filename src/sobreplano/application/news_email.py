"""The words of a news email (SPEC 17b): the reviewed text, its source and, for the wage, which of
the followed projects are under the new VIS cap."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from sobreplano.application.alert_email import (
    CONFIRM,
    PURPLE,
    SITE,
    SOFT,
    AlertLinks,
    card,
    cop,
    finished,
    from_price,
)
from sobreplano.domain.digest import FoundProject
from sobreplano.domain.mail import Email
from sobreplano.domain.news import LINK, News

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_NOT_A_RULING = (
    "Es una cuenta con el precio «desde» publicado. Si un proyecto es VIS, lo confirma su "
    "constructora."
)


@dataclass(frozen=True)
class CapBlock:
    """The followed projects with a price, by the side of the year's VIS cap they fall on."""

    year: int
    cap_cop: int
    under: tuple[FoundProject, ...]
    over: tuple[FoundProject, ...]


def news_email(
    news: News, block: CapBlock | None, links: AlertLinks | None, to: str | None = None
) -> Email:
    """The email of a news. It never says the person's income nor caja."""
    text: list[str] = []
    html: list[str] = []
    for part in re.split(r"\n\s*\n", news.body):
        lines = [line.strip() for line in part.splitlines()]
        if all(line.startswith("- ") for line in lines):
            text += [*(_plain(line) for line in lines), ""]
            items = "".join(f'<li style="margin:0 0 6px">{_rich(line[2:])}</li>' for line in lines)
            html.append(f'<ul style="margin:0 0 16px;padding-left:18px">{items}</ul>')
        else:
            paragraph = " ".join(lines)
            text += [_plain(paragraph), ""]
            html.append(f'<p style="margin:0 0 16px">{_rich(paragraph)}</p>')
    if block is not None and (block.under or block.over):
        _add_block(block, text, html)
    text.append(f"Fuente oficial: {news.source}, {news.source_url}")
    html.append(
        f'<p style="margin:0;color:{SOFT};font-size:14px">Fuente oficial: '
        f'<a href="{escape(news.source_url)}" style="color:{PURPLE}">{escape(news.source)}</a></p>'
    )
    return finished(news.title, text, html, links, to)


def _add_block(block: CapBlock, text: list[str], html: list[str]) -> None:
    title = f"Lo que sigues y el tope VIS de {block.year}: {cop(block.cap_cop)}"
    text += [title, ""]
    inner = ""
    for label, projects in (
        ("Quedan bajo el tope", block.under),
        ("Quedan por encima", block.over),
    ):
        if projects:
            text += [f"{label}:", *_text_list(projects), ""]
            inner += f'<p style="margin:0 0 6px;font-weight:600">{label}</p>{_html_list(projects)}'
    text += [f"{_NOT_A_RULING} {CONFIRM}", ""]
    inner += f'<p style="margin:0;color:{SOFT};font-size:14px">{_NOT_A_RULING} {CONFIRM}</p>'
    html.append(card(title, None, inner))


def _text_list(projects: Sequence[FoundProject]) -> list[str]:
    return [f"- {p.project}, {from_price(p)}\n  {SITE}/proyectos/{p.slug}/" for p in projects]


def _html_list(projects: Sequence[FoundProject]) -> str:
    items = "".join(
        f'<li style="margin:0 0 6px"><a href="{SITE}/proyectos/{escape(p.slug)}/" '
        f'style="color:{PURPLE}">{escape(p.project)}</a>, {escape(from_price(p))}</li>'
        for p in projects
    )
    return f'<ul style="margin:0 0 12px;padding-left:18px">{items}</ul>'


def _plain(line: str) -> str:
    return _BOLD.sub(r"\1", LINK.sub(r"\1 (\2)", line))


def _rich(line: str) -> str:
    linked = LINK.sub(rf'<a href="\2" style="color:{PURPLE}">\1</a>', escape(line, quote=False))
    return _BOLD.sub(r"<strong>\1</strong>", linked)

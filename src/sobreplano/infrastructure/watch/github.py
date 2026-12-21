"""Actions of the corpus watch on GitHub (SPEC 15c): issues, the "source down" alert and the
minimum wage PR, through the REST API with the bot's fine-grained token.

The token (WATCH_BOT_TOKEN) is scoped to this repository: contents, pull requests and issues.
A PR opened with the workflow's GITHUB_TOKEN would not trigger CI, hence the token. Every issue
and PR carries the label corpus-watch and a marker with its watch key, so a norm gets one issue
whatever source found it, and a second run finds it again. Nothing here ever merges.
"""

import base64
import re
from datetime import date
from typing import Any, Self

import httpx

from sobreplano.domain.errors import WatchActionError
from sobreplano.domain.watch import (
    NEW_DOCUMENT,
    NORM_KINDS,
    Candidate,
    ChangeKind,
    Classification,
    ItemKind,
    WageFinding,
)
from sobreplano.infrastructure.watch.manifest_edit import add_wage_row

API = "https://api.github.com"
LABEL = "corpus-watch"
LABEL_COLOR = "0e8a16"
MANIFEST = "corpus/manifest.yaml"
MAX_PAGES = 10  # 1,000 issues: years of the watch
TIMEOUT_SECONDS = 30.0
_MARKER = re.compile(r"<!-- watch-key: ([^ ]+) -->")
_KIND_LABELS = {
    ItemKind.LAW: "Ley",
    ItemKind.DECREE: "Decreto",
    ItemKind.RESOLUTION: "Resolución",
    ItemKind.CIRCULAR: "Circular",
}
# What to do, by kind of change: the steps of docs/regulations.md that apply.
_STEPS = {
    ChangeKind.NEW_NORM: (
        "Leer la norma en la fuente oficial. Si entra al corpus, seguir «Adding a document» "
        "de `docs/regulations.md` (manifiesto, transcripción revisada, corrida en seco, "
        "`--apply`); si no, cerrar el issue con el motivo."
    ),
    ChangeKind.AMENDMENT: (
        "Seguir «A new version of an article» de `docs/regulations.md`: versión nueva con "
        "`valid_from`, `amended_by` y `source_url`, `valid_to` a la anterior y transcripción "
        "revisada contra la fuente; luego la corrida en seco."
    ),
    ChangeKind.REPEAL: (
        "Confirmar la derogatoria en la fuente oficial y cerrar los pasajes afectados con "
        "`valid_to` (o el documento con `status: repealed`); luego la corrida en seco."
    ),
    ChangeKind.MINIMUM_WAGE: (
        "Seguir «January: the new minimum wage» de `docs/regulations.md`: la fila de "
        "`minimum_wages` con el decreto y su fuente oficial."
    ),
    ChangeKind.PROGRAM: (
        "Revisar la ficha o la circular del programa en el corpus; si cambia lo que el "
        "asesor dice (fechas, cupos, requisitos), actualizarla o agregar el documento nuevo."
    ),
    ChangeKind.PAGE_UPDATE: (
        "Comparar el cambio con la ficha que cita la página y actualizarla, con la fecha de "
        "consulta nueva en su front matter."
    ),
    ChangeKind.DRAFT: (
        "Revisar si es el proyecto que ya está en el corpus (y cambió) o uno nuevo que el "
        "asesor deba mencionar como proyecto; los proyectos no son ley."
    ),
}


class GitHubActions:
    """WatchActions over GitHub's REST API for one repository."""

    def __init__(
        self,
        token: str,
        repository: str,
        today: date,
        model: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not token:
            raise WatchActionError("WATCH_BOT_TOKEN is not set")
        self._repository = repository
        self._today = today
        self._model = model
        self._client = httpx.Client(
            base_url=f"{API}/repos/{repository}",
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=TIMEOUT_SECONDS,
        )
        self._label_ready = False

    def known_keys(self) -> set[str]:
        """Watch keys of every issue and PR with the label, open or closed.

        Raises:
            WatchActionError: if GitHub refuses.
        """
        keys: set[str] = set()
        for page in range(1, MAX_PAGES + 1):
            params: dict[str, str | int] = {
                "labels": LABEL,
                "state": "all",
                "per_page": 100,
                "page": page,
            }
            issues: list[dict[str, Any]] = self._call("GET", "/issues", params=params)
            for issue in issues:
                keys.update(_MARKER.findall(issue.get("body") or ""))
            if len(issues) < 100:
                break
        return keys

    def open_issue(self, candidate: Candidate) -> str:
        """One issue for the candidate, with its marker. Returns its URL.

        Raises:
            WatchActionError: if GitHub refuses.
        """
        return self._issue(issue_title(candidate), issue_body(candidate, self._model))

    def source_down(self, source: str, reason: str) -> str:
        """An issue saying a source failed three runs in a row (or went quiet)."""
        body = (
            f"La fuente `{source}` de la vigilancia de normas falló tres corridas seguidas "
            f"(o dejó de traer elementos).\n\nÚltimo error: {_safe(reason)[:500]}\n\n"
            "Revisar si cambió su HTML, su `robots.txt` o su API, y la página de la fuente en "
            "`docs/regulations.md`. La vigilancia sigue con las demás fuentes.\n\n"
            f"<!-- watch-key: fuente-caida-{source}-{self._today.isoformat()} -->\n"
        )
        return self._issue(f"Normas: fuente caída — {source}", body)

    def propose_wage(self, finding: WageFinding) -> str:
        """A branch with the wage row added to the manifest, and a PR to main. Returns its URL.

        Raises:
            WatchActionError: if the row cannot be added or GitHub refuses.
        """
        main: dict[str, Any] = self._call("GET", "/git/ref/heads/main")
        current: dict[str, Any] = self._call("GET", f"/contents/{MANIFEST}", params={"ref": "main"})
        text = base64.b64decode(current["content"]).decode("utf-8")
        edited = add_wage_row(text, finding)
        branch = f"watch-salario-{finding.year}"
        self._call(
            "POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": main["object"]["sha"]}
        )
        self._call(
            "PUT",
            f"/contents/{MANIFEST}",
            json={
                "message": f"feat: salario mínimo de {finding.year} ({finding.decree})",
                "content": base64.b64encode(edited.encode("utf-8")).decode("ascii"),
                "sha": current["sha"],
                "branch": branch,
            },
        )
        pull: dict[str, Any] = self._call(
            "POST",
            "/pulls",
            json={
                "title": f"Normas: salario mínimo de {finding.year} ({finding.decree})",
                "head": branch,
                "base": "main",
                "body": wage_body(finding),
            },
        )
        self._ensure_label()
        self._call("POST", f"/issues/{pull['number']}/labels", json={"labels": [LABEL]})
        return str(pull["html_url"])

    def _issue(self, title: str, body: str) -> str:
        self._ensure_label()
        issue: dict[str, Any] = self._call(
            "POST", "/issues", json={"title": title[:250], "body": body, "labels": [LABEL]}
        )
        return str(issue["html_url"])

    def _ensure_label(self) -> None:
        if self._label_ready:
            return
        response = self._client.get(f"/labels/{LABEL}")
        if response.status_code == 404:
            self._call(
                "POST",
                "/labels",
                json={
                    "name": LABEL,
                    "color": LABEL_COLOR,
                    "description": "Vigilancia del corpus de normas (SPEC 15c)",
                },
            )
        self._label_ready = True

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise WatchActionError(f"github {method} {path}: {type(error).__name__}") from error
        if response.status_code >= 300:
            message = response.json().get("message", "") if response.content else ""
            raise WatchActionError(f"github {method} {path}: HTTP {response.status_code} {message}")
        return response.json() if response.content else {}

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def issue_title(candidate: Candidate) -> str:
    """ "Normas: Decreto 0159 de 2026 — Ministerio del Trabajo", or the item's title."""
    item = candidate.item
    label = _KIND_LABELS.get(item.kind)
    if item.kind in NORM_KINDS and label and item.number and item.issued_on is not None:
        title = f"Normas: {label} {item.number} de {item.issued_on.year}"
    else:
        title = f"Normas: {item.title}"
    if item.entity:
        title += f" — {item.entity}"
    return _safe(title)[:200]


def issue_body(candidate: Candidate, model: str) -> str:
    """The issue's text: link, date, sources, the model's reading, what to do, the marker.

    The item's excerpt is not copied: it is the source's text, which may name people.
    """
    item = candidate.item
    reading = candidate.classification
    lines = [
        f"**{_safe(item.title)}**",
        "",
        f"- Enlace oficial: {item.url}",
        f"- Fecha: {item.issued_on.isoformat() if item.issued_on else 'sin fecha'}",
        f"- Encontrado por: {', '.join(candidate.sources)}",
    ]
    if reading is not None:
        affects = ", ".join(f"`{slug}`" for slug in reading.affects)
        lines += [
            f"- Tipo de cambio: `{reading.change.value}` (relevante: `{reading.relevant.value}`)",
            f"- Documentos del corpus: {affects}",
            "",
            f"**Lectura** (`{model}`, puede equivocarse): {_safe(reading.summary)}",
            "",
            f"**Qué hacer:** {steps(reading)}",
        ]
    else:
        lines += [
            "",
            f"**Sin clasificar** ({_safe(candidate.error or 'error')}): leer el elemento en "
            "la fuente y decidir si toca el corpus.",
        ]
    lines += ["", f"<!-- watch-key: {candidate.key} -->", ""]
    return "\n".join(lines)


def steps(reading: Classification) -> str:
    """What to do with the issue. An amendment or a repeal of a norm the corpus does not have
    (affects only "new") has no corpus version to write: it is read like a new norm."""
    change = reading.change
    if change in (ChangeKind.AMENDMENT, ChangeKind.REPEAL) and reading.affects == (NEW_DOCUMENT,):
        change = ChangeKind.NEW_NORM
    return _STEPS[change]


def wage_body(finding: WageFinding) -> str:
    """The wage PR's text: both readings, the row and what the reviewer must check."""
    return "\n".join(
        [
            f"La vigilancia encontró el {finding.decree}, que fija el salario mínimo de "
            f"{finding.year}.",
            "",
            f"- Monto en el Diario Oficial (SIDN): **{finding.amount}** — {finding.official_url}",
            f"- Monto en el normograma de Cancillería: **{finding.check_amount}** — "
            f"{finding.check_url}",
            "",
            "El PR agrega la fila a `minimum_wages` con el PDF del SIDN como `source_url`.",
            "",
            "Antes de fusionar: abrir el PDF y confirmar número, fecha y monto; correr la "
            "corrida en seco (`uv run --env-file .env python -m "
            "sobreplano.interface.cli.ingest_regulations`). Al fusionar, la ingesta en la nube "
            "espera la aprobación del environment `corpus`. **Este PR nunca se fusiona solo.**",
            "",
            f"<!-- watch-key: {finding.key} -->",
            "",
        ]
    )


def _safe(text: str) -> str:
    """Text from a source, harmless in GitHub Markdown: no mentions, no HTML comments."""
    return text.replace("@", "(at)").replace("<!--", "").replace("-->", "")

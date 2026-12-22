"""The monthly report's HTML, CSV and email, and where they are stored (SPEC 16)."""

import csv
import io
from datetime import date
from pathlib import Path

import pytest

from sobreplano.application.developer_report import (
    METHOD_NOTE,
    ReportDevelopers,
    report_csv,
    report_html,
)
from sobreplano.domain.developer_report import DeveloperReport, Month, PriceChange, ProjectActivity
from sobreplano.domain.errors import DomainValidationError
from sobreplano.domain.events import EventKind
from sobreplano.domain.mail import Email
from sobreplano.infrastructure.reports.store import (
    FileReportStore,
    S3ReportStore,
    build_report_store,
)

MONTH = Month.parse("2027-01")


def make_report(slug: str = "ejemplo", *, has_previous: bool = True) -> DeveloperReport:
    return DeveloperReport(
        slug=slug,
        name="Ejemplo & Cía",
        month=MONTH,
        projects=[
            ProjectActivity(
                "torre",
                "=Torre <b>Ñ</b>",
                {EventKind.VIEW: 12, EventKind.WHATSAPP: 3},
                {EventKind.VIEW: 20} if has_previous else {},
            )
        ],
        has_previous=has_previous,
        listed_projects=4,
        observed_prices=310,
        price_changes=[
            PriceChange("Torre", "Tipo A", date(2027, 1, 9), 300_000_000, 315_000_000),
            PriceChange("Torre", None, date(2027, 1, 12), 280_000_000, 270_000_000),
        ],
    )


class Reports:
    def reports(self, month: Month) -> list[DeveloperReport]:
        assert month == MONTH
        return [make_report("capital"), make_report("londono")]


class Outbox:
    def __init__(self) -> None:
        self.sent: list[Email] = []

    def send(self, email: Email) -> None:
        self.sent.append(email)


def test_the_page_has_counts_with_their_change_facts_and_the_method_note() -> None:
    html = report_html(make_report())
    assert "Ejemplo &amp; Cía en Sobreplano, enero de 2027" in html
    assert "<td>12 <small>(-8)</small></td>" in html
    assert "variación frente a diciembre de 2026" in html
    assert "Proyectos publicados: 4" in html
    assert "Precios observados: 310" in html
    assert "Cambios de precio: 2" in html
    assert "<td>$300.000.000</td><td>$315.000.000</td><td>+5.0 %</td>" in html
    assert "Precio del proyecto" in html
    assert METHOD_NOTE in html
    # Names come from the developers' pages.
    assert "<b>" not in html
    # It stands alone: nothing to load when it is forwarded.
    assert "src=" not in html


def test_the_first_month_says_there_is_nothing_to_compare_with() -> None:
    html = report_html(make_report(has_previous=False))
    assert "primer mes con conteos" in html
    assert "<td>12</td>" in html


def test_the_csv_has_a_row_per_project_and_kind_and_no_formula() -> None:
    text = report_csv(make_report())
    rows = list(csv.DictReader(io.StringIO(text.removeprefix("\ufeff"))))
    assert [(r["tipo"], r["total"], r["mes_anterior"]) for r in rows] == [
        ("view", "12", "20"),
        ("whatsapp", "3", "0"),
    ]
    assert rows[0]["mes"] == "2027-01"
    assert rows[0]["proyecto"].startswith("'=")


def test_every_developer_is_stored_and_goes_attached_in_one_email(tmp_path: Path) -> None:
    outbox = Outbox()
    stored = ReportDevelopers(Reports(), FileReportStore(tmp_path), outbox).run(MONTH)
    names = [Path(path).relative_to(tmp_path).as_posix() for path in stored]
    assert names == [
        "2027-01/capital.html",
        "2027-01/capital.csv",
        "2027-01/londono.html",
        "2027-01/londono.csv",
    ]
    [email] = outbox.sent
    assert email.subject == "Reporte de clics por constructora, enero de 2027"
    assert [(a.filename, a.media_type) for a in email.attachments] == [
        ("sobreplano-2027-01-capital.html", "text/html"),
        ("sobreplano-2027-01-londono.html", "text/html"),
    ]
    assert email.attachments[0].content == Path(stored[0]).read_text(encoding="utf-8")


def test_one_developer_alone_and_an_unknown_one(tmp_path: Path) -> None:
    outbox = Outbox()
    report = ReportDevelopers(Reports(), FileReportStore(tmp_path), outbox)
    assert len(report.run(MONTH, "londono")) == 2
    with pytest.raises(DomainValidationError, match="capital, londono"):
        report.run(MONTH, "otra")
    assert len(outbox.sent) == 1


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> object:
        self.objects[f"{Bucket}/{Key}"] = (Body, ContentType)
        return {}


def test_s3_keeps_the_file_in_utf8() -> None:
    client = FakeS3()
    where = S3ReportStore("reports", client).save("2027-01/a.html", "Cía", "text/html")
    assert where == "s3://reports/2027-01/a.html"
    assert client.objects["reports/2027-01/a.html"] == (
        "Cía".encode(),
        "text/html; charset=utf-8",
    )


@pytest.mark.parametrize("target", ["s3://", "s3://bucket/folder"])
def test_a_bad_bucket_is_refused(target: str) -> None:
    with pytest.raises(ValueError, match="REPORT_STORE"):
        build_report_store(target)

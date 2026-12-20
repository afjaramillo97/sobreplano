"""A published legal text never changes: pinned notice hashes, the seed, and no placeholders."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

from sobreplano.domain.consent import notice_hash

ROOT = Path(__file__).resolve().parents[2]
LEGAL = ROOT / "legal"

# Every published notice and its hash. A new version is a new file and a new line here;
# editing a published file breaks this test (legal/README.md, rule 1).
PUBLISHED_NOTICES = {
    "advisor_profile/v1.es.md": "e2820ffcc8607470f288c2f1173bf0453462d60df128e2e988c18adefa8874d5",
    "advisor_profile/v1.en.md": "552e2cbd7e1006906640d6c327949ebf9b9d8b1787af359550dd34b04d2c8794",
}
PLACEHOLDERS = ("[dirección de correspondencia]", "[teléfono]", "[fecha de publicación]")


def _migration_0012() -> ModuleType:
    path = ROOT / "migrations" / "versions" / "0012_consents_and_brackets.py"
    spec = importlib.util.spec_from_file_location("migration_0012", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("name", "digest"), PUBLISHED_NOTICES.items())
def test_published_notice_keeps_its_hash(name: str, digest: str) -> None:
    assert notice_hash((LEGAL / "notices" / name).read_text(encoding="utf-8")) == digest


def test_every_notice_file_is_pinned() -> None:
    files = {
        path.relative_to(LEGAL / "notices").as_posix()
        for path in (LEGAL / "notices" / "advisor_profile").glob("v*.md")
    }
    assert files == set(PUBLISHED_NOTICES)


def test_the_seeded_purpose_has_the_files_hashes() -> None:
    seeded = _migration_0012().ADVISOR_PROFILE_V1_HASHES
    assert seeded == {
        "es": PUBLISHED_NOTICES["advisor_profile/v1.es.md"],
        "en": PUBLISHED_NOTICES["advisor_profile/v1.en.md"],
    }


@pytest.mark.parametrize("path", sorted((LEGAL / "policy").glob("v*.md")), ids=lambda p: p.name)
def test_published_policy_has_no_placeholder(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    assert [marker for marker in PLACEHOLDERS if marker in content] == []


@pytest.mark.parametrize("language", ["es", "en"])
def test_profile_notice_has_two_checkboxes(language: str) -> None:
    content = (LEGAL / "notices" / "advisor_profile" / f"v1.{language}.md").read_text()
    assert sum(line.startswith("- [ ] ") for line in content.splitlines()) == 2

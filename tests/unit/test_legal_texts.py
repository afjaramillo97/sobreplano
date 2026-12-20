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
    "advisor_profile/v1.es.md": "74dbf30eefc2c20a4824e3968b7311f6f6b082858d3e504c0f37a6e6adfc1c2b",
    "advisor_profile/v1.en.md": "8d30aa7d282dd41e06d19e291ff32734df7895c8126f87bb61e0ce72fd9c29e2",
}
PLACEHOLDERS = ("[dirección de correspondencia]", "[teléfono]", "[fecha de publicación]")


def _migration_0013() -> ModuleType:
    path = ROOT / "migrations" / "versions" / "0013_advisor_profile_notice_v1.py"
    spec = importlib.util.spec_from_file_location("migration_0013", path)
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
    seeded = _migration_0013().ADVISOR_PROFILE_V1_HASHES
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

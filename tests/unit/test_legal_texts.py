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
    "account/v1.es.md": "76f98214b84ef30f49c3ce1fe533ef9e834e1a0925a43a916205859b8ab86a94",
    "account/v1.en.md": "944ec9d8ef58f8c990c509ae3c60396439acedee40cc7f74b59ee9021f8ecddc",
    "alerts/v1.es.md": "4e3a2061f5c850d821be6cca51a55d0f0e195645685682f71ad78443ad690d74",
    "alerts/v1.en.md": "e266b1bebd32c58f88e9a85c1902e4b104f8e0cd5960397ec8d70e1f1a28c15f",
}
PLACEHOLDERS = ("[dirección de correspondencia]", "[teléfono]", "[fecha de publicación]")


def _migration(name: str) -> ModuleType:
    path = ROOT / "migrations" / "versions" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"migration_{name}", path)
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
        for purpose in ("advisor_profile", "account", "alerts")
        for path in (LEGAL / "notices" / purpose).glob("v*.md")
    }
    assert files == set(PUBLISHED_NOTICES)


@pytest.mark.parametrize(
    ("purpose", "migration", "constant"),
    [
        ("advisor_profile", "0013_advisor_profile_notice_v1", "ADVISOR_PROFILE_V1_HASHES"),
        ("account", "0017_account_notice_v1", "ACCOUNT_V1_HASHES"),
        ("alerts", "0019_alerts_notice_v1", "ALERTS_V1_HASHES"),
    ],
)
def test_the_seeded_purpose_has_the_files_hashes(
    purpose: str, migration: str, constant: str
) -> None:
    assert getattr(_migration(migration), constant) == {
        "es": PUBLISHED_NOTICES[f"{purpose}/v1.es.md"],
        "en": PUBLISHED_NOTICES[f"{purpose}/v1.en.md"],
    }


@pytest.mark.parametrize("path", sorted((LEGAL / "policy").glob("v*.md")), ids=lambda p: p.name)
def test_published_policy_has_no_placeholder(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    assert [marker for marker in PLACEHOLDERS if marker in content] == []


@pytest.mark.parametrize("name", PUBLISHED_NOTICES)
def test_a_notice_has_its_permission_and_asks_the_age_once(name: str) -> None:
    content = (LEGAL / "notices" / name).read_text(encoding="utf-8")
    # The alerts ask an account that already confirmed it.
    boxes = 1 if name.startswith("alerts/") else 2
    assert sum(line.startswith("- [ ] ") for line in content.splitlines()) == boxes

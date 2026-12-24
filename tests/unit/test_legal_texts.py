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
    "advisor_profile/v2.es.md": "a2f4e56ea248488fdcff14bf281dad6a217c8af8362be717210f2c2f54284cd9",
    "advisor_profile/v2.en.md": "7681da700addf88186d39fed2c27da69175938ca2742b1ac8b9b403261144812",
    "alerts/v2.es.md": "010e3b339386ea6b045ec04560982e0ea67f126fac80462931381f9f14176d94",
    "alerts/v2.en.md": "efbeb88007d536c8679f266563776b4f0b6be8e3c0a9f4c3231c87a7acf404b2",
    "account_sync/v1.es.md": "49140bcfbadeefcfdaf1dbcf4238e8dd5660e73e5f696deff2f106958eea80fb",
    "account_sync/v1.en.md": "3aaca4c8fc08ea5bac78123080caee434c9d47ff989d377390e1d58295c0469b",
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
        for purpose in ("advisor_profile", "account", "alerts", "account_sync")
        for path in (LEGAL / "notices" / purpose).glob("v*.md")
    }
    assert files == set(PUBLISHED_NOTICES)


@pytest.mark.parametrize(
    ("notice", "migration", "constant"),
    [
        ("advisor_profile/v1", "0013_advisor_profile_notice_v1", "ADVISOR_PROFILE_V1_HASHES"),
        ("account/v1", "0017_account_notice_v1", "ACCOUNT_V1_HASHES"),
        ("alerts/v1", "0019_alerts_notice_v1", "ALERTS_V1_HASHES"),
        ("advisor_profile/v2", "0020_account_data", "ADVISOR_PROFILE_V2_HASHES"),
        ("alerts/v2", "0020_account_data", "ALERTS_V2_HASHES"),
        ("account_sync/v1", "0020_account_data", "ACCOUNT_SYNC_V1_HASHES"),
    ],
)
def test_the_seeded_purpose_has_the_files_hashes(
    notice: str, migration: str, constant: str
) -> None:
    assert getattr(_migration(migration), constant) == {
        "es": PUBLISHED_NOTICES[f"{notice}.es.md"],
        "en": PUBLISHED_NOTICES[f"{notice}.en.md"],
    }


@pytest.mark.parametrize("path", sorted((LEGAL / "policy").glob("v*.md")), ids=lambda p: p.name)
def test_published_policy_has_no_placeholder(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    assert [marker for marker in PLACEHOLDERS if marker in content] == []


@pytest.mark.parametrize("name", PUBLISHED_NOTICES)
def test_a_notice_has_its_permission_and_asks_the_age_once(name: str) -> None:
    content = (LEGAL / "notices" / name).read_text(encoding="utf-8")
    # These two ask an account, which already confirmed it.
    boxes = 1 if name.startswith(("alerts/", "account_sync/")) else 2
    assert sum(line.startswith("- [ ] ") for line in content.splitlines()) == boxes


@pytest.mark.parametrize(
    "name",
    [
        n
        for n in PUBLISHED_NOTICES
        if n.startswith(("account_sync/", "alerts/v2", "advisor_profile/v2"))
    ],
)
def test_a_new_notice_names_the_controller_right_before_the_checkboxes(name: str) -> None:
    # legal/README.md, rule 7: first what is kept and why.
    above = (LEGAL / "notices" / name).read_text(encoding="utf-8").split("\n\n- [ ] ")[0]
    *text, controller = above.split("\n\n")
    assert "Andrés Felipe Jaramillo Rueda · datos@viviendasobreplano.com" in controller
    assert not any("Jaramillo Rueda" in paragraph for paragraph in text)

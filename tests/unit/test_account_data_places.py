"""Where the code may touch what an account keeps (SPEC 17b): not the emails nor the advisor."""

import re
from pathlib import Path

SOURCE = Path(__file__).parents[2] / "src" / "sobreplano"
NAMES = re.compile(
    r"AccountFinances|AccountProfile|AdvisorNote|account_finances|account_profiles|advisor_notes"
)


def test_only_the_accounts_own_code_reads_it() -> None:
    places = {
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if NAMES.search(path.read_text(encoding="utf-8"))
    }
    assert places == {
        "domain/account_data.py",
        "domain/ports.py",
        "infrastructure/db/account_data_repository.py",
        "infrastructure/db/account_repository.py",  # the download
        "infrastructure/db/models.py",
        "interface/api/routes/account_data.py",
    }

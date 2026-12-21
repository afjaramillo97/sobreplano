"""Add a minimum wage row to corpus/manifest.yaml as text (SPEC 15c), keeping its comments."""

import yaml
from pydantic import ValidationError

from sobreplano.domain.errors import WatchActionError
from sobreplano.domain.watch import WageFinding
from sobreplano.infrastructure.regulations.corpus_files import Manifest


def add_wage_row(manifest: str, finding: WageFinding) -> str:
    """The manifest with the finding's row at the end of minimum_wages.

    Raises:
        WatchActionError: if the finding is not verified, the year is already there, the
            manifest has no minimum_wages list, or the result does not validate.
    """
    if not finding.verified or finding.official_url is None or finding.amount is None:
        raise WatchActionError(f"{finding.decree}: the two readings do not agree")
    lines = manifest.splitlines()
    try:
        start = lines.index("minimum_wages:")
    except ValueError as error:
        raise WatchActionError("the manifest has no minimum_wages list") from error
    end = start + 1
    while end < len(lines) and lines[end].startswith("  "):
        end += 1
    row = [
        f"  - year: {finding.year}",
        f"    amount_cop: {finding.amount}",
        f"    decree: {finding.decree}",
        f"    source_url: {finding.official_url}",
    ]
    edited = "\n".join([*lines[:end], *row, *lines[end:]]) + "\n"
    try:
        parsed = Manifest.model_validate(yaml.safe_load(edited))
    except (yaml.YAMLError, ValidationError) as error:
        raise WatchActionError(f"the edited manifest does not validate: {error}") from error
    years = [wage.year for wage in parsed.minimum_wages]
    if years.count(finding.year) != 1:
        raise WatchActionError(f"the manifest already has a row for {finding.year}")
    return edited

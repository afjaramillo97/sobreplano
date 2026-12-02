"""Settings for the Lambdas: secrets from SSM Parameter Store, the rest from the environment."""

import re
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from sobreplano.infrastructure.settings import Settings

# Environment variables holding SSM parameter names (set by Terraform), never the values.
# SSM_PARAMETERS lists "VARIABLE=/path" pairs separated by commas (API and maintenance);
# the scraper still uses the two older variables (SPEC 05).
SSM_PARAMETERS = "SSM_PARAMETERS"
SSM_DATABASE_URL = "SSM_DATABASE_URL"
SSM_OPENAI_API_KEY = "SSM_OPENAI_API_KEY"

_PAIR = re.compile(r"^([A-Z][A-Z0-9_]*)=(/[\w./-]+)$")


class SsmClient(Protocol):
    """The one boto3 SSM client method needed here, so tests can pass a fake."""

    def get_parameters(
        self, *, Names: Sequence[str], WithDecryption: bool
    ) -> Mapping[str, Any]: ...


def parameter_names(environ: Mapping[str, str]) -> dict[str, str]:
    """Settings variable -> SSM parameter name, from SSM_PARAMETERS or the scraper's two.

    Raises:
        KeyError: if neither SSM_PARAMETERS nor both older variables are set.
        ValueError: if a pair is malformed, repeated or names an unknown setting.
    """
    raw = environ.get(SSM_PARAMETERS)
    if raw is None:
        return {
            "DATABASE_URL": environ[SSM_DATABASE_URL],
            "OPENAI_API_KEY": environ[SSM_OPENAI_API_KEY],
        }
    names: dict[str, str] = {}
    for pair in (part.strip() for part in raw.split(",") if part.strip()):
        match = _PAIR.match(pair)
        if match is None:
            raise ValueError(f"{SSM_PARAMETERS}: expected VARIABLE=/path, got {pair!r}")
        variable, path = match.groups()
        if variable.lower() not in Settings.model_fields:
            raise ValueError(f"{SSM_PARAMETERS}: {variable} is not a setting")
        if variable in names:
            raise ValueError(f"{SSM_PARAMETERS}: {variable} is listed twice")
        names[variable] = path
    if not names:
        raise ValueError(f"{SSM_PARAMETERS} is empty")
    return names


def settings_from_ssm(client: SsmClient, environ: Mapping[str, str]) -> Settings:
    """Read the listed secrets from SSM in one decrypted call; the rest from the environment.

    Raises:
        KeyError: if no parameter list is set (see parameter_names).
        ValueError: if SSM_PARAMETERS is malformed.
        RuntimeError: if SSM does not know one of the parameter names.
        pydantic.ValidationError: if the resulting settings are invalid.
    """
    names = parameter_names(environ)
    response = client.get_parameters(Names=list(names.values()), WithDecryption=True)
    if response.get("InvalidParameters"):
        raise RuntimeError(f"unknown SSM parameters: {response['InvalidParameters']}")
    values = {parameter["Name"]: parameter["Value"] for parameter in response["Parameters"]}
    secrets = {variable.lower(): values[path] for variable, path in names.items()}
    # Pydantic validates each value; init arguments win over the environment.
    return Settings(**secrets)

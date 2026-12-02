"""Settings from SSM_PARAMETERS (SPEC 12) with a fake SSM client; the scraper's pair still works."""

from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from sobreplano.interface.ssm_settings import parameter_names, settings_from_ssm

URL = "postgresql+psycopg://postgres.ref:pw@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
VALUES = {
    "/sobreplano/prod/database_url": URL,
    "/sobreplano/prod/openai_api_key": "sk-x",
    "/sobreplano/prod/rate_limit_key": "hmac-key",
    "/sobreplano/prod/origin_secret": "origin",
}
API = {
    "SSM_PARAMETERS": (
        "DATABASE_URL=/sobreplano/prod/database_url,"
        "OPENAI_API_KEY=/sobreplano/prod/openai_api_key,"
        " RATE_LIMIT_KEY=/sobreplano/prod/rate_limit_key ,"
        "ORIGIN_SECRET=/sobreplano/prod/origin_secret"
    )
}


class FakeSsm:
    def __init__(self, values: Mapping[str, str]) -> None:
        self.values = values
        self.calls: list[tuple[list[str], bool]] = []

    def get_parameters(self, *, Names: Sequence[str], WithDecryption: bool) -> Mapping[str, Any]:
        self.calls.append((list(Names), WithDecryption))
        return {
            "Parameters": [{"Name": n, "Value": self.values[n]} for n in Names if n in self.values],
            "InvalidParameters": [n for n in Names if n not in self.values],
        }


def test_the_api_reads_its_four_secrets_in_one_decrypted_call() -> None:
    ssm = FakeSsm(VALUES)
    settings = settings_from_ssm(ssm, API)
    assert ssm.calls == [(list(VALUES), True)]
    assert settings.database_url == URL
    assert settings.openai_api_key is not None
    assert settings.openai_api_key.get_secret_value() == "sk-x"
    assert settings.rate_limit_key is not None
    assert settings.rate_limit_key.get_secret_value() == "hmac-key"
    assert settings.origin_secret is not None
    assert settings.origin_secret.get_secret_value() == "origin"


def test_settings_not_listed_still_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLIENT_IP_HEADER", "x-client-ip")
    monkeypatch.setenv("API_DOCS_ENABLED", "false")
    environ = {"SSM_PARAMETERS": "DATABASE_URL=/sobreplano/prod/database_url"}
    settings = settings_from_ssm(FakeSsm(VALUES), environ)
    assert settings.client_ip_header == "x-client-ip"
    assert settings.api_docs_enabled is False


def test_without_ssm_parameters_the_scraper_pair_is_used() -> None:
    environ = {
        "SSM_DATABASE_URL": "/sobreplano/prod/database_url",
        "SSM_OPENAI_API_KEY": "/sobreplano/prod/openai_api_key",
    }
    assert parameter_names(environ) == {
        "DATABASE_URL": "/sobreplano/prod/database_url",
        "OPENAI_API_KEY": "/sobreplano/prod/openai_api_key",
    }


def test_without_any_list_it_fails() -> None:
    with pytest.raises(KeyError):
        parameter_names({})


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("", "empty"),
        ("DATABASE_URL", "expected VARIABLE=/path"),
        ("DATABASE_URL=sobreplano/prod/database_url", "expected VARIABLE=/path"),
        ("database_url=/sobreplano/prod/database_url", "expected VARIABLE=/path"),
        ("NOT_A_SETTING=/sobreplano/prod/x", "NOT_A_SETTING is not a setting"),
        ("DATABASE_URL=/a,DATABASE_URL=/b", "listed twice"),
    ],
)
def test_a_malformed_list_fails_loudly(raw: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parameter_names({"SSM_PARAMETERS": raw})


def test_an_unknown_parameter_fails_loudly() -> None:
    environ = {"SSM_PARAMETERS": "ORIGIN_SECRET=/sobreplano/prod/missing"}
    with pytest.raises(RuntimeError, match="missing"):
        settings_from_ssm(FakeSsm(VALUES), environ)

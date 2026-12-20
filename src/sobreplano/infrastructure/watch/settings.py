"""Settings of the corpus watch (SPEC 15c): its own keys, and no database."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from sobreplano.infrastructure.watch.classifier import DEFAULT_MODEL


class WatchSettings(BaseSettings):
    """Environment-backed settings of the watch. Every key is optional: a source without its
    key fails on its own and the run goes on."""

    model_config = SettingsConfigDict(extra="ignore")

    openai_api_key: SecretStr | None = None
    croma_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None
    # Fine-grained token of the bot: this repository only; contents, pull requests and issues.
    watch_bot_token: SecretStr | None = None
    github_repository: str = "afjaramillo97/sobreplano"
    watch_model: str = DEFAULT_MODEL


def secret(value: SecretStr | None) -> str:
    """The secret's value, or "" when it is not set."""
    return value.get_secret_value() if value is not None else ""

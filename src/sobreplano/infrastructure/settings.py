"""Application settings read from the environment."""

from decimal import Decimal
from enum import StrEnum

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings

from sobreplano.domain.regulations import SearchMode


class AlertsMode(StrEnum):
    """Who gets the alerts."""

    SHADOW = "shadow"
    LIVE = "live"


class Settings(BaseSettings):
    """Environment-backed configuration; DATABASE_URL is required and non-empty."""

    database_url: str = Field(min_length=1)
    # "provider:model"; see infrastructure/llm/providers.py for the known providers.
    extraction_model: str = "openai:gpt-6-luna"
    # Optional: without it nothing new is extracted, but stored extractions are still reused.
    openai_api_key: SecretStr | None = None
    # Optional: OpenRouter models ("openrouter:qwen/qwen3.7-flash"), same rule as OpenAI's key.
    openrouter_api_key: SecretStr | None = None
    # "data/raw" (default, local disk) or "s3://bucket-name".
    raw_store: str = "data/raw"
    # Advisor (SPEC 08): same "provider:model" table as the extractor. The final model is
    # chosen by the golden set of SPEC 09.
    advisor_model: str = "openai:gpt-6-luna"
    # SPEC 09: Luna passes the golden set at medium, not at low.
    advisor_reasoning_effort: str = "medium"
    # 0.20 USD a day caps the worst month at 6 USD, inside the project's 20 USD budget.
    advisor_daily_budget_usd: Decimal = Decimal("0.20")
    # With accounts on, people without one are answered until the day's total spend reaches this;
    # the rest is kept for the accounts (SPEC 17a).
    advisor_anonymous_budget_usd: Decimal = Decimal("0.12")
    advisor_max_turns: int = Field(default=20, gt=0)
    # Regulations corpus (SPEC 15a): OpenAI's cheapest embedding model, checked on 2026-12-08.
    # Changing it re-embeds the whole corpus; the search never mixes models.
    embedding_model: str = "openai:text-embedding-3-small"
    # How search_regulations finds passages: "hybrid", "vector" or "context". SPEC 15a, step 9
    # (2026-12-09): vector is the cheapest variant that passes R1 to R10, with no less
    # regulation_grounding than hybrid (docs/advisor.md).
    regulation_search_mode: SearchMode = SearchMode.VECTOR
    # Langfuse Cloud (SPEC 09): optional; without both keys there are no traces.
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: str = "https://us.cloud.langfuse.com"
    # Rate limits per client IP (SPEC 10). The key turns the IP into an HMAC, so the IP is
    # never stored; without it a fixed development key is used and a warning is logged.
    rate_limit_key: SecretStr | None = None
    # Proxies in front of the API that append to X-Forwarded-For; 0 trusts no header.
    # Ignored when client_ip_header is set.
    trusted_proxy_hops: int = Field(default=0, ge=0)
    # Shared with the Cloudflare Worker (SPEC 12): every request without it in X-Origin-Secret
    # gets 403, so the public function URL is useless on its own. None checks nothing.
    origin_secret: SecretStr | None = None
    # Header with the client's IP, written by the Worker ("x-client-ip"). Read only from a
    # request that carries the right origin secret.
    client_ip_header: str | None = None
    rate_limits_enabled: bool = True
    # /docs, /redoc and /openapi.json; the deployment turns them off (SPEC 12).
    api_docs_enabled: bool = True
    # Browser origins allowed to read the API (SPEC 11a), as a JSON list. Empty means no CORS
    # at all; never "*", since the detail route returns the protected price history.
    cors_allowed_origins: list[str] = []
    # The owner's reports by email (SPEC 16), only in the maintenance Lambda. SES must know the
    # sender's domain and, while in the sandbox, the recipient's address. Never in the repo.
    report_email_to: str | None = None
    report_email_from: str = "informes@viviendasobreplano.com"
    # The monthly reports: a folder (git ignores data/) or "s3://bucket-name".
    report_store: str = "data/reports"
    rate_limit_list_per_minute: int = Field(default=30, gt=0)
    rate_limit_list_per_day: int = Field(default=600, gt=0)
    # 40 a day is below the catalog's size: copying every history needs several IPs.
    rate_limit_detail_per_minute: int = Field(default=10, gt=0)
    rate_limit_detail_per_day: int = Field(default=40, gt=0)
    rate_limit_advisor_per_minute: int = Field(default=5, gt=0)
    rate_limit_advisor_per_day: int = Field(default=30, gt=0)
    # Off, the advisor ignores who signed in: the limit above for everyone and no reserve. On,
    # these are the day's questions of an IP without an account, and of an account.
    accounts_enabled: bool = False
    rate_limit_advisor_anonymous_per_day: int = Field(default=10, gt=0)
    rate_limit_advisor_account_per_minute: int = Field(default=5, gt=0)
    rate_limit_advisor_account_per_day: int = Field(default=30, gt=0)
    # Consent events are never deleted, so their writes are capped too (SPEC 15b).
    rate_limit_consent_per_minute: int = Field(default=10, gt=0)
    rate_limit_consent_per_day: int = Field(default=50, gt=0)
    # POST /events has no Turnstile (a beacon cannot solve it): only this caps it (SPEC 16).
    rate_limit_events_per_minute: int = Field(default=60, gt=0)
    rate_limit_events_per_day: int = Field(default=1000, gt=0)
    # /me (SPEC 17a), per IP: a household or a mobile operator shares one.
    rate_limit_account_per_minute: int = Field(default=60, gt=0)
    rate_limit_account_per_day: int = Field(default=1000, gt=0)
    # Who gets the alerts (SPEC 17b): "shadow", only the owner; "live", who asked for them.
    alerts_mode: AlertsMode = AlertsMode.SHADOW
    alert_email_from: str = "alertas@viviendasobreplano.com"
    # The SES configuration set that publishes the bounces and complaints of the alerts.
    alert_configuration_set: str | None = None
    # Signs the unsubscribe links of the alerts (SPEC 17b). Never changed: the links of the
    # emails already sent would stop working. Without it the route answers 503.
    alert_link_key: SecretStr | None = None
    # Supabase project that signs the access tokens, "https://<ref>.supabase.co" (SPEC 17a).
    # Without it /me answers 503. Public: it is also in the site.
    supabase_url: str | None = None


def load_settings() -> Settings:
    """Read the settings from the environment.

    Raises:
        pydantic.ValidationError: if a required variable is missing or empty.
    """
    # Pyright strict does not know BaseSettings fills database_url from the environment.
    return Settings()  # pyright: ignore[reportCallIssue]

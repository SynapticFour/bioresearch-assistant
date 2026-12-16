"""Application configuration using pydantic-settings."""

import json
import warnings
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app import __version__


def _str_list(v: str | list[str] | None) -> list[str]:
    """A list from the environment: comma-separated, or a JSON list."""
    if v is None:
        return []
    if isinstance(v, str):
        text = v.strip()
        if text.startswith("["):
            loaded = json.loads(text)
            return [str(i).strip() for i in loaded if str(i).strip()]
        return [i.strip() for i in text.split(",") if i.strip()]
    return [str(i).strip() for i in v if str(i).strip()]


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All sensitive values and environment-specific config are read from .env
    or environment. See .env.example for required variables.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = Field(default="BioResearch Assistant", description="Application name")
    version: str = Field(
        default=__version__,
        description="Application version (e.g. for /health and UI)",
        validation_alias="APP_VERSION",
    )
    debug: bool = Field(default=False, description="Enable debug mode")
    environment: str = Field(default="development", description="Environment name")
    deployment: str = Field(
        default="",
        description="Deployment target e.g. 'railway' for demo limitations",
    )

    # Solum subject bridge (optional; org plan F3)
    solum_base_url: str | None = Field(
        default=None,
        description="Solum sidecar base URL for subject-link upsert",
        validation_alias="SOLUM_BASE_URL",
    )
    solum_sidecar_token: str | None = Field(
        default=None,
        description="Solum sidecar bearer / shared token",
        validation_alias="SOLUM_SIDECAR_TOKEN",
    )
    solum_subject_bridge_upsert: bool = Field(
        default=True,
        description="When Solum URL+token set, POST subject-link on demand",
        validation_alias="SOLUM_SUBJECT_BRIDGE_UPSERT",
    )
    solum_subject_purpose: str = Field(
        default="research",
        description="Default Solum purpose for subject-link upserts",
        validation_alias="SOLUM_SUBJECT_PURPOSE",
    )
    solum_subject_capability: str = Field(
        default="solum:cdr:write",
        description="Default Solum capability (comma-separated) for subject-link writes",
        validation_alias="SOLUM_SUBJECT_CAPABILITY",
    )

    # Ferrum institutional DRS/WES (optional). Empty = BRA's local GA4GH surface.
    ferrum_drs_url: str | None = Field(
        default=None,
        description="Ferrum DRS base including /ga4gh/drs/v1; when set, BRA proxies DRS to Ferrum",
        validation_alias="FERRUM_DRS_URL",
    )
    ferrum_wes_url: str | None = Field(
        default=None,
        description="Ferrum WES base including /ga4gh/wes/v1; when set, BRA proxies WES to Ferrum",
        validation_alias="FERRUM_WES_URL",
    )
    ferrum_bearer_token: str | None = Field(
        default=None,
        description="Optional bearer for Ferrum DRS/WES (Passport or operator token)",
        validation_alias="FERRUM_BEARER_TOKEN",
    )
    ferrum_broker_url: str | None = Field(
        default=None,
        description="Public broker origin. When set, browser login uses this broker",
        validation_alias="FERRUM_BROKER_URL",
    )
    broker_internal_url: str | None = Field(
        default=None,
        description="In-network broker origin for the code exchange and UserInfo",
        validation_alias="BROKER_INTERNAL_URL",
    )
    ferrum_broker_return_url: str | None = Field(
        default=None,
        description="Unused. The public callback is OIDC_REDIRECT_URI",
        validation_alias="FERRUM_BROKER_RETURN_URL",
    )
    ferrum_demo_user: str | None = Field(
        default=None,
        description="Ignored. BRA does not sign in as a shared persona",
        validation_alias="FERRUM_DEMO_USER",
    )
    ferrum_demo_password: str | None = Field(
        default=None,
        description="Ignored. Never used as a Ferrum credential",
        validation_alias="FERRUM_DEMO_PASSWORD",
    )
    execution_gate_url: str | None = Field(
        default=None,
        description="Allowlisted execution gate. Demo BLAST submits this WES, not a local binary",
        validation_alias="EXECUTION_GATE_URL",
    )
    service_registry_url: str | None = Field(
        default=None,
        description="GA4GH service registry base URL. Unset keeps the static Ferrum URLs",
        validation_alias="SERVICE_REGISTRY_URL",
    )
    service_registry_cache_ttl_seconds: int = Field(
        default=60,
        description="How long a registry lookup is reused",
        validation_alias="SERVICE_REGISTRY_CACHE_TTL_SECONDS",
    )
    service_registry_host_allowlist: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Hosts allowed for registry-resolved URLs. Empty does not restrict ordinary "
            "hosts and is unsafe for a public deployment. Loopback, link-local, and "
            "cloud metadata stay blocked unless listed here"
        ),
        validation_alias="SERVICE_REGISTRY_HOST_ALLOWLIST",
    )
    service_registry_service_id: str | None = Field(
        default=None,
        description="When several fresh registry rows exist, keep this service id",
        validation_alias="SERVICE_REGISTRY_SERVICE_ID",
    )
    service_registry_organization: str | None = Field(
        default=None,
        description="When several fresh registry rows exist, keep this organization name",
        validation_alias="SERVICE_REGISTRY_ORGANIZATION",
    )

    # API
    api_v1_prefix: str = Field(default="/api/v1", description="API v1 URL prefix")

    # Database
    database_url: str = Field(
        ...,
        description="PostgreSQL connection URL with async driver (asyncpg)",
    )

    # CORS (in .env: comma-separated string, e.g. "http://localhost:5173,http://127.0.0.1:5173")
    cors_origins: list[str] = Field(
        default=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        description="Allowed CORS origins",
    )

    # LLM: anthropic (cloud) | ollama | openai_compatible (local OpenAI API, e.g. SGLang/vLLM)
    llm_provider: str = Field(
        default="auto",
        description=(
            "LLM routing: auto (Anthropic key → Claude, else Ollama), "
            "anthropic, ollama, openai_compatible (requires OPENAI_*)."
        ),
        validation_alias="LLM_PROVIDER",
    )
    anthropic_api_key: str | None = Field(
        default=None,
        description="Anthropic API key for Claude (primary LLM)",
    )
    ollama_base_url: str = Field(
        default="http://localhost:11434",
        description="Ollama base URL when ANTHROPIC_API_KEY is not set",
        validation_alias="OLLAMA_URL",
    )
    llm_claude_model: str = Field(
        default="claude-haiku-4-5",
        description="Claude model ID (default Haiku for pay-per-use cost)",
    )
    ollama_model: str = Field(
        default="mistral:7b",
        description="Ollama model name for fallback",
    )
    haiku_rpd: int = Field(
        default=25,
        ge=0,
        description=(
            "Daily Haiku request cap (UTC). Same default as SIE anthropic rpd=25. "
            "0 disables Haiku in the catalog. Sonnet/Opus are not metered here."
        ),
        validation_alias="BRA_HAIKU_RPD",
    )
    haiku_rpd_path: str = Field(
        default="llm_daily_rpd.json",
        description="JSON ledger for Haiku daily counts (UTC day).",
        validation_alias="BRA_HAIKU_RPD_PATH",
    )
    openai_api_base: str | None = Field(
        default=None,
        description=(
            "OpenAI-compatible API base URL including /v1, e.g. "
            "http://localhost:30000/v1 or http://inference:30000/v1"
        ),
        validation_alias="OPENAI_BASE_URL",
    )
    openai_model: str = Field(
        default="",
        description="Model id for OpenAI-compatible endpoint (e.g. MiniMaxAI/MiniMax-M2)",
        validation_alias="OPENAI_MODEL",
    )
    openai_api_key: str | None = Field(
        default=None,
        description="Optional bearer token for OpenAI-compatible server (use EMPTY for none)",
        validation_alias="OPENAI_API_KEY",
    )

    # Locus (curated on-prem RAG; optional module — see docs/LOCUS-MODULE.md)
    locus_enabled: bool = Field(
        default=False,
        description="Expose POST /locus/rag and status when Locus index rows exist",
        validation_alias="LOCUS_ENABLED",
    )

    # Pseudonymization (DSGVO)
    pseudonymization_encryption_key: str = Field(
        ...,
        min_length=64,
        max_length=64,
        description="AES-256 key as 64 hex chars; use: openssl rand -hex 32",
    )
    restore_api_key: str | None = Field(
        default=None,
        description="Optional API key for restore (X-Restore-API-Key). If unset, restore disabled.",
    )
    depseudo_access: str = Field(
        default="owner",
        description="Who may de-pseudonymize: owner (only pseudonymizing user), team, admin",
        validation_alias="DEPSEUDO_ACCESS",
    )
    custom_patient_id_patterns: str = Field(
        default="",
        validation_alias="CUSTOM_PATIENT_ID_PATTERNS",
        description=(
            "Comma-separated regex patterns for custom "
            "patient IDs. Example: "
            r"L-\d{4}-\d{5},P-\d{4,8},\d{8}"
        ),
    )

    # GA4GH WES (Phase 3)
    wes_work_dir: str = Field(
        default="/tmp/wes",
        description="Base directory for WES workflow run working files (e.g. /tmp/wes/{run_id}/)",
    )
    wes_subprocess_timeout_seconds: float | None = Field(
        default=None,
        description=(
            "Optional wall-clock limit for Nextflow subprocess communicate(); "
            "None = no limit (long HPC-style runs). Set e.g. 86400 for 24h cap."
        ),
    )

    # BLAST pipeline (Nextflow path; default: pipelines/blast/blast_search.nf from project root)
    blast_workflow_path: str | None = Field(
        default=None,
        description="Path to blast_search.nf; if unset, resolved from backend parent.",
    )

    # GA4GH DRS v1.3 (data repository: object_id -> files under this path)
    drs_storage_path: str = Field(
        default="/tmp/drs",
        description="Root directory for DRS objects (object_id = relative path under this dir)",
    )
    drs_base_url: str = Field(
        default="http://localhost:8000/ga4gh/drs/v1",
        description="Base URL for DRS (self_uri and access_url; no trailing slash)",
    )

    # OAuth2 / OIDC
    oidc_issuer: str = Field(default="", description="OIDC issuer URL (e.g. Keycloak realm)")
    oidc_client_id: str = Field(default="", description="OIDC client ID")
    oidc_client_secret: str = Field(default="", description="OIDC client secret")
    oidc_jwks_url: str = Field(
        default="",
        description="JWKS URL. When set, token verification skips discovery",
        validation_alias="OIDC_JWKS_URL",
    )
    passport_audience: str = Field(
        default="",
        description="Expected aud on a broker passport. Falls back to OIDC_CLIENT_ID",
        validation_alias="PASSPORT_AUDIENCE",
    )
    oidc_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/auth/callback",
        description="OIDC redirect URI after login",
    )
    frontend_base_url: str = Field(
        default="http://localhost:5173",
        description="SPA origin for post-login redirect (OIDC callback)",
        validation_alias="FRONTEND_BASE_URL",
    )
    session_cookie_name: str = Field(
        default="bra_access_token",
        description="httpOnly session cookie name",
        validation_alias="SESSION_COOKIE_NAME",
    )
    jwt_secret: str = Field(default="", description="JWT secret for session (optional)")
    jwt_algorithm: str = Field(default="RS256", description="JWT algorithm")
    microsoft_tenant_id: str = Field(
        default="common",
        description="Microsoft Entra ID / Azure AD tenant ID (e.g. for institution-specific login)",
    )
    oidc_profile: str = Field(
        default="auto",
        description=(
            "IdP claims-map: auto | keycloak | entra | ls-login | broker. "
            "auto picks from OIDC_ISSUER. BRA never issues Passports."
        ),
        validation_alias="OIDC_PROFILE",
    )

    # Operator declarations for /api/v1/gaia-x/compliance. Nothing is claimed unless set.
    data_location: str | None = Field(
        default=None,
        description="Where this install keeps its data, as the operator declares it (e.g. DE)",
        validation_alias="DATA_LOCATION",
    )
    gdpr_alignment_declared: bool = Field(
        default=False,
        description="Operator declares GDPR alignment of this install (not a certification)",
        validation_alias="GDPR_ALIGNMENT_DECLARED",
    )

    # GA4GH visa issuers trusted beyond OIDC_ISSUER and the Ferrum broker (comma-separated)
    ga4gh_visa_issuers: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        validation_alias="GA4GH_VISA_ISSUERS",
    )

    # FAIR Export: optional Zenodo upload
    zenodo_token: str | None = Field(
        default=None,
        description="Operator's Zenodo token; used only for admins (others send their own)",
    )

    # Isolation: user = per-user, team = by institution, open = all (dev/demo)
    isolation_mode: str = Field(
        default="user",
        description="Data isolation: user (own only), team (institution), open (all)",
    )
    wes_allow_remote_workflows: bool = Field(
        default=False,
        description=(
            "Allow Nextflow to fetch http(s) workflow_url values. Off by default; "
            "HelixTest TRS stubs and local *.nf / allowlisted names still work."
        ),
        validation_alias="WES_ALLOW_REMOTE_WORKFLOWS",
    )
    wes_allowed_workflow_hosts: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Hostnames remote workflows may come from. Required when remote workflows are "
            "enabled: an empty list allows no remote host."
        ),
        validation_alias="WES_ALLOWED_WORKFLOW_HOSTS",
    )

    # MII-KDS / FHIR export (FDPG/DIZ-oriented defaults; override via env)
    mii_kds_release: str = Field(
        default="2026",
        description=(
            "MII Kerndatensatz release label for Bundle.meta and artifacts (align with ig_manifest)"
        ),
        validation_alias="MII_KDS_RELEASE",
    )
    mii_bundle_attach_meta_profile: bool = Field(
        default=False,
        description="If true, add meta.profile canonicals to resources (stricter validation)",
        validation_alias="MII_BUNDLE_ATTACH_META_PROFILE",
    )
    mii_default_consent_policy_id: str = Field(
        default="mii-broad-consent",
        description="Default MII broad consent policy_id for export checks",
        validation_alias="MII_DEFAULT_CONSENT_POLICY_ID",
    )
    # Pinned IG (keep in sync with app/interoperability/mii/ig_manifest.json)
    mii_ig_package_id: str = Field(
        default="de.medizininformatikinitiative.kerndatensatz.meta",
        description="MII Kerndatensatz Meta package id for FHIR validator -ig",
        validation_alias="MII_IG_PACKAGE_ID",
    )
    mii_ig_package_version: str = Field(
        default="2026.0.0",
        description="MII Kerndatensatz Meta package version (pin with manifest)",
        validation_alias="MII_IG_PACKAGE_VERSION",
    )
    mii_export_max_attempts: int = Field(
        default=3,
        ge=1,
        le=20,
        description="Max retries for async MII export jobs (transient failures only)",
        validation_alias="MII_EXPORT_MAX_ATTEMPTS",
    )
    mii_export_retry_base_seconds: float = Field(
        default=2.0,
        ge=0.5,
        le=3600.0,
        description="Base delay for exponential backoff between export job retries",
        validation_alias="MII_EXPORT_RETRY_BASE_SECONDS",
    )

    def resolved_llm_backend(self) -> str:
        """Which LLM backend is active: anthropic | openai_compatible | ollama."""
        p = (self.llm_provider or "auto").strip().lower()
        if p == "openai_compatible":
            return "openai_compatible"
        if p == "anthropic":
            return "anthropic"
        if p == "ollama":
            return "ollama"
        # auto: same gate as /health LLM probe — invalid keys fall back to Ollama
        k = (self.anthropic_api_key or "").strip()
        if k and k != "dummy" and k.startswith("sk-ant-") and len(k) > 20:
            return "anthropic"
        return "ollama"

    def effective_llm_model_label(self) -> str:
        """Human-readable model id for logs / API responses."""
        b = self.resolved_llm_backend()
        if b == "anthropic":
            return self.llm_claude_model
        if b == "openai_compatible":
            return self.openai_model or "openai-compatible"
        return self.ollama_model

    @property
    def auth_enabled(self) -> bool:
        """True when a broker passport login or an OIDC client is configured."""
        issuer = (self.oidc_issuer or "").strip()
        audience = (self.passport_audience or self.oidc_client_id or "").strip()
        if (self.ferrum_broker_url or "").strip() and issuer and audience:
            return True
        return bool(issuer and (self.oidc_client_id or "").strip())

    @property
    def allows_unauthenticated_dev(self) -> bool:
        """True only for explicit local/test deploys — not the empty default."""
        dep = (self.deployment or "").strip().lower()
        return dep in ("local", "development", "test")

    @property
    def is_production_runtime(self) -> bool:
        """True when ENVIRONMENT or DEPLOYMENT indicates a production target."""
        env = (self.environment or "").strip().lower()
        dep = (self.deployment or "").strip().lower()
        return env == "production" or dep in {
            "production",
            "prod",
            "azure",
            "otc",
            "dfn",
            "k8s",
        }

    def assert_runtime_hardened(self) -> None:
        """Refuse production start with lab/demo defaults (Uniklinik bar)."""
        if not self.is_production_runtime:
            return
        if self.allows_unauthenticated_dev:
            raise RuntimeError(
                "DEPLOYMENT=local|development|test is forbidden when ENVIRONMENT=production"
            )
        if (self.isolation_mode or "").strip().lower() == "open":
            raise RuntimeError("ISOLATION_MODE=open is forbidden in production")
        if "*" in self.cors_origins:
            raise RuntimeError("CORS_ORIGINS=* is forbidden in production")
        if not self.auth_enabled:
            raise RuntimeError("OIDC_ISSUER and OIDC_CLIENT_ID are required in production")
        url = (self.database_url or "").lower()
        if ":bioresearch@" in url or url.endswith(":bioresearch/") or "/bioresearch:" in url:
            raise RuntimeError(
                "Default database password 'bioresearch' is forbidden in production. "
                "Set DB_PASSWORD to a unique secret."
            )

    @property
    def is_user_isolation(self) -> bool:
        """True when each user sees only their own data."""
        return (self.isolation_mode or "").strip().lower() == "user"

    @property
    def is_team_isolation(self) -> bool:
        """True when users share data by institution/team."""
        return (self.isolation_mode or "").strip().lower() == "team"

    @field_validator("pseudonymization_encryption_key")
    @classmethod
    def validate_encryption_key_hex(cls, v: str) -> str:
        """Ensure key is 64 hex characters for AES-256."""
        if len(v) != 64 or not all(c in "0123456789abcdefABCDEF" for c in v):
            raise ValueError(
                "PSEUDONYMIZATION_ENCRYPTION_KEY must be 64 hex chars (openssl rand -hex 32)"
            )
        return v.lower()

    @field_validator("jwt_secret")
    @classmethod
    def validate_jwt_secret_length(cls, v: str) -> str:
        """When JWT secret is set (non-empty), require at least 32 characters."""
        if v and len(v) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters when set")
        return v

    @field_validator("isolation_mode")
    @classmethod
    def validate_isolation_mode(cls, v: str) -> str:
        """Only user | team | open are valid; unknown values fail closed to user."""
        mode = (v or "user").strip().lower()
        if mode not in ("user", "team", "open"):
            warnings.warn(
                f"Unknown ISOLATION_MODE={v!r}; failing closed to 'user'",
                stacklevel=2,
            )
            return "user"
        return mode

    @field_validator("wes_allowed_workflow_hosts", mode="before")
    @classmethod
    def parse_workflow_hosts(cls, v: str | list[str]) -> list[str]:
        return [h.lower() for h in _str_list(v)]

    @field_validator("ga4gh_visa_issuers", mode="before")
    @classmethod
    def parse_visa_issuers(cls, v: str | list[str] | None) -> list[str]:
        return [i.rstrip("/") for i in _str_list(v)]

    @field_validator("service_registry_host_allowlist", mode="before")
    @classmethod
    def parse_registry_allowlist(cls, v: str | list[str] | None) -> list[str]:
        return [h.lower() for h in _str_list(v)]

    @field_validator(
        "ferrum_drs_url",
        "ferrum_wes_url",
        "ferrum_bearer_token",
        "ferrum_broker_url",
        "broker_internal_url",
        "ferrum_broker_return_url",
        "ferrum_demo_user",
        "ferrum_demo_password",
        "execution_gate_url",
        "service_registry_url",
        "service_registry_service_id",
        "service_registry_organization",
        mode="before",
    )
    @classmethod
    def empty_optional_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = str(v).strip()
        return stripped or None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | list[str]) -> list[str]:
        """Parse CORS_ORIGINS from comma-separated string or list."""
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings.

    Returns:
        Settings: Loaded and validated settings instance.
    """
    return Settings()

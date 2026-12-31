from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configurações server-side do GADAP Mail (carregadas de backend/.env ou ambiente)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "staging", "production"] = "development"
    gadap_domain: str = "gadap.com.br"

    # Cloudflare API v4
    cloudflare_api_base_url: str = "https://api.cloudflare.com/client/v4"
    cloudflare_zone_id: str = "ffef134c75fa1a719ad0eeefc047d937"
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = Field(default_factory=lambda: SecretStr(""))

    # Provedor de envio outbound (padrao gratuito: Resend)
    email_sending_provider: Literal["resend", "cloudflare"] = "resend"
    resend_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    resend_api_base_url: str = "https://api.resend.com"

    # Fase 2: Worker Inbound, R2 e Email Sending
    inbound_worker_hmac_secret: SecretStr = Field(default_factory=lambda: SecretStr(""))
    inbound_worker_name: str = "gadap-inbound-mail"
    inbound_hmac_max_skew_seconds: int = 300
    r2_bucket_name: str = "gadap-mail-attachments"
    worker_internal_url: str = ""

    # Supabase
    supabase_url: str = ""
    supabase_service_role_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    supabase_jwt_secret: SecretStr = Field(default_factory=lambda: SecretStr(""))
    supabase_jwt_audience: str = "authenticated"

    # Rede e CORS
    cors_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    request_timeout_seconds: float = 15.0

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.app_env == "production":
            missing: list[str] = []
            if not self.cloudflare_api_token.get_secret_value().strip():
                missing.append("CLOUDFLARE_API_TOKEN")
            if not self.supabase_url.strip():
                missing.append("SUPABASE_URL")
            if missing:
                raise ValueError(
                    f"Configuração inválida em APP_ENV=production; variáveis obrigatórias ausentes: {', '.join(missing)}"
                )
        return self

    @property
    def normalized_supabase_url(self) -> str:
        return self.supabase_url.rstrip("/")

    @property
    def supabase_jwks_url(self) -> str:
        if not self.normalized_supabase_url:
            return ""
        return f"{self.normalized_supabase_url}/auth/v1/.well-known/jwks.json"

    @property
    def supabase_issuer(self) -> str:
        if not self.normalized_supabase_url:
            return ""
        return f"{self.normalized_supabase_url}/auth/v1"

    @property
    def is_cloudflare_configured(self) -> bool:
        return bool(self.cloudflare_api_token.get_secret_value().strip() and self.cloudflare_zone_id.strip())

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.normalized_supabase_url and self.supabase_service_role_key.get_secret_value().strip())

    @property
    def is_resend_configured(self) -> bool:
        return bool(self.resend_api_key.get_secret_value().strip())

    def active_secret_values(self) -> list[str]:
        secrets = [
            self.cloudflare_api_token.get_secret_value(),
            self.supabase_service_role_key.get_secret_value(),
            self.supabase_jwt_secret.get_secret_value(),
            self.inbound_worker_hmac_secret.get_secret_value(),
            self.resend_api_key.get_secret_value(),
        ]
        return [s for s in secrets if s and len(s) >= 8]


@lru_cache
def get_settings() -> Settings:
    return Settings()

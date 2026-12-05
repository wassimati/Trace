"""Login settings (TEN-02). Provider-neutral: any OpenID Connect provider that passes the EU
data-residency check (ADR 0006) is configured here, without code changes.

    TRACE_OIDC_ISSUER=https://login.example.eu/realms/trace
    TRACE_OIDC_CLIENT_ID=trace-web
    TRACE_OIDC_CLIENT_SECRET=...            # never committed; .env or the secret store
    TRACE_OIDC_REDIRECT_URI=https://app.example/api/v2/auth/callback
    TRACE_SESSION_SECRET=...                # 32+ random bytes, signs the short login cookie

Unset issuer: login is not configured and authenticated v2 endpoints answer 503 DISABLED.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config import REPO_ROOT


class OidcSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    trace_oidc_issuer: str = ""
    trace_oidc_client_id: str = ""
    trace_oidc_client_secret: SecretStr | None = None
    trace_oidc_redirect_uri: str = ""
    trace_oidc_scopes: str = "openid profile email"
    trace_oidc_algorithms: str = "RS256,ES256"
    """Accepted ID token signature algorithms. Never `none`, never HMAC."""
    trace_oidc_post_login_path: str = "/account"
    """Where the browser lands after login (a path on this site, never an absolute URL)."""
    trace_oidc_timeout_seconds: float = Field(default=10, gt=0, le=60)
    trace_session_secret: SecretStr | None = None
    trace_user_session_hours: float = Field(default=12, gt=0, le=24 * 7)

    @property
    def configured(self) -> bool:
        return bool(
            self.trace_oidc_issuer.strip()
            and self.trace_oidc_client_id.strip()
            and self.trace_oidc_redirect_uri.strip()
            and self.trace_session_secret is not None
            and len(self.trace_session_secret.get_secret_value()) >= 32
        )

    @property
    def algorithms(self) -> list[str]:
        allowed = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "PS384", "PS512"}
        return [a.strip() for a in self.trace_oidc_algorithms.split(",") if a.strip() in allowed]


@lru_cache
def get_oidc_settings() -> OidcSettings:
    return OidcSettings()

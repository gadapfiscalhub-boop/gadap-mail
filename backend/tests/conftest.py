from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.clients.cloudflare import CloudflareEmailRoutingClient
from app.clients.cloudflare_sending import CloudflareEmailSendingClient
from app.clients.supabase_admin import SupabaseAdminClient
from app.core.config import Settings
from app.core.security import SupabaseJWTVerifier
from app.main import create_app
from app.services.audit_service import AuditService
from app.services.mailbox_service import MailboxService


@dataclass
class FakeSigningKey:
    key: Any


class FakeJWKClient:
    def __init__(self, public_key: Any) -> None:
        self._public_key = public_key

    def get_signing_key_from_jwt(self, _token: str) -> FakeSigningKey:
        return FakeSigningKey(key=self._public_key)


@pytest.fixture(scope="session")
def es256_keypair() -> tuple[Any, Any]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    return private_key, private_key.public_key()


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="development",
        gadap_domain="gadap.com.br",
        cloudflare_zone_id="ffef134c75fa1a719ad0eeefc047d937",
        cloudflare_account_id="acct_test_123456",
        cloudflare_api_token="cf_test_secret_token_987654321",
        inbound_worker_hmac_secret="hmac_test_secret_abcdef_999888777",
        supabase_url="https://test-gadap.supabase.co",
        supabase_service_role_key="",
        supabase_jwt_audience="authenticated",
    )


def make_es256_token(
    private_key: Any,
    *,
    sub: str = "11111111-1111-1111-1111-111111111111",
    email: str = "admin@gadap.com.br",
    aal: str = "aal2",
    app_role: str | None = "super_admin",
    user_role: str | None = None,
    exp_offset_seconds: int = 3600,
    issuer: str = "https://test-gadap.supabase.co/auth/v1",
    audience: str = "authenticated",
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": sub,
        "email": email,
        "aal": aal,
        "aud": audience,
        "iss": issuer,
        "iat": now,
        "exp": now + exp_offset_seconds,
        "app_metadata": {"gadap_role": app_role} if app_role is not None else {},
        "user_metadata": {"gadap_role": user_role} if user_role is not None else {},
    }
    return jwt.encode(payload, private_key, algorithm="ES256", headers={"kid": "test-es256-kid"})


def build_test_app(
    settings: Settings,
    public_key: Any,
    cf_transport: Any,
    sending_transport: Any | None = None,
) -> tuple[TestClient, AuditService]:
    app = create_app(settings)
    app.state.jwt_verifier = SupabaseJWTVerifier(settings, jwk_client=FakeJWKClient(public_key))
    app.state.cf_client = CloudflareEmailRoutingClient(settings, transport=cf_transport)
    if sending_transport is not None:
        app.state.sending_client = CloudflareEmailSendingClient(settings, transport=sending_transport)
    supabase_admin = SupabaseAdminClient(settings)
    audit_service = AuditService(supabase_admin)
    app.state.audit_service = audit_service
    app.state.mailbox_service = MailboxService(supabase_admin, domain=settings.gadap_domain)
    return TestClient(app), audit_service

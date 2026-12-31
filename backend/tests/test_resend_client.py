from __future__ import annotations

import json

import httpx
import pytest

from app.clients.cloudflare import CloudflareAPIError
from app.clients.resend_sending import ResendEmailSendingClient
from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def resend_settings() -> Settings:
    return Settings(
        app_env="development",
        gadap_domain="gadap.com.br",
        cloudflare_zone_id="ffef134c75fa1a719ad0eeefc047d937",
        email_sending_provider="resend",
        resend_api_key="dummy_resend_key_for_unit_tests_only",
        resend_api_base_url="https://api.resend.com",
        supabase_url="https://test-gadap.supabase.co",
    )


@pytest.mark.asyncio
async def test_resend_send_email_payload_and_headers(resend_settings: Settings) -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/emails"
        assert request.headers["Authorization"] == f"Bearer {resend_settings.resend_api_key.get_secret_value()}"
        captured.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"id": "msg_resend_123"})

    client = ResendEmailSendingClient(resend_settings, transport=httpx.MockTransport(handler))
    res = await client.send_email(
        from_address="contato@gadap.com.br",
        from_name="Contato GADAP",
        to=["destino@gmail.com"],
        cc=["copia@gmail.com"],
        subject="Re: Teste",
        text="Ola!",
        html="<p>Ola!</p>",
        reply_to="contato@gadap.com.br",
        headers={"In-Reply-To": "<orig-1@gmail.com>", "References": "<orig-1@gmail.com>"},
    )
    assert captured["from"] == "Contato GADAP <contato@gadap.com.br>"
    assert captured["to"] == ["destino@gmail.com"]
    assert captured["cc"] == ["copia@gmail.com"]
    assert captured["reply_to"] == "contato@gadap.com.br"
    assert captured["headers"]["In-Reply-To"] == "<orig-1@gmail.com>"
    assert res.queued == ["destino@gmail.com"]


@pytest.mark.asyncio
async def test_resend_error_redacts_api_key(resend_settings: Settings) -> None:
    secret = resend_settings.resend_api_key.get_secret_value()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": f"Invalid API key: {secret}"})

    client = ResendEmailSendingClient(resend_settings, transport=httpx.MockTransport(handler))
    with pytest.raises(CloudflareAPIError) as exc_info:
        await client.send_email(
            from_address="contato@gadap.com.br",
            from_name=None,
            to=["x@exemplo.com"],
            subject="Hi",
            text="Hi",
            html="<p>Hi</p>",
        )
    assert exc_info.value.status_code == 403
    assert secret not in exc_info.value.message
    assert "[REDACTED]" in exc_info.value.message


@pytest.mark.asyncio
async def test_resend_limits_free_tier(resend_settings: Settings) -> None:
    client = ResendEmailSendingClient(resend_settings)
    limits = await client.get_sending_limits()
    assert limits["provider"] == "resend"
    assert limits["quota"]["value"] == 100
    assert limits["quota"]["unit"] == "day"
    assert limits["quota"]["monthly_value"] == 3000


def test_default_app_uses_resend_provider(resend_settings: Settings) -> None:
    app = create_app(resend_settings)
    assert isinstance(app.state.sending_client, ResendEmailSendingClient)

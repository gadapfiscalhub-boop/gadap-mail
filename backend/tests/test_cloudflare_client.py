from __future__ import annotations

import json
import logging

import httpx
import pytest

from app.clients.cloudflare import CloudflareAPIError, CloudflareEmailRoutingClient
from app.core.config import Settings
from app.core.logging import SecretRedactionFilter, redact_text


@pytest.mark.asyncio
async def test_list_rules_pagination_and_filters_catch_all(test_settings: Settings) -> None:
    seen_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {test_settings.cloudflare_api_token.get_secret_value()}"
        page = request.url.params.get("page", "1")
        seen_pages.append(page)
        if page == "1":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result_info": {"page": 1, "total_pages": 2},
                    "result": [
                        {
                            "id": "rule-1",
                            "name": "Contato",
                            "enabled": True,
                            "priority": 0,
                            "matchers": [{"type": "literal", "field": "to", "value": "contato@gadap.com.br"}],
                            "actions": [{"type": "forward", "value": ["inbox@gmail.com"]}],
                        },
                        {
                            "id": "catch-all-id",
                            "name": "Catch-All",
                            "enabled": True,
                            "matchers": [{"type": "all"}],
                            "actions": [{"type": "drop"}],
                        },
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "success": True,
                "result_info": {"page": 2, "total_pages": 2},
                "result": [
                    {
                        "id": "rule-2",
                        "name": "Suporte",
                        "enabled": False,
                        "priority": 10,
                        "matchers": [{"type": "literal", "field": "to", "value": "suporte@gadap.com.br"}],
                        "actions": [{"type": "drop"}],
                    }
                ],
            },
        )

    client = CloudflareEmailRoutingClient(test_settings, transport=httpx.MockTransport(handler))
    rules = await client.list_rules()
    assert seen_pages == ["1", "2"]
    assert len(rules) == 2
    assert rules[0].local_part == "contato"
    assert rules[0].destination_emails == ["inbox@gmail.com"]
    assert rules[1].local_part == "suporte"
    assert rules[1].routing_mode == "drop"


@pytest.mark.asyncio
async def test_create_update_delete_alias_and_destinations(test_settings: Settings) -> None:
    captured_bodies: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        captured_bodies.append((request.method, request.url.path, body))

        if request.method == "POST" and request.url.path.endswith("/email/routing/rules"):
            return httpx.Response(
                200,
                json={"success": True, "result": {"id": "r-new", **body}},
            )
        if request.method == "PUT" and request.url.path.endswith("/rules/r-new"):
            return httpx.Response(
                200,
                json={"success": True, "result": {"id": "r-new", **body}},
            )
        if request.method == "DELETE" and request.url.path.endswith("/rules/r-new"):
            return httpx.Response(200, json={"success": True, "result": {"id": "r-new"}})
        if request.method == "POST" and "/accounts/acct_test_123456/email/routing/addresses" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {"id": "addr-1", "email": body["email"], "verified": None},
                },
            )
        return httpx.Response(404, json={"success": False, "errors": [{"message": "unexpected"}]})

    client = CloudflareEmailRoutingClient(test_settings, transport=httpx.MockTransport(handler))
    created = await client.create_alias_rule(
        alias_email="financeiro@gadap.com.br",
        routing_mode="forward",
        destination_email="tesouraria@gmail.com",
        name="Financeiro",
        enabled=True,
        priority=5,
    )
    assert created.id == "r-new"
    assert created.alias_email == "financeiro@gadap.com.br"

    updated = await client.update_alias_rule(
        "r-new",
        alias_email="financeiro@gadap.com.br",
        routing_mode="forward",
        destination_email="diretoria@gmail.com",
        name="Financeiro Atualizado",
        enabled=False,
        priority=1,
    )
    assert updated.enabled is False
    assert updated.destination_emails == ["diretoria@gmail.com"]

    await client.delete_rule("r-new")

    dest = await client.create_destination_address("Novo@Gmail.com")
    assert dest.id == "addr-1"
    assert dest.email == "novo@gmail.com"
    assert dest.is_verified is False

    assert captured_bodies[0][2]["matchers"] == [
        {"type": "literal", "field": "to", "value": "financeiro@gadap.com.br"}
    ]
    assert captured_bodies[0][2]["actions"] == [
        {"type": "forward", "value": ["tesouraria@gmail.com"]}
    ]


@pytest.mark.asyncio
async def test_enforce_catch_all_drop_exact_payload(test_settings: Settings) -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PUT"
        assert request.url.path == f"/client/v4/zones/{test_settings.cloudflare_zone_id}/email/routing/rules/catch_all"
        captured.update(json.loads(request.content.decode()))
        return httpx.Response(200, json={"success": True, "result": {"id": "ca-id", **captured}})

    client = CloudflareEmailRoutingClient(test_settings, transport=httpx.MockTransport(handler))
    res = await client.enforce_catch_all_drop()
    assert captured["enabled"] is True
    assert captured["matchers"] == [{"type": "all"}]
    assert captured["actions"] == [{"type": "drop"}]
    assert res.is_drop_enforced is True


@pytest.mark.asyncio
async def test_cloudflare_error_redacts_token(test_settings: Settings) -> None:
    secret = test_settings.cloudflare_api_token.get_secret_value()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "success": False,
                "errors": [{"code": 10000, "message": f"Invalid token {secret}"}],
            },
        )

    client = CloudflareEmailRoutingClient(test_settings, transport=httpx.MockTransport(handler))
    with pytest.raises(CloudflareAPIError) as exc_info:
        await client.get_routing_settings()
    assert exc_info.value.status_code == 403
    assert secret not in exc_info.value.message
    assert "[REDACTED]" in exc_info.value.message


def test_secret_redaction_filter() -> None:
    secret = "cf_super_secret_token_abcdef"
    raw = f"Authorization: Bearer {secret} jwt=eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3OCJ9.sig123456789"
    cleaned = redact_text(raw, [secret])
    assert secret not in cleaned
    assert "eyJhbGci" not in cleaned

    record = logging.LogRecord("test", logging.INFO, "", 1, raw, (), None)
    filt = SecretRedactionFilter([secret])
    assert filt.filter(record) is True
    assert secret not in record.msg

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.core.logging import redact_text
from app.schemas.email_routing import (
    AliasRuleResponse,
    CatchAllRuleResponse,
    DestinationAddressResponse,
    RoutingMode,
)

logger = logging.getLogger(__name__)


class CloudflareAPIError(Exception):
    """Erro sanitizado da API v4 da Cloudflare (nunca inclui o Bearer token)."""

    def __init__(
        self,
        status_code: int,
        message: str,
        cf_errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.cf_errors = cf_errors or []


class EmailRoutingProvider(Protocol):
    """Contrato abstrato de roteamento de e-mail (prepara evolução Modelo 1 -> Modelo 2)."""

    async def get_routing_settings(self) -> dict[str, Any]: ...
    async def get_routing_dns(self) -> list[dict[str, Any]]: ...
    async def list_dns_records(
        self, record_type: str | None = None, name: str | None = None
    ) -> list[dict[str, Any]]: ...
    async def list_rules(self) -> list[AliasRuleResponse]: ...
    async def get_rule(self, rule_id: str) -> AliasRuleResponse: ...
    async def create_alias_rule(
        self,
        *,
        alias_email: str,
        routing_mode: str,
        destination_email: str | None = None,
        name: str | None = None,
        enabled: bool = True,
        priority: int = 0,
    ) -> AliasRuleResponse: ...
    async def update_alias_rule(
        self,
        rule_id: str,
        *,
        alias_email: str,
        routing_mode: str,
        destination_email: str | None = None,
        name: str | None = None,
        enabled: bool = True,
        priority: int = 0,
    ) -> AliasRuleResponse: ...
    async def delete_rule(self, rule_id: str) -> dict[str, Any]: ...
    async def list_destination_addresses(self) -> list[DestinationAddressResponse]: ...
    async def create_destination_address(self, email: str) -> DestinationAddressResponse: ...
    async def get_destination_address(self, address_id: str) -> DestinationAddressResponse: ...
    async def delete_destination_address(self, address_id: str) -> dict[str, Any]: ...
    async def get_catch_all(self) -> CatchAllRuleResponse: ...
    async def update_catch_all(
        self,
        *,
        enabled: bool = True,
        name: str = "GADAP Catch-All Policy",
        action_type: str = "drop",
        destination_email: str | None = None,
    ) -> CatchAllRuleResponse: ...
    async def enforce_catch_all_drop(self) -> CatchAllRuleResponse: ...


def parse_alias_rule(raw: dict[str, Any], domain: str) -> AliasRuleResponse:
    matchers = raw.get("matchers") or []
    actions = raw.get("actions") or []

    alias_email: str | None = None
    for matcher in matchers:
        if matcher.get("type") == "literal" and matcher.get("field") == "to":
            alias_email = str(matcher.get("value", "")).lower()
            break

    local_part: str | None = None
    suffix = f"@{domain.lower()}"
    if alias_email and alias_email.endswith(suffix):
        local_part = alias_email[: -len(suffix)]

    routing_mode: RoutingMode = "forward"
    destination_emails: list[str] = []
    if actions:
        action_type = str(actions[0].get("type", "forward"))
        if action_type == "drop":
            routing_mode = "drop"
        elif action_type == "worker":
            routing_mode = "worker"
            destination_emails = [str(v) for v in (actions[0].get("value") or [])]
        else:
            routing_mode = "forward"
            destination_emails = [str(v) for v in (actions[0].get("value") or [])]

    return AliasRuleResponse(
        id=str(raw.get("id", "")),
        tag=raw.get("tag"),
        name=raw.get("name"),
        alias_email=alias_email,
        local_part=local_part,
        routing_mode=routing_mode,
        destination_emails=destination_emails,
        enabled=bool(raw.get("enabled", True)),
        priority=int(raw.get("priority", 0)),
        raw_matchers=list(matchers),
        raw_actions=list(actions),
    )


def parse_destination_address(raw: dict[str, Any]) -> DestinationAddressResponse:
    verified = raw.get("verified")
    return DestinationAddressResponse(
        id=str(raw.get("id", "")),
        tag=raw.get("tag"),
        email=str(raw.get("email", "")).lower(),
        verified=str(verified) if verified else None,
        is_verified=bool(verified),
        created=raw.get("created"),
        modified=raw.get("modified"),
    )


def parse_catch_all_rule(raw: dict[str, Any]) -> CatchAllRuleResponse:
    matchers = raw.get("matchers") or []
    actions = raw.get("actions") or []
    action_type = "unknown"
    action_values: list[str] = []
    if actions:
        raw_type = str(actions[0].get("type", "unknown"))
        if raw_type in ("drop", "forward", "worker"):
            action_type = raw_type
        action_values = [str(v) for v in (actions[0].get("value") or [])]

    enabled = bool(raw.get("enabled", False))
    return CatchAllRuleResponse(
        id=str(raw["id"]) if raw.get("id") else None,
        tag=raw.get("tag"),
        name=raw.get("name"),
        enabled=enabled,
        action_type=action_type,  # type: ignore[arg-type]
        action_values=action_values,
        is_drop_enforced=(enabled and action_type == "drop"),
        raw_matchers=list(matchers),
        raw_actions=list(actions),
    )


class CloudflareEmailRoutingClient:
    """Cliente assíncrono Cloudflare Email Routing API v4 (zona gadap.com.br)."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.cloudflare_api_base_url.rstrip("/")
        self._zone_id = settings.cloudflare_zone_id.strip()
        self._account_id = settings.cloudflare_account_id.strip()
        self._token = settings.cloudflare_api_token.get_secret_value().strip()
        self._domain = settings.gadap_domain.lower()
        self._transport = transport

    def _require_token(self) -> None:
        if not self._token:
            raise CloudflareAPIError(
                status_code=503,
                message="CLOUDFLARE_API_TOKEN não está configurado no backend.",
            )

    def _require_account_id(self) -> str:
        if not self._account_id:
            raise CloudflareAPIError(
                status_code=503,
                message="CLOUDFLARE_ACCOUNT_ID não está configurado no backend (obrigatório para /accounts/.../email/routing/addresses).",
            )
        return self._account_id

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
            timeout=self._settings.request_timeout_seconds,
            transport=self._transport,
        )

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_token()
        try:
            async with self._build_client() as client:
                response = await client.request(method, path, params=params, json=json_body)
        except httpx.HTTPError as exc:
            safe_msg = redact_text(str(exc), [self._token])
            logger.error("Erro de transporte Cloudflare %s %s: %s", method, path, safe_msg)
            raise CloudflareAPIError(
                status_code=502,
                message=f"Falha de comunicação com a API Cloudflare: {safe_msg}",
            ) from exc

        try:
            payload = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400 or payload.get("success") is False:
            cf_errors = payload.get("errors") or []
            err_texts = [str(e.get("message", e)) for e in cf_errors if isinstance(e, dict)]
            detail = "; ".join(err_texts) if err_texts else f"HTTP {response.status_code}"
            safe_detail = redact_text(detail, [self._token])
            logger.warning("Cloudflare API erro %s %s -> %s", method, path, safe_detail)
            raise CloudflareAPIError(
                status_code=response.status_code if response.status_code >= 400 else 502,
                message=f"Cloudflare API v4 retornou erro: {safe_detail}",
                cf_errors=cf_errors if isinstance(cf_errors, list) else [],
            )

        return payload

    async def _request_paginated(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        per_page: int = 50,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        while True:
            query = dict(params or {})
            query["page"] = page
            query["per_page"] = per_page
            payload = await self._request("GET", path, params=query)
            result = payload.get("result")
            if isinstance(result, list):
                items.extend(result)
            elif result is not None:
                items.append(result)
                break

            result_info = payload.get("result_info") or {}
            total_pages = int(result_info.get("total_pages") or 1)
            if page >= total_pages:
                break
            page += 1
        return items

    # ---- Settings & DNS ----
    async def get_routing_settings(self) -> dict[str, Any]:
        payload = await self._request("GET", f"/zones/{self._zone_id}/email/routing")
        return dict(payload.get("result") or {})

    async def get_routing_dns(self) -> list[dict[str, Any]]:
        payload = await self._request("GET", f"/zones/{self._zone_id}/email/routing/dns")
        result = payload.get("result")
        if isinstance(result, list):
            return list(result)
        return []

    async def list_dns_records(
        self, record_type: str | None = None, name: str | None = None
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if record_type:
            params["type"] = record_type
        if name:
            params["name"] = name
        return await self._request_paginated(f"/zones/{self._zone_id}/dns_records", params=params)

    # ---- Routing Rules (Aliases) ----
    async def list_rules(self) -> list[AliasRuleResponse]:
        raw_rules = await self._request_paginated(f"/zones/{self._zone_id}/email/routing/rules")
        parsed: list[AliasRuleResponse] = []
        for raw in raw_rules:
            matchers = raw.get("matchers") or []
            # Ignora a regra catch-all ("type": "all") na lista de aliases literais
            if any(m.get("type") == "all" for m in matchers):
                continue
            parsed.append(parse_alias_rule(raw, self._domain))
        return parsed

    async def get_rule(self, rule_id: str) -> AliasRuleResponse:
        payload = await self._request("GET", f"/zones/{self._zone_id}/email/routing/rules/{rule_id}")
        return parse_alias_rule(payload.get("result") or {}, self._domain)

    def _build_rule_payload(
        self,
        *,
        alias_email: str,
        routing_mode: str,
        destination_email: str | None,
        name: str | None,
        enabled: bool,
        priority: int,
    ) -> dict[str, Any]:
        if routing_mode == "drop":
            actions: list[dict[str, Any]] = [{"type": "drop"}]
        elif routing_mode == "worker":
            worker_name = (destination_email or self._settings.inbound_worker_name).strip()
            if not worker_name:
                raise ValueError("worker_name é obrigatório quando routing_mode='worker'.")
            actions = [{"type": "worker", "value": [worker_name]}]
        else:
            if not destination_email:
                raise ValueError("destination_email é obrigatório quando routing_mode='forward'.")
            actions = [{"type": "forward", "value": [destination_email.lower()]}]

        return {
            "name": name or f"GADAP Alias: {alias_email}",
            "enabled": enabled,
            "priority": priority,
            "matchers": [{"type": "literal", "field": "to", "value": alias_email.lower()}],
            "actions": actions,
        }

    async def create_alias_rule(
        self,
        *,
        alias_email: str,
        routing_mode: str,
        destination_email: str | None = None,
        name: str | None = None,
        enabled: bool = True,
        priority: int = 0,
    ) -> AliasRuleResponse:
        body = self._build_rule_payload(
            alias_email=alias_email,
            routing_mode=routing_mode,
            destination_email=destination_email,
            name=name,
            enabled=enabled,
            priority=priority,
        )
        payload = await self._request(
            "POST", f"/zones/{self._zone_id}/email/routing/rules", json_body=body
        )
        return parse_alias_rule(payload.get("result") or {}, self._domain)

    async def update_alias_rule(
        self,
        rule_id: str,
        *,
        alias_email: str,
        routing_mode: str,
        destination_email: str | None = None,
        name: str | None = None,
        enabled: bool = True,
        priority: int = 0,
    ) -> AliasRuleResponse:
        body = self._build_rule_payload(
            alias_email=alias_email,
            routing_mode=routing_mode,
            destination_email=destination_email,
            name=name,
            enabled=enabled,
            priority=priority,
        )
        payload = await self._request(
            "PUT", f"/zones/{self._zone_id}/email/routing/rules/{rule_id}", json_body=body
        )
        return parse_alias_rule(payload.get("result") or {}, self._domain)

    async def delete_rule(self, rule_id: str) -> dict[str, Any]:
        payload = await self._request("DELETE", f"/zones/{self._zone_id}/email/routing/rules/{rule_id}")
        return dict(payload.get("result") or {})

    # ---- Destination Addresses (Account-scoped) ----
    async def list_destination_addresses(self) -> list[DestinationAddressResponse]:
        account_id = self._require_account_id()
        raw_items = await self._request_paginated(f"/accounts/{account_id}/email/routing/addresses")
        return [parse_destination_address(item) for item in raw_items]

    async def create_destination_address(self, email: str) -> DestinationAddressResponse:
        account_id = self._require_account_id()
        payload = await self._request(
            "POST",
            f"/accounts/{account_id}/email/routing/addresses",
            json_body={"email": email.strip().lower()},
        )
        return parse_destination_address(payload.get("result") or {})

    async def get_destination_address(self, address_id: str) -> DestinationAddressResponse:
        account_id = self._require_account_id()
        payload = await self._request(
            "GET", f"/accounts/{account_id}/email/routing/addresses/{address_id}"
        )
        return parse_destination_address(payload.get("result") or {})

    async def delete_destination_address(self, address_id: str) -> dict[str, Any]:
        account_id = self._require_account_id()
        payload = await self._request(
            "DELETE", f"/accounts/{account_id}/email/routing/addresses/{address_id}"
        )
        return dict(payload.get("result") or {})

    # ---- Catch-All ----
    async def get_catch_all(self) -> CatchAllRuleResponse:
        payload = await self._request("GET", f"/zones/{self._zone_id}/email/routing/rules/catch_all")
        return parse_catch_all_rule(payload.get("result") or {})

    async def update_catch_all(
        self,
        *,
        enabled: bool = True,
        name: str = "GADAP Catch-All Policy",
        action_type: str = "drop",
        destination_email: str | None = None,
    ) -> CatchAllRuleResponse:
        if action_type == "drop":
            actions: list[dict[str, Any]] = [{"type": "drop"}]
        elif action_type == "forward":
            if not destination_email:
                raise ValueError("destination_email é obrigatório para catch-all forward.")
            actions = [{"type": "forward", "value": [destination_email.lower()]}]
        else:
            raise ValueError(f"action_type não suportado na Fase 1: {action_type}")

        body = {
            "enabled": enabled,
            "name": name,
            "matchers": [{"type": "all"}],
            "actions": actions,
        }
        payload = await self._request(
            "PUT", f"/zones/{self._zone_id}/email/routing/rules/catch_all", json_body=body
        )
        return parse_catch_all_rule(payload.get("result") or {})

    async def enforce_catch_all_drop(self) -> CatchAllRuleResponse:
        return await self.update_catch_all(
            enabled=True,
            name="GADAP Drop Unmatched Emails",
            action_type="drop",
        )

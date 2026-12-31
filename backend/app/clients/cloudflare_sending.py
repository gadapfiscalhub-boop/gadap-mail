from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from app.clients.cloudflare import CloudflareAPIError
from app.core.config import Settings
from app.core.logging import redact_text
from app.schemas.mailbox import SendEmailResultResponse, SuppressionEntry

logger = logging.getLogger(__name__)


class EmailSendingProvider(Protocol):
    """Contrato abstrato para envio outbound e entregabilidade (Cloudflare Email Sending)."""

    async def send_email(
        self,
        *,
        from_address: str,
        from_name: str | None,
        to: list[str],
        subject: str,
        text: str,
        html: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SendEmailResultResponse: ...

    async def get_sending_limits(self) -> dict[str, Any]: ...
    async def list_suppressions(self, page: int = 1, per_page: int = 100) -> list[SuppressionEntry]: ...
    async def create_suppression(self, email: str, expires_at: str | None = None) -> SuppressionEntry: ...
    async def delete_suppression(self, suppression_id: str) -> dict[str, Any]: ...


class CloudflareEmailSendingClient:
    """Cliente REST API v4 para Cloudflare Email Sending (envio, quota e supressões)."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.cloudflare_api_base_url.rstrip("/")
        self._account_id = settings.cloudflare_account_id.strip()
        self._token = settings.cloudflare_api_token.get_secret_value().strip()
        self._transport = transport

    def _require_credentials(self) -> str:
        if not self._token:
            raise CloudflareAPIError(
                status_code=503,
                message="CLOUDFLARE_API_TOKEN não configurado no backend.",
            )
        if not self._account_id:
            raise CloudflareAPIError(
                status_code=503,
                message="CLOUDFLARE_ACCOUNT_ID não configurado no backend (obrigatório para Email Sending).",
            )
        return self._account_id

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._require_credentials()
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Content-Type": "application/json",
                },
                timeout=self._settings.request_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.request(method, path, params=params, json=json_body)
        except httpx.HTTPError as exc:
            safe_msg = redact_text(str(exc), [self._token])
            logger.error("Erro de transporte Email Sending %s %s: %s", method, path, safe_msg)
            raise CloudflareAPIError(
                status_code=502,
                message=f"Falha ao comunicar com Cloudflare Email Sending: {safe_msg}",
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
            logger.warning("Email Sending erro %s %s -> %s", method, path, safe_detail)
            raise CloudflareAPIError(
                status_code=response.status_code if response.status_code >= 400 else 502,
                message=f"Cloudflare Email Sending erro: {safe_detail}",
                cf_errors=cf_errors if isinstance(cf_errors, list) else [],
            )

        return payload

    async def send_email(
        self,
        *,
        from_address: str,
        from_name: str | None,
        to: list[str],
        subject: str,
        text: str,
        html: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SendEmailResultResponse:
        account_id = self._require_credentials()
        # REST API Cloudflare Email Sending usa { address, name } e reply_to (snake_case).
        body: dict[str, Any] = {
            "from": {"address": from_address.lower(), "name": from_name or from_address},
            "to": [addr.lower() for addr in to],
            "subject": subject,
            "text": text,
            "html": html,
        }
        if cc:
            body["cc"] = [addr.lower() for addr in cc]
        if bcc:
            body["bcc"] = [addr.lower() for addr in bcc]
        if reply_to:
            body["reply_to"] = reply_to.lower()
        if headers:
            body["headers"] = headers

        payload = await self._request(
            "POST",
            f"/accounts/{account_id}/email/sending/send",
            json_body=body,
        )
        result = payload.get("result") or {}
        delivered = [str(x) for x in (result.get("delivered") or [])]
        queued = [str(x) for x in (result.get("queued") or [])]
        permanent_bounces = [str(x) for x in (result.get("permanent_bounces") or [])]
        return SendEmailResultResponse(
            delivered=delivered,
            queued=queued,
            permanent_bounces=permanent_bounces,
        )

    async def get_sending_limits(self) -> dict[str, Any]:
        account_id = self._require_credentials()
        payload = await self._request("GET", f"/accounts/{account_id}/email/sending/limits")
        return dict(payload.get("result") or {})

    async def list_suppressions(self, page: int = 1, per_page: int = 100) -> list[SuppressionEntry]:
        account_id = self._require_credentials()
        payload = await self._request(
            "GET",
            f"/accounts/{account_id}/email/sending/suppression",
            params={
                "page": page,
                "per_page": min(max(per_page, 1), 1000),
                "order": "created_at",
                "direction": "desc",
            },
        )
        items = payload.get("result") or []
        return [
            SuppressionEntry(
                id=str(item.get("id", "")),
                email=str(item.get("email", "")).lower(),
                reason=str(item.get("reason", "manual")),
                created_at=item.get("created_at"),
                expires_at=item.get("expires_at"),
            )
            for item in items
            if isinstance(item, dict)
        ]

    async def create_suppression(
        self, email: str, expires_at: str | None = None
    ) -> SuppressionEntry:
        account_id = self._require_credentials()
        body: dict[str, Any] = {"email": email.strip().lower()}
        if expires_at:
            body["expires_at"] = expires_at
        payload = await self._request(
            "POST",
            f"/accounts/{account_id}/email/sending/suppression",
            json_body=body,
        )
        item = payload.get("result") or {}
        return SuppressionEntry(
            id=str(item.get("id", "")),
            email=str(item.get("email", email)).lower(),
            reason=str(item.get("reason", "manual")),
            created_at=item.get("created_at"),
            expires_at=item.get("expires_at"),
        )

    async def delete_suppression(self, suppression_id: str) -> dict[str, Any]:
        account_id = self._require_credentials()
        payload = await self._request(
            "DELETE",
            f"/accounts/{account_id}/email/sending/suppression/{suppression_id}",
        )
        return dict(payload.get("result") or {})

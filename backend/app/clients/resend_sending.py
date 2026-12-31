from __future__ import annotations

import logging
from typing import Any

import httpx

from app.clients.cloudflare import CloudflareAPIError
from app.core.config import Settings
from app.core.logging import redact_text
from app.schemas.mailbox import SendEmailResultResponse, SuppressionEntry

logger = logging.getLogger(__name__)


class ResendEmailSendingClient:
    """Cliente REST para Resend (provedor padrao gratuito: 100/dia e 3.000/mes por conta)."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._base_url = settings.resend_api_base_url.rstrip("/")
        self._api_key = settings.resend_api_key.get_secret_value().strip()
        self._transport = transport

    def _require_key(self) -> str:
        if not self._api_key:
            raise CloudflareAPIError(
                status_code=503,
                message="RESEND_API_KEY nao configurada no backend (backend/.env).",
            )
        return self._api_key

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        api_key = self._require_key()
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                timeout=self._settings.request_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.request(method, path, json=json_body)
        except httpx.HTTPError as exc:
            safe_msg = redact_text(str(exc), [api_key])
            logger.error("Erro de transporte Resend %s %s: %s", method, path, safe_msg)
            raise CloudflareAPIError(
                status_code=502,
                message=f"Falha ao comunicar com a API Resend: {safe_msg}",
            ) from exc

        try:
            payload = response.json()
        except ValueError:
            payload = {}

        if response.status_code >= 400:
            detail = str(payload.get("message") or payload.get("error") or f"HTTP {response.status_code}")
            safe_detail = redact_text(detail, [api_key])
            logger.warning("Resend API erro %s %s -> %s", method, path, safe_detail)
            raise CloudflareAPIError(
                status_code=response.status_code,
                message=f"Resend API retornou erro: {safe_detail}",
                cf_errors=[payload] if isinstance(payload, dict) and payload else [],
            )

        return payload if isinstance(payload, dict) else {}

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
        formatted_from = f"{from_name} <{from_address.lower()}>" if from_name else from_address.lower()
        body: dict[str, Any] = {
            "from": formatted_from,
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

        payload = await self._request("POST", "/emails", json_body=body)
        # Resend retorna { "id": "..." } quando aceita o envio para entrega.
        if payload.get("id"):
            return SendEmailResultResponse(
                delivered=[],
                queued=[addr.lower() for addr in to],
                permanent_bounces=[],
            )
        return SendEmailResultResponse(
            delivered=[addr.lower() for addr in to],
            queued=[],
            permanent_bounces=[],
        )

    async def get_sending_limits(self) -> dict[str, Any]:
        # Cota do plano gratuito Resend (compartilhada entre todos os sistemas da conta GADAP).
        return {
            "provider": "resend",
            "quota": {
                "value": 100,
                "unit": "day",
                "monthly_value": 3000,
                "note": "Cota gratuita Resend compartilhada entre todos os sistemas da conta.",
            },
        }

    async def list_suppressions(self, page: int = 1, per_page: int = 100) -> list[SuppressionEntry]:
        _ = (page, per_page)
        return []

    async def create_suppression(
        self, email: str, expires_at: str | None = None
    ) -> SuppressionEntry:
        _ = (email, expires_at)
        raise CloudflareAPIError(
            status_code=501,
            message="No Resend, supressoes sao gerenciadas automaticamente pelo painel Resend.",
        )

    async def delete_suppression(self, suppression_id: str) -> dict[str, Any]:
        _ = suppression_id
        raise CloudflareAPIError(
            status_code=501,
            message="No Resend, supressoes sao gerenciadas automaticamente pelo painel Resend.",
        )

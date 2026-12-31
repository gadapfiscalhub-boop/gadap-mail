from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import Settings
from app.core.logging import redact_text

logger = logging.getLogger(__name__)


class SupabaseAdminClient:
    """Cliente REST server-side para Supabase (service_role) usado em audit_logs e snapshots."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = settings.normalized_supabase_url
        self._service_role_key = settings.supabase_service_role_key.get_secret_value().strip()
        self._timeout = settings.request_timeout_seconds
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._base_url and self._service_role_key)

    def _headers(self, *, prefer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=f"{self._base_url}/rest/v1",
            timeout=self._timeout,
            transport=self._transport,
        )

    async def insert_audit_log(self, row: dict[str, Any]) -> dict[str, Any] | None:
        if not self.is_configured:
            return None
        try:
            async with self._client() as client:
                resp = await client.post(
                    "/audit_logs",
                    headers=self._headers(prefer="return=representation"),
                    json=row,
                )
                resp.raise_for_status()
                data = resp.json()
                return data[0] if isinstance(data, list) and data else None
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao gravar audit_log no Supabase: %s",
                redact_text(str(exc), [self._service_role_key]),
            )
            return None

    async def list_audit_logs(
        self,
        *,
        limit: int = 50,
        action: str | None = None,
        resource_type: str | None = None,
    ) -> list[dict[str, Any]]:
        if not self.is_configured:
            return []
        params: dict[str, str] = {
            "select": "*",
            "order": "created_at.desc",
            "limit": str(max(1, min(limit, 200))),
        }
        if action:
            params["action"] = f"eq.{action}"
        if resource_type:
            params["resource_type"] = f"eq.{resource_type}"

        try:
            async with self._client() as client:
                resp = await client.get("/audit_logs", headers=self._headers(), params=params)
                resp.raise_for_status()
                data = resp.json()
                return list(data) if isinstance(data, list) else []
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao consultar audit_logs no Supabase: %s",
                redact_text(str(exc), [self._service_role_key]),
            )
            return []

    async def insert_dns_audit_snapshot(self, row: dict[str, Any]) -> None:
        if not self.is_configured:
            return
        try:
            async with self._client() as client:
                resp = await client.post(
                    "/dns_audit_snapshots",
                    headers=self._headers(prefer="return=minimal"),
                    json=row,
                )
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao persistir dns_audit_snapshot no Supabase: %s",
                redact_text(str(exc), [self._service_role_key]),
            )

    # ---- Helpers genéricos REST (Fase 2: mailboxes, threads, messages, attachments) ----
    async def select_rows(self, table: str, params: dict[str, str]) -> list[dict[str, Any]]:
        if not self.is_configured:
            return []
        try:
            async with self._client() as client:
                resp = await client.get(f"/{table}", headers=self._headers(), params=params)
                resp.raise_for_status()
                data = resp.json()
                return list(data) if isinstance(data, list) else []
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao consultar %s no Supabase: %s",
                table,
                redact_text(str(exc), [self._service_role_key]),
            )
            return []

    async def insert_row(self, table: str, row: dict[str, Any]) -> dict[str, Any] | None:
        if not self.is_configured:
            return None
        try:
            async with self._client() as client:
                resp = await client.post(
                    f"/{table}",
                    headers=self._headers(prefer="return=representation"),
                    json=row,
                )
                resp.raise_for_status()
                data = resp.json()
                return data[0] if isinstance(data, list) and data else None
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao inserir em %s no Supabase: %s",
                table,
                redact_text(str(exc), [self._service_role_key]),
            )
            return None

    async def upsert_row(
        self, table: str, row: dict[str, Any], *, on_conflict: str
    ) -> dict[str, Any] | None:
        if not self.is_configured:
            return None
        try:
            async with self._client() as client:
                resp = await client.post(
                    f"/{table}",
                    headers=self._headers(prefer="resolution=merge-duplicates,return=representation"),
                    params={"on_conflict": on_conflict},
                    json=row,
                )
                resp.raise_for_status()
                data = resp.json()
                return data[0] if isinstance(data, list) and data else None
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao fazer upsert em %s no Supabase: %s",
                table,
                redact_text(str(exc), [self._service_role_key]),
            )
            return None

    async def update_rows(
        self, table: str, filters: dict[str, str], patch: dict[str, Any]
    ) -> list[dict[str, Any]]:
        if not self.is_configured:
            return []
        try:
            async with self._client() as client:
                resp = await client.patch(
                    f"/{table}",
                    headers=self._headers(prefer="return=representation"),
                    params=filters,
                    json=patch,
                )
                resp.raise_for_status()
                data = resp.json()
                return list(data) if isinstance(data, list) else []
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao atualizar %s no Supabase: %s",
                table,
                redact_text(str(exc), [self._service_role_key]),
            )
            return []

    async def delete_rows(self, table: str, filters: dict[str, str]) -> bool:
        if not self.is_configured:
            return False
        try:
            async with self._client() as client:
                resp = await client.delete(f"/{table}", headers=self._headers(), params=filters)
                resp.raise_for_status()
                return True
        except httpx.HTTPError as exc:
            logger.error(
                "Falha ao deletar em %s no Supabase: %s",
                table,
                redact_text(str(exc), [self._service_role_key]),
            )
            return False

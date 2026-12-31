from __future__ import annotations

import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Literal

from app.clients.supabase_admin import SupabaseAdminClient
from app.core.logging import request_id_ctx
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import AuditLogListResponse, AuditLogResponse, DnsAuditReport

_SENSITIVE_KEY_TOKENS = ("token", "secret", "password", "authorization", "api_key", "service_role")


def sanitize_state(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Remove/mascara campos sensíveis antes de gravar snapshots em audit_logs."""
    if data is None:
        return None
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if any(tok in key.lower() for tok in _SENSITIVE_KEY_TOKENS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = sanitize_state(value)
        elif isinstance(value, list):
            sanitized[key] = [
                sanitize_state(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            sanitized[key] = value
    return sanitized


class AuditService:
    """Serviço de auditoria com persistência no Supabase e fallback em memória para dev/test."""

    def __init__(self, supabase_admin: SupabaseAdminClient, max_memory_entries: int = 500) -> None:
        self._supabase = supabase_admin
        self._memory_logs: deque[dict[str, Any]] = deque(maxlen=max_memory_entries)

    @property
    def storage_mode(self) -> Literal["supabase", "memory_fallback"]:
        return "supabase" if self._supabase.is_configured else "memory_fallback"

    async def record(
        self,
        *,
        actor: AuthenticatedAdmin,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        status: Literal["success", "failure"] = "success",
        before_state: dict[str, Any] | None = None,
        after_state: dict[str, Any] | None = None,
        error_message: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "actor_user_id": actor.user_id,
            "actor_email": actor.email,
            "actor_aal": actor.aal,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "request_id": request_id_ctx.get() or None,
            "ip_address": ip_address,
            "user_agent": user_agent[:512] if user_agent else None,
            "status": status,
            "before_state": sanitize_state(before_state),
            "after_state": sanitize_state(after_state),
            "error_message": error_message,
        }

        if self._supabase.is_configured:
            saved = await self._supabase.insert_audit_log(payload)
            if saved is not None:
                return saved

        fallback_row = {
            "id": str(uuid.uuid4()),
            **payload,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self._memory_logs.appendleft(fallback_row)
        return fallback_row

    async def list_logs(
        self,
        *,
        limit: int = 50,
        action: str | None = None,
        resource_type: str | None = None,
    ) -> AuditLogListResponse:
        if self._supabase.is_configured:
            rows = await self._supabase.list_audit_logs(
                limit=limit, action=action, resource_type=resource_type
            )
            return AuditLogListResponse(
                items=[AuditLogResponse(**row) for row in rows],
                storage_mode="supabase",
            )

        filtered: list[dict[str, Any]] = []
        for entry in self._memory_logs:
            if action and entry.get("action") != action:
                continue
            if resource_type and entry.get("resource_type") != resource_type:
                continue
            filtered.append(entry)
            if len(filtered) >= limit:
                break

        return AuditLogListResponse(
            items=[AuditLogResponse(**row) for row in filtered],
            storage_mode="memory_fallback",
        )

    async def save_dns_snapshot(
        self,
        *,
        actor: AuthenticatedAdmin,
        report: DnsAuditReport,
    ) -> None:
        if not self._supabase.is_configured:
            return
        await self._supabase.insert_dns_audit_snapshot(
            {
                "zone_id": report.zone_id,
                "domain": report.domain,
                "overall_status": report.overall_status,
                "score": report.score,
                "report": report.model_dump(mode="json"),
                "audited_by": actor.user_id,
            }
        )

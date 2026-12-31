from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_audit_service, require_auditor_aal2
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import AuditLogListResponse
from app.services.audit_service import AuditService

router = APIRouter(prefix="/audit-logs", tags=["Auditoria (Logs)"])


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None, max_length=100),
    resource_type: str | None = Query(default=None, max_length=100),
) -> AuditLogListResponse:
    return await audit.list_logs(limit=limit, action=action, resource_type=resource_type)

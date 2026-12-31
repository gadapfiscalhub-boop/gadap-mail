from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import client_meta, get_audit_service, get_cf_client, require_admin_aal2, require_auditor_aal2
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import CatchAllRuleResponse, CatchAllUpdateRequest
from app.services.audit_service import AuditService

router = APIRouter(prefix="/catch-all", tags=["Catch-All"])


@router.get("", response_model=CatchAllRuleResponse)
async def get_catch_all_policy(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
) -> CatchAllRuleResponse:
    try:
        return await cf.get_catch_all()
    except CloudflareAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc


@router.put("", response_model=CatchAllRuleResponse)
async def update_catch_all_policy(
    payload: CatchAllUpdateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> CatchAllRuleResponse:
    ip, ua = client_meta(request)
    before: dict | None = None
    try:
        current = await cf.get_catch_all()
        before = current.model_dump(exclude={"raw_matchers", "raw_actions"})
        updated = await cf.update_catch_all(
            enabled=payload.enabled,
            name=payload.name,
            action_type=payload.action_type,
            destination_email=payload.destination_email,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": str(exc)},
        ) from exc
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="catch_all.update",
            resource_type="catch_all_rule",
            resource_id="catch_all",
            status="failure",
            before_state=before,
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc

    await audit.record(
        actor=admin,
        action="catch_all.update",
        resource_type="catch_all_rule",
        resource_id=updated.id or "catch_all",
        status="success",
        before_state=before,
        after_state=updated.model_dump(exclude={"raw_matchers", "raw_actions"}),
        ip_address=ip,
        user_agent=ua,
    )
    return updated


@router.post("/enforce-drop", response_model=CatchAllRuleResponse)
async def enforce_catch_all_drop(
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> CatchAllRuleResponse:
    ip, ua = client_meta(request)
    before: dict | None = None
    try:
        current = await cf.get_catch_all()
        before = current.model_dump(exclude={"raw_matchers", "raw_actions"})
        updated = await cf.enforce_catch_all_drop()
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="catch_all.enforce_drop",
            resource_type="catch_all_rule",
            resource_id="catch_all",
            status="failure",
            before_state=before,
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc

    await audit.record(
        actor=admin,
        action="catch_all.enforce_drop",
        resource_type="catch_all_rule",
        resource_id=updated.id or "catch_all",
        status="success",
        before_state=before,
        after_state=updated.model_dump(exclude={"raw_matchers", "raw_actions"}),
        ip_address=ip,
        user_agent=ua,
    )
    return updated

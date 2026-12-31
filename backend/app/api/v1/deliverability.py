from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.deps import (
    client_meta,
    get_app_settings,
    get_audit_service,
    get_cf_client,
    get_sending_client,
    require_admin_aal2,
    require_auditor_aal2,
)
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.clients.cloudflare_sending import EmailSendingProvider
from app.core.config import Settings
from app.core.security import AuthenticatedAdmin
from app.schemas.mailbox import (
    DeliverabilitySummaryResponse,
    SuppressionCreateRequest,
    SuppressionEntry,
)
from app.services.audit_service import AuditService

router = APIRouter(prefix="/deliverability", tags=["Entregabilidade"])


@router.get("/summary", response_model=DeliverabilitySummaryResponse)
async def get_deliverability_summary(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DeliverabilitySummaryResponse:
    domain = settings.gadap_domain.lower()
    dkim_suffix = f"._domainkey.{domain}"
    dkim_records: list[str] = []
    dkim_status = "critical"
    error_parts: list[str] = []

    try:
        dns_records = await cf.list_dns_records()
        for rec in dns_records:
            r_type = str(rec.get("type", "")).upper()
            r_name = str(rec.get("name", "")).strip().lower().rstrip(".")
            if r_name.endswith(dkim_suffix) and r_type in ("TXT", "CNAME"):
                dkim_records.append(f"{r_type} {r_name} -> {rec.get('content', '')}")
        dkim_status = "healthy" if dkim_records else "warning"
    except CloudflareAPIError as exc:
        error_parts.append(exc.message)

    daily_quota: int | None = None
    monthly_quota: int | None = None
    quota_unit = "day"
    provider = str(settings.email_sending_provider)
    suppressions_count = 0
    sending_configured = False

    try:
        limits = await sending.get_sending_limits()
        provider = str(limits.get("provider") or provider)
        quota = limits.get("quota") or {}
        if "value" in quota:
            daily_quota = int(quota["value"])
        if "monthly_value" in quota:
            monthly_quota = int(quota["monthly_value"])
        if "unit" in quota:
            quota_unit = str(quota["unit"])
        suppressions = await sending.list_suppressions(page=1, per_page=100)
        suppressions_count = len(suppressions)
        sending_configured = (
            settings.is_resend_configured
            if provider == "resend"
            else settings.is_cloudflare_configured
        )
    except CloudflareAPIError as exc:
        error_parts.append(exc.message)

    return DeliverabilitySummaryResponse(
        domain=domain,
        zone_id=settings.cloudflare_zone_id,
        provider=provider,
        daily_quota=daily_quota,
        monthly_quota=monthly_quota,
        quota_unit=quota_unit,
        suppressions_count=suppressions_count,
        dkim_status=dkim_status,  # type: ignore[arg-type]
        dkim_records=dkim_records,
        sending_configured=sending_configured,
        error_message="; ".join(error_parts) if error_parts else None,
    )


@router.get("/suppressions", response_model=list[SuppressionEntry])
async def list_suppressions(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=100, ge=1, le=1000),
) -> list[SuppressionEntry]:
    try:
        return await sending.list_suppressions(page=page, per_page=per_page)
    except CloudflareAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message},
        ) from exc


@router.post("/suppressions", response_model=SuppressionEntry, status_code=status.HTTP_201_CREATED)
async def create_suppression(
    payload: SuppressionCreateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> SuppressionEntry:
    ip, ua = client_meta(request)
    try:
        created = await sending.create_suppression(payload.email, expires_at=payload.expires_at)
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="suppression.create",
            resource_type="email_suppression",
            resource_id=payload.email,
            status="failure",
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message},
        ) from exc

    await audit.record(
        actor=admin,
        action="suppression.create",
        resource_type="email_suppression",
        resource_id=created.id,
        status="success",
        after_state=created.model_dump(),
        ip_address=ip,
        user_agent=ua,
    )
    return created


@router.delete("/suppressions/{suppression_id}")
async def delete_suppression(
    suppression_id: str,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> dict[str, str]:
    ip, ua = client_meta(request)
    try:
        await sending.delete_suppression(suppression_id)
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="suppression.delete",
            resource_type="email_suppression",
            resource_id=suppression_id,
            status="failure",
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message},
        ) from exc

    await audit.record(
        actor=admin,
        action="suppression.delete",
        resource_type="email_suppression",
        resource_id=suppression_id,
        status="success",
        ip_address=ip,
        user_agent=ua,
    )
    return {"status": "deleted", "id": suppression_id}

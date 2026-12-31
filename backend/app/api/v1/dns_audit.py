from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.deps import client_meta, get_app_settings, get_audit_service, get_cf_client, require_auditor_aal2
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.core.config import Settings
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import DnsAuditReport
from app.services.audit_service import AuditService
from app.services.dns_audit import evaluate_dns_audit

router = APIRouter(prefix="/dns-audit", tags=["Auditoria DNS"])


@router.get("", response_model=DnsAuditReport)
async def run_dns_audit(
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DnsAuditReport:
    ip, ua = client_meta(request)
    try:
        routing_settings = await cf.get_routing_settings()
        routing_dns = await cf.get_routing_dns()
        dns_records = await cf.list_dns_records()
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="dns.audit",
            resource_type="dns_zone",
            resource_id=settings.cloudflare_zone_id,
            status="failure",
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc

    report = evaluate_dns_audit(
        domain=settings.gadap_domain,
        zone_id=settings.cloudflare_zone_id,
        routing_settings=routing_settings,
        routing_dns=routing_dns,
        dns_records=dns_records,
    )

    await audit.save_dns_snapshot(actor=admin, report=report)
    await audit.record(
        actor=admin,
        action="dns.audit",
        resource_type="dns_zone",
        resource_id=settings.cloudflare_zone_id,
        status="success",
        after_state={"overall_status": report.overall_status, "score": report.score},
        ip_address=ip,
        user_agent=ua,
    )
    return report

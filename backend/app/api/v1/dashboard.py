from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import (
    get_app_settings,
    get_audit_service,
    get_cf_client,
    get_mailbox_service,
    require_auditor_aal2,
)
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.core.config import Settings
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import DashboardSummaryResponse
from app.services.audit_service import AuditService
from app.services.dns_audit import evaluate_dns_audit
from app.services.mailbox_service import MailboxService

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    mailboxes: Annotated[MailboxService, Depends(get_mailbox_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DashboardSummaryResponse:
    try:
        aliases = await cf.list_rules()
        destinations = await cf.list_destination_addresses()
        catch_all = await cf.get_catch_all()
        routing_settings = await cf.get_routing_settings()
        routing_dns = await cf.get_routing_dns()
        dns_records = await cf.list_dns_records()
    except CloudflareAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc

    dns_report = evaluate_dns_audit(
        domain=settings.gadap_domain,
        zone_id=settings.cloudflare_zone_id,
        routing_settings=routing_settings,
        routing_dns=routing_dns,
        dns_records=dns_records,
    )
    verified_count = sum(1 for d in destinations if d.is_verified)
    worker_aliases_count = sum(1 for a in aliases if a.routing_mode == "worker")
    mailboxes_total, unread_threads_total = await mailboxes.count_stats()

    return DashboardSummaryResponse(
        domain=settings.gadap_domain,
        zone_id=settings.cloudflare_zone_id,
        architecture_phase="phase-2-model-1-to-2",
        aliases_total=len(aliases),
        aliases_enabled=sum(1 for a in aliases if a.enabled),
        aliases_worker_mode=worker_aliases_count,
        mailboxes_total=mailboxes_total,
        unread_threads_total=unread_threads_total,
        destinations_total=len(destinations),
        destinations_verified=verified_count,
        destinations_pending=len(destinations) - verified_count,
        catch_all_is_drop=catch_all.is_drop_enforced,
        catch_all_action=catch_all.action_type,
        dns_overall_status=dns_report.overall_status,
        dns_score=dns_report.score,
        email_routing_enabled=bool(routing_settings.get("enabled", False)),
        audit_storage_mode=audit.storage_mode,
    )

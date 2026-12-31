from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import (
    client_meta,
    get_app_settings,
    get_audit_service,
    get_cf_client,
    get_mailbox_service,
    require_admin_aal2,
    require_auditor_aal2,
)
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.core.config import Settings
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import (
    AliasCreateRequest,
    AliasRuleResponse,
    AliasToggleRequest,
    AliasUpdateRequest,
)
from app.schemas.mailbox import MailboxCreateRequest, MigrateAliasRequest, MigrateAliasResponse
from app.services.audit_service import AuditService
from app.services.mailbox_service import MailboxService

router = APIRouter(prefix="/aliases", tags=["Aliases"])


def _raise_cf_http_error(exc: CloudflareAPIError) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
    ) from exc


@router.get("", response_model=list[AliasRuleResponse])
async def list_aliases(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
) -> list[AliasRuleResponse]:
    try:
        return await cf.list_rules()
    except CloudflareAPIError as exc:
        _raise_cf_http_error(exc)


@router.post("", response_model=AliasRuleResponse, status_code=status.HTTP_201_CREATED)
async def create_alias(
    payload: AliasCreateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AliasRuleResponse:
    ip, ua = client_meta(request)
    alias_email = f"{payload.local_part}@{settings.gadap_domain.lower()}"
    try:
        created = await cf.create_alias_rule(
            alias_email=alias_email,
            routing_mode=payload.routing_mode,
            destination_email=payload.destination_email,
            name=payload.name,
            enabled=payload.enabled,
            priority=payload.priority,
        )
    except ValueError as exc:
        await audit.record(
            actor=admin,
            action="alias.create",
            resource_type="mail_alias",
            resource_id=alias_email,
            status="failure",
            after_state=payload.model_dump(),
            error_message=str(exc),
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": str(exc)},
        ) from exc
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="alias.create",
            resource_type="mail_alias",
            resource_id=alias_email,
            status="failure",
            after_state=payload.model_dump(),
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        _raise_cf_http_error(exc)

    await audit.record(
        actor=admin,
        action="alias.create",
        resource_type="mail_alias",
        resource_id=created.id,
        status="success",
        after_state=created.model_dump(exclude={"raw_matchers", "raw_actions"}),
        ip_address=ip,
        user_agent=ua,
    )
    return created


@router.put("/{rule_id}", response_model=AliasRuleResponse)
async def update_alias(
    rule_id: str,
    payload: AliasUpdateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AliasRuleResponse:
    ip, ua = client_meta(request)
    try:
        current = await cf.get_rule(rule_id)
    except CloudflareAPIError as exc:
        _raise_cf_http_error(exc)

    local_part = payload.local_part or current.local_part
    alias_email = (
        f"{local_part}@{settings.gadap_domain.lower()}" if local_part else (current.alias_email or "")
    )
    routing_mode = payload.routing_mode or (
        "drop" if current.routing_mode == "drop" else "forward"
    )
    destination_email = (
        payload.destination_email
        if payload.destination_email is not None
        else (current.destination_emails[0] if current.destination_emails else None)
    )
    enabled = payload.enabled if payload.enabled is not None else current.enabled
    priority = payload.priority if payload.priority is not None else current.priority
    name = payload.name if payload.name is not None else current.name

    try:
        updated = await cf.update_alias_rule(
            rule_id,
            alias_email=alias_email,
            routing_mode=routing_mode,
            destination_email=destination_email,
            name=name,
            enabled=enabled,
            priority=priority,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "VALIDATION_ERROR", "message": str(exc)},
        ) from exc
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="alias.update",
            resource_type="mail_alias",
            resource_id=rule_id,
            status="failure",
            before_state=current.model_dump(exclude={"raw_matchers", "raw_actions"}),
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        _raise_cf_http_error(exc)

    await audit.record(
        actor=admin,
        action="alias.update",
        resource_type="mail_alias",
        resource_id=rule_id,
        status="success",
        before_state=current.model_dump(exclude={"raw_matchers", "raw_actions"}),
        after_state=updated.model_dump(exclude={"raw_matchers", "raw_actions"}),
        ip_address=ip,
        user_agent=ua,
    )
    return updated


@router.patch("/{rule_id}/toggle", response_model=AliasRuleResponse)
async def toggle_alias(
    rule_id: str,
    payload: AliasToggleRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> AliasRuleResponse:
    ip, ua = client_meta(request)
    try:
        current = await cf.get_rule(rule_id)
        routing_mode = "drop" if current.routing_mode == "drop" else "forward"
        destination_email = current.destination_emails[0] if current.destination_emails else None
        updated = await cf.update_alias_rule(
            rule_id,
            alias_email=current.alias_email or "",
            routing_mode=routing_mode,
            destination_email=destination_email,
            name=current.name,
            enabled=payload.enabled,
            priority=current.priority,
        )
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="alias.toggle",
            resource_type="mail_alias",
            resource_id=rule_id,
            status="failure",
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        _raise_cf_http_error(exc)

    await audit.record(
        actor=admin,
        action="alias.toggle",
        resource_type="mail_alias",
        resource_id=rule_id,
        status="success",
        before_state={"enabled": current.enabled, "alias_email": current.alias_email},
        after_state={"enabled": updated.enabled, "alias_email": updated.alias_email},
        ip_address=ip,
        user_agent=ua,
    )
    return updated


@router.delete("/{rule_id}", status_code=status.HTTP_200_OK)
async def delete_alias(
    rule_id: str,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> dict[str, str]:
    ip, ua = client_meta(request)
    before: dict | None = None
    try:
        existing = await cf.get_rule(rule_id)
        before = existing.model_dump(exclude={"raw_matchers", "raw_actions"})
        await cf.delete_rule(rule_id)
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="alias.delete",
            resource_type="mail_alias",
            resource_id=rule_id,
            status="failure",
            before_state=before,
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        _raise_cf_http_error(exc)

    await audit.record(
        actor=admin,
        action="alias.delete",
        resource_type="mail_alias",
        resource_id=rule_id,
        status="success",
        before_state=before,
        ip_address=ip,
        user_agent=ua,
    )
    return {"status": "deleted", "id": rule_id}


@router.post("/{rule_id}/migrate-to-mailbox", response_model=MigrateAliasResponse)
async def migrate_alias_to_mailbox(
    rule_id: str,
    payload: MigrateAliasRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    mailboxes: Annotated[MailboxService, Depends(get_mailbox_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MigrateAliasResponse:
    """Migra um alias do Modelo 1 (forward) para o Modelo 2 (Worker + Caixa Postal Supabase/R2)."""
    ip, ua = client_meta(request)
    try:
        current = await cf.get_rule(rule_id)
    except CloudflareAPIError as exc:
        _raise_cf_http_error(exc)

    alias_email = current.alias_email or ""
    local_part = current.local_part or alias_email.split("@", 1)[0]
    if not local_part:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_ALIAS", "message": "Não foi possível determinar local_part do alias."},
        )

    worker_name = settings.inbound_worker_name
    hybrid_target = payload.hybrid_forward_to
    if not hybrid_target and payload.keep_previous_as_hybrid and current.routing_mode == "forward":
        hybrid_target = current.destination_emails[0] if current.destination_emails else None

    try:
        updated_rule = await cf.update_alias_rule(
            rule_id,
            alias_email=alias_email,
            routing_mode="worker",
            destination_email=worker_name,
            name=current.name or f"GADAP Mailbox (M2): {alias_email}",
            enabled=True,
            priority=current.priority,
        )
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="alias.migrate_to_mailbox",
            resource_type="mail_alias",
            resource_id=rule_id,
            status="failure",
            before_state=current.model_dump(exclude={"raw_matchers", "raw_actions"}),
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        _raise_cf_http_error(exc)

    existing_mb = await mailboxes.get_mailbox_by_address(alias_email)
    if existing_mb:
        mailbox = existing_mb
    else:
        mailbox = await mailboxes.create_mailbox(
            MailboxCreateRequest(
                local_part=local_part,
                display_name=payload.display_name or current.name or local_part.title(),
                hybrid_forward_to=hybrid_target,
            ),
            admin,
        )

    await audit.record(
        actor=admin,
        action="alias.migrate_to_mailbox",
        resource_type="mail_alias",
        resource_id=rule_id,
        status="success",
        before_state=current.model_dump(exclude={"raw_matchers", "raw_actions"}),
        after_state={
            "alias": updated_rule.model_dump(exclude={"raw_matchers", "raw_actions"}),
            "mailbox_id": mailbox.id,
            "worker_name": worker_name,
            "hybrid_forward_to": mailbox.hybrid_forward_to,
        },
        ip_address=ip,
        user_agent=ua,
    )
    return MigrateAliasResponse(
        alias_id=rule_id,
        alias_email=alias_email,
        routing_mode=updated_rule.routing_mode,
        worker_name=worker_name,
        mailbox=mailbox,
    )

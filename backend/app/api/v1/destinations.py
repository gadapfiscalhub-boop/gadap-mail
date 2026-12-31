from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import client_meta, get_audit_service, get_cf_client, require_admin_aal2, require_auditor_aal2
from app.clients.cloudflare import CloudflareAPIError, EmailRoutingProvider
from app.core.security import AuthenticatedAdmin
from app.schemas.email_routing import DestinationAddressResponse, DestinationCreateRequest
from app.services.audit_service import AuditService

router = APIRouter(prefix="/destinations", tags=["Destinos Verificados"])


@router.get("", response_model=list[DestinationAddressResponse])
async def list_destinations(
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
) -> list[DestinationAddressResponse]:
    try:
        return await cf.list_destination_addresses()
    except CloudflareAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "CLOUDFLARE_API_ERROR", "message": exc.message, "errors": exc.cf_errors},
        ) from exc


@router.post("", response_model=DestinationAddressResponse, status_code=status.HTTP_201_CREATED)
async def create_destination(
    payload: DestinationCreateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> DestinationAddressResponse:
    ip, ua = client_meta(request)
    try:
        created = await cf.create_destination_address(payload.email)
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="destination.create",
            resource_type="destination_address",
            resource_id=payload.email,
            status="failure",
            after_state={"email": payload.email},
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
        action="destination.create",
        resource_type="destination_address",
        resource_id=created.id,
        status="success",
        after_state=created.model_dump(),
        ip_address=ip,
        user_agent=ua,
    )
    return created


@router.delete("/{address_id}", status_code=status.HTTP_200_OK)
async def delete_destination(
    address_id: str,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    cf: Annotated[EmailRoutingProvider, Depends(get_cf_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> dict[str, str]:
    ip, ua = client_meta(request)
    before: dict | None = None
    try:
        existing = await cf.get_destination_address(address_id)
        before = existing.model_dump()
        await cf.delete_destination_address(address_id)
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="destination.delete",
            resource_type="destination_address",
            resource_id=address_id,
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
        action="destination.delete",
        resource_type="destination_address",
        resource_id=address_id,
        status="success",
        before_state=before,
        ip_address=ip,
        user_agent=ua,
    )
    return {"status": "deleted", "id": address_id}

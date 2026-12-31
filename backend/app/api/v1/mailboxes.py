from __future__ import annotations

import html as html_lib
import time
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response

from app.api.deps import (
    client_meta,
    get_app_settings,
    get_audit_service,
    get_mailbox_service,
    get_sending_client,
    require_admin_aal2,
    require_auditor_aal2,
)
from app.clients.cloudflare import CloudflareAPIError
from app.clients.cloudflare_sending import EmailSendingProvider
from app.core.config import Settings
from app.core.hmac_auth import sign_hmac_sha256
from app.core.security import AuthenticatedAdmin
from app.schemas.mailbox import (
    MailboxCreateRequest,
    MailboxMemberRequest,
    MailboxMemberResponse,
    MailboxResponse,
    MailboxUpdateRequest,
    MailFolder,
    ReplyThreadRequest,
    SendEmailRequest,
    SendEmailResultResponse,
    ThreadDetailResponse,
    ThreadSummaryResponse,
    ThreadUpdateRequest,
)
from app.services.audit_service import AuditService
from app.services.mailbox_service import MailboxService

router = APIRouter(tags=["Caixas Postais & Webmail"])


def _plain_to_html(text: str) -> str:
    escaped = html_lib.escape(text).replace("\n", "<br>")
    return f"<div>{escaped}</div>"


# ---- Mailboxes CRUD ----
@router.get("/mailboxes", response_model=list[MailboxResponse])
async def list_mailboxes(
    admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
) -> list[MailboxResponse]:
    return await service.list_mailboxes(admin)


@router.post("/mailboxes", response_model=MailboxResponse, status_code=status.HTTP_201_CREATED)
async def create_mailbox(
    payload: MailboxCreateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> MailboxResponse:
    ip, ua = client_meta(request)
    try:
        created = await service.create_mailbox(payload, admin)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "MAILBOX_EXISTS", "message": str(exc)},
        ) from exc

    await audit.record(
        actor=admin,
        action="mailbox.create",
        resource_type="mailbox",
        resource_id=created.id,
        status="success",
        after_state=created.model_dump(),
        ip_address=ip,
        user_agent=ua,
    )
    return created


@router.patch("/mailboxes/{mailbox_id}", response_model=MailboxResponse)
async def update_mailbox(
    mailbox_id: str,
    payload: MailboxUpdateRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> MailboxResponse:
    ip, ua = client_meta(request)
    before = await service.get_mailbox(mailbox_id)
    if not before:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Caixa postal não encontrada."})
    updated = await service.update_mailbox(mailbox_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Caixa postal não encontrada."})
    await audit.record(
        actor=admin,
        action="mailbox.update",
        resource_type="mailbox",
        resource_id=mailbox_id,
        status="success",
        before_state=before.model_dump(),
        after_state=updated.model_dump(),
        ip_address=ip,
        user_agent=ua,
    )
    return updated


# ---- Members ----
@router.get("/mailboxes/{mailbox_id}/members", response_model=list[MailboxMemberResponse])
async def list_mailbox_members(
    mailbox_id: str,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
) -> list[MailboxMemberResponse]:
    return await service.list_members(mailbox_id)


@router.post("/mailboxes/{mailbox_id}/members", response_model=MailboxMemberResponse, status_code=status.HTTP_201_CREATED)
async def add_mailbox_member(
    mailbox_id: str,
    payload: MailboxMemberRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> MailboxMemberResponse:
    ip, ua = client_meta(request)
    member = await service.add_member(mailbox_id, payload)
    await audit.record(
        actor=admin,
        action="mailbox.member_upsert",
        resource_type="mailbox",
        resource_id=mailbox_id,
        status="success",
        after_state=member.model_dump(),
        ip_address=ip,
        user_agent=ua,
    )
    return member


@router.delete("/mailboxes/{mailbox_id}/members/{user_id}")
async def remove_mailbox_member(
    mailbox_id: str,
    user_id: str,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> dict[str, str]:
    ip, ua = client_meta(request)
    await service.remove_member(mailbox_id, user_id)
    await audit.record(
        actor=admin,
        action="mailbox.member_remove",
        resource_type="mailbox",
        resource_id=mailbox_id,
        status="success",
        before_state={"user_id": user_id},
        ip_address=ip,
        user_agent=ua,
    )
    return {"status": "deleted", "mailbox_id": mailbox_id, "user_id": user_id}


# ---- Threads & Messages ----
@router.get("/mailboxes/{mailbox_id}/threads", response_model=list[ThreadSummaryResponse])
async def list_threads(
    mailbox_id: str,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    folder: MailFolder = Query(default="inbox"),
    search: str | None = Query(default=None, max_length=200),
) -> list[ThreadSummaryResponse]:
    return await service.list_threads(mailbox_id, folder=folder, search=search)


@router.get("/threads/{thread_id}", response_model=ThreadDetailResponse)
async def get_thread(
    thread_id: str,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
) -> ThreadDetailResponse:
    detail = await service.get_thread_detail(thread_id)
    if not detail:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Thread não encontrada."})
    return detail


@router.patch("/threads/{thread_id}", response_model=ThreadSummaryResponse)
async def update_thread(
    thread_id: str,
    payload: ThreadUpdateRequest,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
) -> ThreadSummaryResponse:
    updated = await service.update_thread(thread_id, payload)
    if not updated:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Thread não encontrada."})
    return updated


@router.post("/messages/send", response_model=SendEmailResultResponse, status_code=status.HTTP_201_CREATED)
async def send_message(
    payload: SendEmailRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> SendEmailResultResponse:
    ip, ua = client_meta(request)
    mailbox = await service.get_mailbox(payload.mailbox_id)
    if not mailbox:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Caixa postal não encontrada."})

    html_body = payload.html or _plain_to_html(payload.text)
    message_id = f"<{uuid.uuid4()}@{settings.gadap_domain.lower()}>"
    try:
        result = await sending.send_email(
            from_address=mailbox.address,
            from_name=mailbox.display_name,
            to=payload.to,
            cc=payload.cc or None,
            bcc=payload.bcc or None,
            subject=payload.subject,
            text=payload.text,
            html=html_body,
            reply_to=mailbox.address,
            headers={"Message-ID": message_id},
        )
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="message.send",
            resource_type="mail_message",
            resource_id=mailbox.address,
            status="failure",
            after_state={"to": payload.to, "subject": payload.subject},
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "EMAIL_SENDING_ERROR", "message": exc.message},
        ) from exc

    delivery_status = "bounced" if result.permanent_bounces and not result.delivered else ("queued" if result.queued and not result.delivered else "delivered")
    thread_id, msg_db_id = await service.record_outbound_message(
        mailbox=mailbox,
        to=payload.to,
        cc=payload.cc,
        bcc=payload.bcc,
        subject=payload.subject,
        text=payload.text,
        html=html_body,
        message_id=message_id,
        delivery_status=delivery_status,
    )
    await audit.record(
        actor=admin,
        action="message.send",
        resource_type="mail_message",
        resource_id=msg_db_id,
        status="success",
        after_state={"from": mailbox.address, "to": payload.to, "subject": payload.subject, "status": delivery_status},
        ip_address=ip,
        user_agent=ua,
    )
    return SendEmailResultResponse(
        delivered=result.delivered,
        queued=result.queued,
        permanent_bounces=result.permanent_bounces,
        thread_id=thread_id,
        message_db_id=msg_db_id,
    )


@router.post("/threads/{thread_id}/reply", response_model=SendEmailResultResponse, status_code=status.HTTP_201_CREATED)
async def reply_to_thread(
    thread_id: str,
    payload: ReplyThreadRequest,
    request: Request,
    admin: Annotated[AuthenticatedAdmin, Depends(require_admin_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    sending: Annotated[EmailSendingProvider, Depends(get_sending_client)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> SendEmailResultResponse:
    ip, ua = client_meta(request)
    detail = await service.get_thread_detail(thread_id)
    if not detail or not detail.messages:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Thread não encontrada."})

    mailbox = await service.get_mailbox(detail.thread.mailbox_id)
    if not mailbox:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Caixa postal não encontrada."})

    last_msg = detail.messages[-1]
    recipient = last_msg.from_address if last_msg.direction == "inbound" else (last_msg.to_addresses[0] if last_msg.to_addresses else "")
    if not recipient:
        raise HTTPException(status_code=422, detail={"code": "NO_RECIPIENT", "message": "Destinatário de resposta não identificado."})

    subject = detail.thread.subject
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    refs = list({m.message_id for m in detail.messages if m.message_id})
    headers: dict[str, str] = {}
    new_message_id = f"<{uuid.uuid4()}@{settings.gadap_domain.lower()}>"
    headers["Message-ID"] = new_message_id
    if last_msg.message_id:
        headers["In-Reply-To"] = last_msg.message_id
        headers["References"] = " ".join(refs)

    html_body = payload.html or _plain_to_html(payload.text)
    try:
        result = await sending.send_email(
            from_address=mailbox.address,
            from_name=mailbox.display_name,
            to=[recipient],
            cc=payload.cc or None,
            subject=subject,
            text=payload.text,
            html=html_body,
            reply_to=mailbox.address,
            headers=headers,
        )
    except CloudflareAPIError as exc:
        await audit.record(
            actor=admin,
            action="thread.reply",
            resource_type="mail_thread",
            resource_id=thread_id,
            status="failure",
            error_message=exc.message,
            ip_address=ip,
            user_agent=ua,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": "EMAIL_SENDING_ERROR", "message": exc.message},
        ) from exc

    delivery_status = "bounced" if result.permanent_bounces and not result.delivered else ("queued" if result.queued and not result.delivered else "delivered")
    _, msg_db_id = await service.record_outbound_message(
        mailbox=mailbox,
        to=[recipient],
        cc=payload.cc,
        bcc=[],
        subject=subject,
        text=payload.text,
        html=html_body,
        message_id=new_message_id,
        delivery_status=delivery_status,
        thread_id=thread_id,
        in_reply_to=last_msg.message_id,
        references_ids=refs,
    )
    await audit.record(
        actor=admin,
        action="thread.reply",
        resource_type="mail_thread",
        resource_id=thread_id,
        status="success",
        after_state={"to": [recipient], "subject": subject, "status": delivery_status},
        ip_address=ip,
        user_agent=ua,
    )
    return SendEmailResultResponse(
        delivered=result.delivered,
        queued=result.queued,
        permanent_bounces=result.permanent_bounces,
        thread_id=thread_id,
        message_db_id=msg_db_id,
    )


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(
    attachment_id: str,
    _admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
    service: Annotated[MailboxService, Depends(get_mailbox_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Response:
    att = await service.get_attachment(attachment_id)
    if not att:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Anexo não encontrado."})

    worker_url = settings.worker_internal_url.rstrip("/")
    secret = settings.inbound_worker_hmac_secret.get_secret_value().strip()
    if not worker_url or not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "WORKER_PROXY_NOT_CONFIGURED",
                "message": "Configure WORKER_INTERNAL_URL e INBOUND_WORKER_HMAC_SECRET para download de anexos R2.",
            },
        )

    ts = str(int(time.time()))
    sig = sign_hmac_sha256(secret, ts, att.r2_key)
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            upstream = await client.get(
                f"{worker_url}/internal/attachments",
                params={"key": att.r2_key},
                headers={"X-GADAP-Timestamp": ts, "X-GADAP-Signature": sig},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail={"code": "WORKER_UNREACHABLE", "message": str(exc)}) from exc

    if upstream.status_code != 200:
        raise HTTPException(status_code=upstream.status_code, detail={"code": "R2_FETCH_FAILED", "message": "Falha ao ler anexo do R2."})

    return Response(
        content=upstream.content,
        media_type=att.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{att.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )

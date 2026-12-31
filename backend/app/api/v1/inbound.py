from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import get_app_settings, get_mailbox_service
from app.core.config import Settings
from app.core.hmac_auth import verify_hmac_sha256
from app.schemas.mailbox import InboundIngestPayload, InboundIngestResponse
from app.services.mailbox_service import MailboxService

router = APIRouter(prefix="/internal", tags=["Inbound Worker (HMAC)"])


@router.post("/inbound-ingest", response_model=InboundIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_inbound_email(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    mailboxes: Annotated[MailboxService, Depends(get_mailbox_service)],
) -> InboundIngestResponse:
    raw_body = await request.body()
    ok, reason = verify_hmac_sha256(
        secret=settings.inbound_worker_hmac_secret.get_secret_value().strip(),
        timestamp_header=request.headers.get("X-GADAP-Timestamp"),
        signature_header=request.headers.get("X-GADAP-Signature"),
        raw_body=raw_body,
        max_skew_seconds=settings.inbound_hmac_max_skew_seconds,
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_WORKER_SIGNATURE", "message": reason},
        )

    try:
        payload = InboundIngestPayload.model_validate_json(raw_body)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_INBOUND_PAYLOAD", "message": str(exc)},
        ) from exc

    return await mailboxes.ingest_inbound(payload)

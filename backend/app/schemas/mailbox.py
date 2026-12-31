from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCAL_PART_REGEX = re.compile(r"^[a-z0-9._+-]{1,64}$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

MailboxMemberRole = Literal["owner", "member", "readonly"]
MailFolder = Literal["inbox", "sent", "archive", "trash", "spam"]


def _normalize_email(value: str) -> str:
    cleaned = value.strip().lower()
    if not EMAIL_REGEX.match(cleaned):
        raise ValueError(f"Endereço de e-mail inválido: {value}")
    return cleaned


class MailboxCreateRequest(BaseModel):
    local_part: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=120)
    quota_mb: int = Field(default=1024, ge=50, le=102400)
    hybrid_forward_to: str | None = None
    alias_id: str | None = None

    @field_validator("local_part")
    @classmethod
    def validate_local_part(cls, value: str) -> str:
        norm = value.strip().lower()
        if not LOCAL_PART_REGEX.match(norm):
            raise ValueError("local_part inválido.")
        return norm

    @field_validator("hybrid_forward_to")
    @classmethod
    def validate_hybrid(cls, value: str | None) -> str | None:
        if not value or not value.strip():
            return None
        return _normalize_email(value)


class MailboxUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    quota_mb: int | None = Field(default=None, ge=50, le=102400)
    hybrid_forward_to: str | None = None
    is_active: bool | None = None

    @field_validator("hybrid_forward_to")
    @classmethod
    def validate_hybrid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            return ""
        return _normalize_email(value)


class MailboxResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    alias_id: str | None = None
    local_part: str
    address: str
    display_name: str
    quota_mb: int = 1024
    hybrid_forward_to: str | None = None
    is_active: bool = True
    unread_count: int = 0
    created_at: str | None = None


class MailboxMemberRequest(BaseModel):
    user_id: str = Field(..., min_length=1)
    member_role: MailboxMemberRole = "member"


class MailboxMemberResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mailbox_id: str
    user_id: str
    member_role: MailboxMemberRole
    created_at: str | None = None


class MigrateAliasRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    hybrid_forward_to: str | None = None
    keep_previous_as_hybrid: bool = True


class MigrateAliasResponse(BaseModel):
    alias_id: str
    alias_email: str
    routing_mode: str
    worker_name: str
    mailbox: MailboxResponse


class InboundAttachmentPayload(BaseModel):
    r2_key: str = Field(..., min_length=1, max_length=512)
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str = Field(default="application/octet-stream", max_length=255)
    size_bytes: int = Field(default=0, ge=0)
    sha256: str = Field(..., min_length=16, max_length=128)


class InboundIngestPayload(BaseModel):
    envelope_from: str
    envelope_to: str
    message_id: str = Field(..., min_length=1, max_length=512)
    in_reply_to: str | None = None
    references_ids: list[str] = Field(default_factory=list)
    from_name: str | None = None
    to_addresses: list[str] = Field(default_factory=list)
    cc_addresses: list[str] = Field(default_factory=list)
    reply_to: str | None = None
    subject: str = "(Sem assunto)"
    body_text: str = ""
    body_html: str = ""
    raw_size_bytes: int = Field(default=0, ge=0)
    received_at: str | None = None
    auth_results: dict[str, Any] = Field(default_factory=dict)
    attachments: list[InboundAttachmentPayload] = Field(default_factory=list)
    cf_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("envelope_from", "envelope_to")
    @classmethod
    def validate_envelope(cls, value: str) -> str:
        return _normalize_email(value)


class InboundIngestResponse(BaseModel):
    status: Literal["ingested", "duplicate"]
    mailbox_id: str
    thread_id: str
    message_db_id: str
    hybrid_forward_to: str | None = None


class AttachmentResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    message_id: str
    mailbox_id: str
    r2_key: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str


class MessageResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    thread_id: str
    mailbox_id: str
    direction: Literal["inbound", "outbound"]
    from_address: str
    from_name: str | None = None
    to_addresses: list[str] = Field(default_factory=list)
    cc_addresses: list[str] = Field(default_factory=list)
    subject: str
    message_id: str
    in_reply_to: str | None = None
    body_text: str = ""
    body_html_sanitized: str = ""
    is_read: bool = False
    delivery_status: str = "received"
    auth_results: dict[str, Any] = Field(default_factory=dict)
    attachments: list[AttachmentResponse] = Field(default_factory=list)
    sent_or_received_at: str


class ThreadSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    mailbox_id: str
    subject: str
    snippet: str = ""
    folder: MailFolder = "inbox"
    unread_count: int = 0
    message_count: int = 1
    last_message_at: str


class ThreadDetailResponse(BaseModel):
    thread: ThreadSummaryResponse
    messages: list[MessageResponse]


class ThreadUpdateRequest(BaseModel):
    folder: MailFolder | None = None
    is_read: bool | None = None


class SendEmailRequest(BaseModel):
    mailbox_id: str
    to: list[str] = Field(..., min_length=1)
    cc: list[str] = Field(default_factory=list)
    bcc: list[str] = Field(default_factory=list)
    subject: str = Field(..., min_length=1, max_length=500)
    text: str = Field(..., min_length=1)
    html: str | None = None

    @field_validator("to", "cc", "bcc")
    @classmethod
    def validate_recipients(cls, values: list[str]) -> list[str]:
        return [_normalize_email(v) for v in values]


class ReplyThreadRequest(BaseModel):
    text: str = Field(..., min_length=1)
    html: str | None = None
    cc: list[str] = Field(default_factory=list)

    @field_validator("cc")
    @classmethod
    def validate_cc(cls, values: list[str]) -> list[str]:
        return [_normalize_email(v) for v in values]


class SendEmailResultResponse(BaseModel):
    delivered: list[str] = Field(default_factory=list)
    queued: list[str] = Field(default_factory=list)
    permanent_bounces: list[str] = Field(default_factory=list)
    thread_id: str | None = None
    message_db_id: str | None = None


class SuppressionEntry(BaseModel):
    id: str
    email: str
    reason: str = "manual"
    created_at: str | None = None
    expires_at: str | None = None


class SuppressionCreateRequest(BaseModel):
    email: str
    expires_at: str | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return _normalize_email(value)


class DeliverabilitySummaryResponse(BaseModel):
    domain: str
    zone_id: str
    provider: str = "resend"
    daily_quota: int | None = None
    monthly_quota: int | None = None
    quota_unit: str = "day"
    suppressions_count: int = 0
    dkim_status: Literal["healthy", "warning", "critical"] = "critical"
    dkim_records: list[str] = Field(default_factory=list)
    sending_configured: bool = False
    error_message: str | None = None

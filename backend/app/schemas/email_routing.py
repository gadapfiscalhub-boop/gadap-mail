from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCAL_PART_REGEX = re.compile(r"^[a-z0-9._+-]{1,64}$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

RoutingMode = Literal["forward", "drop", "worker", "mailbox"]
AuditOverallStatus = Literal["healthy", "warning", "critical"]


def _validate_email(value: str) -> str:
    normalized = value.strip().lower()
    if not EMAIL_REGEX.match(normalized):
        raise ValueError("Endereço de e-mail inválido.")
    return normalized


class AliasCreateRequest(BaseModel):
    local_part: str = Field(..., min_length=1, max_length=64, examples=["contato"])
    destination_email: str | None = Field(default=None, examples=["admin@gmail.com"])
    routing_mode: Literal["forward", "drop", "worker"] = "forward"
    name: str | None = Field(default=None, max_length=256)
    enabled: bool = True
    priority: int = Field(default=0, ge=0, le=9999)

    @field_validator("local_part")
    @classmethod
    def normalize_local_part(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not LOCAL_PART_REGEX.match(normalized):
            raise ValueError(
                "local_part inválido: use apenas letras minúsculas, números, '.', '_', '+' ou '-' (1-64 caracteres)."
            )
        return normalized

    @field_validator("destination_email")
    @classmethod
    def normalize_destination(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _validate_email(value)


class AliasUpdateRequest(BaseModel):
    local_part: str | None = Field(default=None, min_length=1, max_length=64)
    destination_email: str | None = None
    routing_mode: Literal["forward", "drop", "worker"] | None = None
    name: str | None = Field(default=None, max_length=256)
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=9999)

    @field_validator("local_part")
    @classmethod
    def normalize_local_part(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not LOCAL_PART_REGEX.match(normalized):
            raise ValueError("local_part inválido.")
        return normalized

    @field_validator("destination_email")
    @classmethod
    def normalize_destination(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _validate_email(value)


class AliasToggleRequest(BaseModel):
    enabled: bool


class AliasRuleResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tag: str | None = None
    name: str | None = None
    alias_email: str | None = None
    local_part: str | None = None
    routing_mode: RoutingMode = "forward"
    destination_emails: list[str] = Field(default_factory=list)
    enabled: bool = True
    priority: int = 0
    raw_matchers: list[dict[str, Any]] = Field(default_factory=list)
    raw_actions: list[dict[str, Any]] = Field(default_factory=list)


class DestinationCreateRequest(BaseModel):
    email: str = Field(..., examples=["destino@gmail.com"])

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return _validate_email(value)


class DestinationAddressResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    tag: str | None = None
    email: str
    verified: str | None = None
    is_verified: bool = False
    created: str | None = None
    modified: str | None = None


class CatchAllRuleResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    tag: str | None = None
    name: str | None = None
    enabled: bool = True
    action_type: Literal["drop", "forward", "worker", "unknown"] = "unknown"
    action_values: list[str] = Field(default_factory=list)
    is_drop_enforced: bool = False
    raw_matchers: list[dict[str, Any]] = Field(default_factory=list)
    raw_actions: list[dict[str, Any]] = Field(default_factory=list)


class CatchAllUpdateRequest(BaseModel):
    enabled: bool = True
    name: str = Field(default="GADAP Catch-All Policy", max_length=256)
    action_type: Literal["drop", "forward"] = "drop"
    destination_email: str | None = None

    @field_validator("destination_email")
    @classmethod
    def normalize_destination(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _validate_email(value)


class DnsRecordSummary(BaseModel):
    id: str | None = None
    type: str
    name: str
    content: str
    priority: int | None = None
    proxied: bool | None = None
    ttl: int | None = None


class DnsCheckItem(BaseModel):
    key: Literal["email_routing_enabled", "mx_records", "spf_record", "dmarc_record", "dkim_record"]
    title: str
    status: AuditOverallStatus
    score: int = Field(ge=0, le=20)
    max_score: int = 20
    summary: str
    records_found: list[str] = Field(default_factory=list)
    recommendation: str | None = None


class DnsAuditReport(BaseModel):
    domain: str
    zone_id: str
    overall_status: AuditOverallStatus
    score: int = Field(ge=0, le=100)
    audited_at: datetime
    checks: list[DnsCheckItem]
    all_relevant_records: list[DnsRecordSummary] = Field(default_factory=list)


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    actor_user_id: str | None = None
    actor_email: str | None = None
    actor_aal: str = "aal2"
    action: str
    resource_type: str
    resource_id: str | None = None
    request_id: str | None = None
    status: Literal["success", "failure"]
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    error_message: str | None = None
    created_at: str


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    storage_mode: Literal["supabase", "memory_fallback"]


class DashboardSummaryResponse(BaseModel):
    domain: str
    zone_id: str
    architecture_phase: str = "phase-2-model-1-to-2"
    aliases_total: int
    aliases_enabled: int
    aliases_worker_mode: int = 0
    mailboxes_total: int = 0
    unread_threads_total: int = 0
    destinations_total: int
    destinations_verified: int
    destinations_pending: int
    catch_all_is_drop: bool
    catch_all_action: str
    dns_overall_status: AuditOverallStatus
    dns_score: int
    email_routing_enabled: bool
    audit_storage_mode: Literal["supabase", "memory_fallback"]

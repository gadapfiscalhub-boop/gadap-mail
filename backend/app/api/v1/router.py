from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    aliases,
    audit_logs,
    catch_all,
    dashboard,
    deliverability,
    destinations,
    dns_audit,
    inbound,
    mailboxes,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(dashboard.router)
api_router.include_router(aliases.router)
api_router.include_router(destinations.router)
api_router.include_router(catch_all.router)
api_router.include_router(dns_audit.router)
api_router.include_router(audit_logs.router)
# Fase 2 (Modelo 1 -> Modelo 2)
api_router.include_router(inbound.router)
api_router.include_router(mailboxes.router)
api_router.include_router(deliverability.router)

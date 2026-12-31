from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.clients.cloudflare import CloudflareEmailRoutingClient, EmailRoutingProvider
from app.clients.cloudflare_sending import CloudflareEmailSendingClient, EmailSendingProvider
from app.clients.resend_sending import ResendEmailSendingClient
from app.clients.supabase_admin import SupabaseAdminClient
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedAdmin, SupabaseJWTVerifier
from app.services.audit_service import AuditService
from app.services.mailbox_service import MailboxService

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if isinstance(settings, Settings) else get_settings()


def get_jwt_verifier(request: Request) -> SupabaseJWTVerifier:
    verifier = getattr(request.app.state, "jwt_verifier", None)
    if verifier is None:
        verifier = SupabaseJWTVerifier(get_app_settings(request))
        request.app.state.jwt_verifier = verifier
    return verifier


def get_cf_client(request: Request) -> EmailRoutingProvider:
    client = getattr(request.app.state, "cf_client", None)
    if client is None:
        client = CloudflareEmailRoutingClient(get_app_settings(request))
        request.app.state.cf_client = client
    return client


def get_audit_service(request: Request) -> AuditService:
    service = getattr(request.app.state, "audit_service", None)
    if service is None:
        settings = get_app_settings(request)
        service = AuditService(SupabaseAdminClient(settings))
        request.app.state.audit_service = service
    return service


def build_sending_client(settings: Settings) -> EmailSendingProvider:
    if settings.email_sending_provider == "cloudflare":
        return CloudflareEmailSendingClient(settings)
    return ResendEmailSendingClient(settings)


def get_sending_client(request: Request) -> EmailSendingProvider:
    client = getattr(request.app.state, "sending_client", None)
    if client is None:
        client = build_sending_client(get_app_settings(request))
        request.app.state.sending_client = client
    return client


def get_mailbox_service(request: Request) -> MailboxService:
    service = getattr(request.app.state, "mailbox_service", None)
    if service is None:
        settings = get_app_settings(request)
        service = MailboxService(SupabaseAdminClient(settings), domain=settings.gadap_domain)
        request.app.state.mailbox_service = service
    return service


async def require_auditor_aal2(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    verifier: Annotated[SupabaseJWTVerifier, Depends(get_jwt_verifier)],
) -> AuthenticatedAdmin:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "AUTH_REQUIRED", "message": "Token Bearer ausente."},
        )
    return verifier.verify_and_extract_admin(credentials.credentials)


async def require_admin_aal2(
    admin: Annotated[AuthenticatedAdmin, Depends(require_auditor_aal2)],
) -> AuthenticatedAdmin:
    if admin.role not in ("super_admin", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INSUFFICIENT_ROLE",
                "message": "Ação restrita a super_admin ou admin.",
            },
        )
    return admin


def client_meta(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    return ip, ua

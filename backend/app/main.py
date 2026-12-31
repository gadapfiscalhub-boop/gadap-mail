from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.clients.cloudflare import CloudflareEmailRoutingClient
from app.clients.cloudflare_sending import CloudflareEmailSendingClient
from app.clients.resend_sending import ResendEmailSendingClient
from app.clients.supabase_admin import SupabaseAdminClient
from app.core.config import Settings, get_settings
from app.core.logging import RequestIDMiddleware, configure_logging
from app.core.security import SupabaseJWTVerifier
from app.services.audit_service import AuditService
from app.services.mailbox_service import MailboxService


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()
    configure_logging(active_settings.active_secret_values())

    app = FastAPI(
        title="GADAP Mail API",
        version="0.1.0",
        description=(
            "API administrativa da Fase 1 (Modelo 1 -> Modelo 2) para gestão de "
            "aliases, destinos verificados, política catch-all drop e auditoria DNS "
            "do domínio @gadap.com.br via Cloudflare Email Routing API v4."
        ),
    )

    app.state.settings = active_settings
    app.state.jwt_verifier = SupabaseJWTVerifier(active_settings)
    app.state.cf_client = CloudflareEmailRoutingClient(active_settings)
    if active_settings.email_sending_provider == "cloudflare":
        app.state.sending_client = CloudflareEmailSendingClient(active_settings)
    else:
        app.state.sending_client = ResendEmailSendingClient(active_settings)
    supabase_admin = SupabaseAdminClient(active_settings)
    app.state.audit_service = AuditService(supabase_admin)
    app.state.mailbox_service = MailboxService(supabase_admin, domain=active_settings.gadap_domain)

    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.get("/health", tags=["Health"])
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "service": "gadap-mail-backend",
            "domain": active_settings.gadap_domain,
            "zone_id": active_settings.cloudflare_zone_id,
            "architecture_phase": "phase-2-model-1-to-2",
            "email_sending_provider": active_settings.email_sending_provider,
            "resend_configured": active_settings.is_resend_configured,
            "cloudflare_configured": active_settings.is_cloudflare_configured,
            "supabase_configured": active_settings.is_supabase_configured,
        }

    app.include_router(api_router)
    return app


app = create_app()

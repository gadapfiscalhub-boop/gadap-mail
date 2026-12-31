from __future__ import annotations

import logging
import re
import uuid
from contextvars import ContextVar
from typing import Iterable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")

_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")


def redact_text(value: str, extra_secrets: Iterable[str] = ()) -> str:
    """Mascara tokens Bearer, JWTs e segredos ativos conhecidos."""
    redacted = _BEARER_PATTERN.sub(r"\1[REDACTED]", value)
    redacted = _JWT_PATTERN.sub("[REDACTED_JWT]", redacted)
    for secret in extra_secrets:
        if secret and len(secret) >= 8 and secret in redacted:
            redacted = redacted.replace(secret, "[REDACTED]")
    return redacted


class SecretRedactionFilter(logging.Filter):
    """Filtro de logging que impede vazamento de segredos e tokens em logs."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = tuple(s for s in secrets if s and len(s) >= 8)

    def update_secrets(self, secrets: Iterable[str]) -> None:
        self._secrets = tuple(s for s in secrets if s and len(s) >= 8)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg, self._secrets)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v, self._secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(v, self._secrets) if isinstance(v, str) else v
                    for v in record.args
                )
        record.request_id = request_id_ctx.get() or "-"
        return True


def configure_logging(secrets: Iterable[str] = ()) -> None:
    """Configura formato estruturado simples com redação de segredos."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | req=%(request_id)s | %(name)s | %(message)s")
        )
        root.addHandler(handler)
    root.setLevel(logging.INFO)

    redaction_filter = SecretRedactionFilter(secrets)
    for handler in root.handlers:
        # Evita duplicar filtros em chamadas repetidas
        handler.filters = [f for f in handler.filters if not isinstance(f, SecretRedactionFilter)]
        handler.addFilter(redaction_filter)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Propaga ou gera X-Request-ID para correlação ponta a ponta em audit_logs."""

    async def dispatch(self, request: Request, call_next) -> Response:
        incoming_id = request.headers.get(REQUEST_ID_HEADER, "").strip()
        req_id = incoming_id if 1 <= len(incoming_id) <= 128 else str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
            response.headers[REQUEST_ID_HEADER] = req_id
            return response
        finally:
            request_id_ctx.reset(token)

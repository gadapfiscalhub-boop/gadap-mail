from __future__ import annotations

import hashlib
import hmac
import time


def sign_hmac_sha256(secret: str, timestamp: str, payload: str | bytes) -> str:
    """Assina `${timestamp}.${payload}` com HMAC-SHA256 em hex lowercase."""
    payload_bytes = payload.encode("utf-8") if isinstance(payload, str) else payload
    message = f"{timestamp}.".encode("utf-8") + payload_bytes
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_hmac_sha256(
    *,
    secret: str,
    timestamp_header: str | None,
    signature_header: str | None,
    raw_body: bytes,
    max_skew_seconds: int = 300,
) -> tuple[bool, str]:
    """Valida assinatura HMAC-SHA256 em tempo constante com proteção anti-replay."""
    if not secret:
        return False, "INBOUND_WORKER_HMAC_SECRET não configurado no backend."
    if not timestamp_header or not signature_header:
        return False, "Cabeçalhos X-GADAP-Timestamp e X-GADAP-Signature são obrigatórios."

    try:
        ts = int(timestamp_header.strip())
    except ValueError:
        return False, "X-GADAP-Timestamp inválido."

    now = int(time.time())
    if abs(now - ts) > max_skew_seconds:
        return False, "Assinatura HMAC expirada (fora da janela anti-replay)."

    expected = sign_hmac_sha256(secret, timestamp_header.strip(), raw_body)
    provided = signature_header.strip().lower()
    if not hmac.compare_digest(expected, provided):
        return False, "Assinatura HMAC inválida."

    return True, "ok"

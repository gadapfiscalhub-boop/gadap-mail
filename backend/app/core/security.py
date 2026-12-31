from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient

from app.core.config import Settings

AdminRole = Literal["super_admin", "admin", "auditor"]
ALLOWED_ADMIN_ROLES: frozenset[str] = frozenset({"super_admin", "admin", "auditor"})
ASYMMETRIC_ALGS: tuple[str, ...] = ("ES256", "RS256")


@dataclass(frozen=True, slots=True)
class AuthenticatedAdmin:
    """Identidade administrativa verificada via JWT Supabase + MFA aal2."""

    user_id: str
    email: str | None
    aal: str
    role: AdminRole
    session_id: str | None = None


class SupabaseJWTVerifier:
    """Valida JWTs do Supabase via JWKS (ES256/RS256) e impõe MFA aal2 + app_metadata.gadap_role."""

    def __init__(
        self,
        settings: Settings,
        jwk_client: Any | None = None,
    ) -> None:
        self._settings = settings
        self._jwk_client = jwk_client

    def _get_jwk_client(self) -> Any:
        if self._jwk_client is not None:
            return self._jwk_client
        jwks_url = self._settings.supabase_jwks_url
        if not jwks_url:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "SUPABASE_AUTH_NOT_CONFIGURED",
                    "message": "SUPABASE_URL não está configurado no backend.",
                },
            )
        self._jwk_client = PyJWKClient(jwks_url, lifespan=300)
        return self._jwk_client

    def decode_token(self, token: str) -> dict[str, Any]:
        """Verifica assinatura, expiração, issuer e audience do JWT."""
        try:
            unverified_header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "INVALID_TOKEN", "message": "Token JWT malformado."},
            ) from exc

        alg = str(unverified_header.get("alg", ""))
        issuer = self._settings.supabase_issuer or None
        audience = self._settings.supabase_jwt_audience

        decode_options = {
            "verify_signature": True,
            "verify_exp": True,
            "verify_aud": bool(audience),
            "verify_iss": bool(issuer),
        }

        try:
            if alg in ASYMMETRIC_ALGS:
                signing_key = self._get_jwk_client().get_signing_key_from_jwt(token)
                return jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=[alg],
                    audience=audience,
                    issuer=issuer,
                    options=decode_options,
                )

            if alg == "HS256":
                hs_secret = self._settings.supabase_jwt_secret.get_secret_value().strip()
                if not hs_secret:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={
                            "code": "UNSUPPORTED_ALGORITHM",
                            "message": "Token HS256 rejeitado: SUPABASE_JWT_SECRET não configurado.",
                        },
                    )
                return jwt.decode(
                    token,
                    hs_secret,
                    algorithms=["HS256"],
                    audience=audience,
                    issuer=issuer,
                    options=decode_options,
                )

            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "code": "UNSUPPORTED_ALGORITHM",
                    "message": f"Algoritmo JWT não suportado: {alg or 'ausente'}.",
                },
            )
        except HTTPException:
            raise
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "TOKEN_EXPIRED", "message": "Sessão expirada. Faça login novamente."},
            ) from exc
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "INVALID_TOKEN", "message": "Falha ao validar token JWT."},
            ) from exc

    def verify_and_extract_admin(self, token: str) -> AuthenticatedAdmin:
        """Executa validação completa de token, MFA aal2 e papel em app_metadata."""
        claims = self.decode_token(token)

        user_id = claims.get("sub")
        if not user_id or not isinstance(user_id, str):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "INVALID_SUBJECT", "message": "Claim 'sub' ausente no token."},
            )

        aal = str(claims.get("aal", ""))
        if aal != "aal2":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "MFA_AAL2_REQUIRED",
                    "message": "Autenticação multifator (MFA AAL2) obrigatória.",
                },
            )

        # REGRA CRÍTICA: ler papel EXCLUSIVAMENTE de app_metadata (NUNCA user_metadata).
        app_metadata = claims.get("app_metadata")
        role = app_metadata.get("gadap_role") if isinstance(app_metadata, dict) else None
        if not isinstance(role, str) or role not in ALLOWED_ADMIN_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "ADMIN_ROLE_REQUIRED",
                    "message": "Permissão administrativa ausente em app_metadata.gadap_role.",
                },
            )

        email = claims.get("email") if isinstance(claims.get("email"), str) else None
        session_id = claims.get("session_id") if isinstance(claims.get("session_id"), str) else None

        return AuthenticatedAdmin(
            user_id=user_id,
            email=email,
            aal=aal,
            role=role,  # type: ignore[arg-type]
            session_id=session_id,
        )

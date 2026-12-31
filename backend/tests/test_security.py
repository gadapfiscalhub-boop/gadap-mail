from __future__ import annotations

import httpx

from app.core.config import Settings
from tests.conftest import build_test_app, make_es256_token


def _simple_cf_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/email/routing/rules"):
            return httpx.Response(
                200,
                json={"success": True, "errors": [], "messages": [], "result": [], "result_info": {"total_pages": 1}},
            )
        if request.url.path.endswith("/email/routing/rules/catch_all"):
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "errors": [],
                    "messages": [],
                    "result": {
                        "id": "ca-1",
                        "enabled": True,
                        "name": "Drop all",
                        "matchers": [{"type": "all"}],
                        "actions": [{"type": "drop"}],
                    },
                },
            )
        return httpx.Response(404, json={"success": False, "errors": [{"message": "not found"}]})

    return httpx.MockTransport(handler)


def test_missing_token_returns_401(test_settings: Settings, es256_keypair) -> None:
    _, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    resp = client.get("/api/v1/aliases")
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "AUTH_REQUIRED"


def test_expired_token_returns_401(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    token = make_es256_token(priv, exp_offset_seconds=-60)
    resp = client.get("/api/v1/aliases", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "TOKEN_EXPIRED"


def test_aal1_token_returns_403_mfa_required(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    token = make_es256_token(priv, aal="aal1", app_role="super_admin")
    resp = client.get("/api/v1/aliases", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "MFA_AAL2_REQUIRED"


def test_user_metadata_spoofing_rejected(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    # Usuário tenta forjar papel em user_metadata sem ter em app_metadata
    token = make_es256_token(priv, aal="aal2", app_role=None, user_role="super_admin")
    resp = client.get("/api/v1/aliases", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "ADMIN_ROLE_REQUIRED"


def test_auditor_cannot_mutate(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    token = make_es256_token(priv, aal="aal2", app_role="auditor")
    resp_get = client.get("/api/v1/aliases", headers={"Authorization": f"Bearer {token}"})
    assert resp_get.status_code == 200

    resp_post = client.post(
        "/api/v1/catch-all/enforce-drop",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp_post.status_code == 403
    assert resp_post.json()["detail"]["code"] == "INSUFFICIENT_ROLE"


def test_admin_aal2_allowed(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _simple_cf_transport())
    token = make_es256_token(priv, aal="aal2", app_role="admin")
    resp = client.get("/api/v1/aliases", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == []

from __future__ import annotations

import json

import httpx

from app.core.config import Settings
from tests.conftest import build_test_app, make_es256_token


def _mock_cf_full_state() -> httpx.MockTransport:
    rules: dict[str, dict] = {
        "r-1": {
            "id": "r-1",
            "name": "Contato",
            "enabled": True,
            "priority": 0,
            "matchers": [{"type": "literal", "field": "to", "value": "contato@gadap.com.br"}],
            "actions": [{"type": "forward", "value": ["admin@gmail.com"]}],
        }
    }
    destinations: dict[str, dict] = {
        "d-1": {
            "id": "d-1",
            "email": "admin@gmail.com",
            "verified": "2026-12-01T10:00:00Z",
        }
    }
    catch_all: dict = {
        "id": "ca-1",
        "name": "Catch-All",
        "enabled": True,
        "matchers": [{"type": "all"}],
        "actions": [{"type": "forward", "value": ["admin@gmail.com"]}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method

        if path.endswith("/email/routing") and method == "GET":
            return httpx.Response(200, json={"success": True, "result": {"enabled": True, "status": "ready"}})
        if path.endswith("/email/routing/dns") and method == "GET":
            return httpx.Response(200, json={"success": True, "result": []})
        if path.endswith("/dns_records") and method == "GET":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result_info": {"total_pages": 1},
                    "result": [
                        {"id": "1", "type": "MX", "name": "gadap.com.br", "content": "route1.mx.cloudflare.net", "priority": 10},
                        {"id": "2", "type": "MX", "name": "gadap.com.br", "content": "route2.mx.cloudflare.net", "priority": 20},
                        {"id": "3", "type": "MX", "name": "gadap.com.br", "content": "route3.mx.cloudflare.net", "priority": 30},
                        {"id": "4", "type": "TXT", "name": "gadap.com.br", "content": "v=spf1 include:_spf.mx.cloudflare.net ~all"},
                        {"id": "5", "type": "TXT", "name": "_dmarc.gadap.com.br", "content": "v=DMARC1; p=quarantine; rua=mailto:postmaster@gadap.com.br"},
                        {"id": "6", "type": "TXT", "name": "cf2024-1._domainkey.gadap.com.br", "content": "v=DKIM1; k=rsa; p=ABC"},
                    ],
                },
            )
        if path.endswith("/email/routing/rules/catch_all"):
            if method == "GET":
                return httpx.Response(200, json={"success": True, "result": catch_all})
            if method == "PUT":
                body = json.loads(request.content.decode())
                catch_all.update(body)
                return httpx.Response(200, json={"success": True, "result": catch_all})
        if path.endswith("/email/routing/rules") and method == "GET":
            return httpx.Response(
                200, json={"success": True, "result_info": {"total_pages": 1}, "result": list(rules.values())}
            )
        if path.endswith("/email/routing/rules") and method == "POST":
            body = json.loads(request.content.decode())
            new_rule = {"id": "r-2", **body}
            rules["r-2"] = new_rule
            return httpx.Response(200, json={"success": True, "result": new_rule})
        if "/email/routing/rules/" in path:
            rid = path.rsplit("/", 1)[-1]
            if method == "GET":
                return httpx.Response(200, json={"success": True, "result": rules[rid]})
            if method == "PUT":
                body = json.loads(request.content.decode())
                rules[rid] = {"id": rid, **body}
                return httpx.Response(200, json={"success": True, "result": rules[rid]})
            if method == "DELETE":
                rules.pop(rid, None)
                return httpx.Response(200, json={"success": True, "result": {"id": rid}})
        if path.endswith("/email/routing/addresses") and method == "GET":
            return httpx.Response(
                200,
                json={"success": True, "result_info": {"total_pages": 1}, "result": list(destinations.values())},
            )
        if path.endswith("/email/routing/addresses") and method == "POST":
            body = json.loads(request.content.decode())
            new_d = {"id": "d-2", "email": body["email"], "verified": None}
            destinations["d-2"] = new_d
            return httpx.Response(200, json={"success": True, "result": new_d})

        return httpx.Response(404, json={"success": False, "errors": [{"message": f"unhandled {method} {path}"}]})

    return httpx.MockTransport(handler)


def test_health_endpoint_no_secrets(test_settings: Settings, es256_keypair) -> None:
    _, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _mock_cf_full_state())
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["domain"] == "gadap.com.br"
    assert body["zone_id"] == "ffef134c75fa1a719ad0eeefc047d937"
    assert "cloudflare_api_token" not in json.dumps(body)


def test_full_admin_workflow_records_audit_logs(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    client, _ = build_test_app(test_settings, pub, _mock_cf_full_state())
    token = make_es256_token(priv, aal="aal2", app_role="super_admin")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Dashboard summary
    dash = client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["aliases_total"] == 1
    assert dash.json()["catch_all_is_drop"] is False
    assert dash.json()["dns_score"] == 100

    # 2. Enforce catch-all drop
    ca = client.post("/api/v1/catch-all/enforce-drop", headers=headers)
    assert ca.status_code == 200
    assert ca.json()["is_drop_enforced"] is True

    # 3. Create + toggle + delete alias
    created = client.post(
        "/api/v1/aliases",
        headers=headers,
        json={"local_part": "juridico", "destination_email": "admin@gmail.com", "routing_mode": "forward"},
    )
    assert created.status_code == 201
    rid = created.json()["id"]
    assert created.json()["alias_email"] == "juridico@gadap.com.br"

    toggled = client.patch(f"/api/v1/aliases/{rid}/toggle", headers=headers, json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["enabled"] is False

    deleted = client.delete(f"/api/v1/aliases/{rid}", headers=headers)
    assert deleted.status_code == 200

    # 4. Run DNS audit
    audit_dns = client.get("/api/v1/dns-audit", headers=headers)
    assert audit_dns.status_code == 200
    assert audit_dns.json()["overall_status"] == "healthy"

    # 5. Verify audit logs recorded every mutation + dns.audit
    logs_resp = client.get("/api/v1/audit-logs?limit=20", headers=headers)
    assert logs_resp.status_code == 200
    actions = [item["action"] for item in logs_resp.json()["items"]]
    assert "catch_all.enforce_drop" in actions
    assert "alias.create" in actions
    assert "alias.toggle" in actions
    assert "alias.delete" in actions
    assert "dns.audit" in actions
    assert all(item["actor_aal"] == "aal2" for item in logs_resp.json()["items"])

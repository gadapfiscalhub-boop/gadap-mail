from __future__ import annotations

import json
import time

import httpx

from app.core.config import Settings
from app.core.hmac_auth import sign_hmac_sha256
from app.services.html_sanitizer import sanitize_email_html
from tests.conftest import build_test_app, make_es256_token


def _cf_and_sending_mocks():
    rules = {
        "r-1": {
            "id": "r-1",
            "name": "Contato",
            "enabled": True,
            "priority": 0,
            "matchers": [{"type": "literal", "field": "to", "value": "contato@gadap.com.br"}],
            "actions": [{"type": "forward", "value": ["admin@gmail.com"]}],
        }
    }
    suppressions: dict[str, dict] = {}
    sent_payloads: list[dict] = []

    def cf_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if path.endswith("/dns_records") and method == "GET":
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result_info": {"total_pages": 1},
                    "result": [
                        {"id": "dk1", "type": "CNAME", "name": "cf._domainkey.gadap.com.br", "content": "cf.dkim.cloudflare.net"},
                    ],
                },
            )
        if "/email/routing/rules/" in path:
            rid = path.rsplit("/", 1)[-1]
            if method == "GET":
                return httpx.Response(200, json={"success": True, "result": rules[rid]})
            if method == "PUT":
                body = json.loads(request.content.decode())
                rules[rid] = {"id": rid, **body}
                return httpx.Response(200, json={"success": True, "result": rules[rid]})
        return httpx.Response(200, json={"success": True, "result": [], "result_info": {"total_pages": 1}})

    def sending_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        if path.endswith("/email/sending/send") and method == "POST":
            body = json.loads(request.content.decode())
            sent_payloads.append(body)
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {"delivered": body["to"], "queued": [], "permanent_bounces": []},
                },
            )
        if path.endswith("/email/sending/limits") and method == "GET":
            return httpx.Response(
                200,
                json={"success": True, "result": {"quota": {"value": 5000, "unit": "day"}}},
            )
        if path.endswith("/email/sending/suppression"):
            if method == "GET":
                return httpx.Response(200, json={"success": True, "result": list(suppressions.values())})
            if method == "POST":
                body = json.loads(request.content.decode())
                sup = {"id": "sup-1", "email": body["email"], "reason": "manual"}
                suppressions["sup-1"] = sup
                return httpx.Response(200, json={"success": True, "result": sup})
        if "/email/sending/suppression/" in path and method == "DELETE":
            sid = path.rsplit("/", 1)[-1]
            suppressions.pop(sid, None)
            return httpx.Response(200, json={"success": True, "result": {"id": sid}})
        return httpx.Response(404, json={"success": False, "errors": [{"message": "unhandled"}]})

    return httpx.MockTransport(cf_handler), httpx.MockTransport(sending_handler), sent_payloads


def test_html_sanitizer_blocks_xss() -> None:
    dirty = (
        '<p>Olá!</p>'
        '<script>alert("xss")</script>'
        '<iframe src="https://evil.com"></iframe>'
        '<a href="javascript:alert(1)" onclick="steal()">Bad</a> '
        '<a href="https://gadap.com.br" onmouseover="x()">Good</a>'
    )
    clean = sanitize_email_html(dirty)
    assert "<script" not in clean.lower()
    assert "alert(" not in clean
    assert "<iframe" not in clean.lower()
    assert "javascript:" not in clean.lower()
    assert "onclick" not in clean.lower()
    assert "onmouseover" not in clean.lower()
    assert 'href="https://gadap.com.br"' in clean
    assert 'rel="noopener noreferrer nofollow"' in clean


def test_inbound_hmac_idempotency_threading_and_reply(test_settings: Settings, es256_keypair) -> None:
    priv, pub = es256_keypair
    cf_mock, sending_mock, sent_payloads = _cf_and_sending_mocks()
    client, _ = build_test_app(test_settings, pub, cf_mock, sending_mock)
    secret = test_settings.inbound_worker_hmac_secret.get_secret_value()
    admin_headers = {"Authorization": f"Bearer {make_es256_token(priv, aal='aal2', app_role='super_admin')}"}

    # 1. Migrar alias M1 -> M2
    mig = client.post("/api/v1/aliases/r-1/migrate-to-mailbox", headers=admin_headers, json={})
    assert mig.status_code == 200
    assert mig.json()["routing_mode"] == "worker"
    assert mig.json()["mailbox"]["hybrid_forward_to"] == "admin@gmail.com"
    mailbox_id = mig.json()["mailbox"]["id"]

    # 2. HMAC inválido e replay expirado -> 401
    payload = {
        "envelope_from": "cliente@externo.com.br",
        "envelope_to": "contato@gadap.com.br",
        "message_id": "<ext-1@externo.com.br>",
        "subject": "Orçamento Anual",
        "body_text": "Precisamos de orçamento.",
        "body_html": "<p>Precisamos</p><script>alert(1)</script>",
        "auth_results": {"spf": "pass", "dkim": "pass", "dmarc": "pass"},
        "attachments": [
            {
                "r2_key": "mailboxes/contato@gadap.com.br/2026/12/a/doc.pdf",
                "filename": "doc.pdf",
                "content_type": "application/pdf",
                "size_bytes": 1234,
                "sha256": "a" * 64,
            }
        ],
    }
    raw_body = json.dumps(payload).encode("utf-8")

    bad_resp = client.post(
        "/api/v1/internal/inbound-ingest",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-GADAP-Timestamp": str(int(time.time())), "X-GADAP-Signature": "deadbeef"},
    )
    assert bad_resp.status_code == 401

    old_ts = str(int(time.time()) - 999)
    replay_resp = client.post(
        "/api/v1/internal/inbound-ingest",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-GADAP-Timestamp": old_ts,
            "X-GADAP-Signature": sign_hmac_sha256(secret, old_ts, raw_body),
        },
    )
    assert replay_resp.status_code == 401

    # 3. HMAC válido -> 201 ingested + HTML sanitizado + hybrid_forward_to
    now_ts = str(int(time.time()))
    ok_resp = client.post(
        "/api/v1/internal/inbound-ingest",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-GADAP-Timestamp": now_ts,
            "X-GADAP-Signature": sign_hmac_sha256(secret, now_ts, raw_body),
        },
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["status"] == "ingested"
    assert ok_resp.json()["hybrid_forward_to"] == "admin@gmail.com"
    thread_id = ok_resp.json()["thread_id"]

    # 4. Idempotência: reenviar mesmo message_id -> duplicate
    dup_resp = client.post(
        "/api/v1/internal/inbound-ingest",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-GADAP-Timestamp": now_ts,
            "X-GADAP-Signature": sign_hmac_sha256(secret, now_ts, raw_body),
        },
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["status"] == "duplicate"
    assert dup_resp.json()["thread_id"] == thread_id

    # 5. Segunda mensagem na mesma thread (In-Reply-To)
    payload_2 = {
        **payload,
        "message_id": "<ext-2@externo.com.br>",
        "in_reply_to": "<ext-1@externo.com.br>",
        "subject": "Re: Orçamento Anual",
        "body_text": "Alguma novidade?",
        "attachments": [],
    }
    raw_body_2 = json.dumps(payload_2).encode("utf-8")
    ok_2 = client.post(
        "/api/v1/internal/inbound-ingest",
        content=raw_body_2,
        headers={
            "Content-Type": "application/json",
            "X-GADAP-Timestamp": now_ts,
            "X-GADAP-Signature": sign_hmac_sha256(secret, now_ts, raw_body_2),
        },
    )
    assert ok_2.status_code == 201
    assert ok_2.json()["thread_id"] == thread_id

    # 6. Ler thread e conferir sanitização anti-XSS
    detail = client.get(f"/api/v1/threads/{thread_id}", headers=admin_headers)
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2
    assert "<script" not in detail.json()["messages"][0]["body_html_sanitized"].lower()
    assert len(detail.json()["messages"][0]["attachments"]) == 1

    # 7. Responder na thread via Cloudflare Email Sending REST API
    reply = client.post(
        f"/api/v1/threads/{thread_id}/reply",
        headers=admin_headers,
        json={"text": "Segue retorno da equipe GADAP."},
    )
    assert reply.status_code == 201
    assert reply.json()["delivered"] == ["cliente@externo.com.br"]
    assert sent_payloads[0]["from"]["address"] == "contato@gadap.com.br"
    assert sent_payloads[0]["reply_to"] == "contato@gadap.com.br"
    assert sent_payloads[0]["headers"]["In-Reply-To"] == "<ext-2@externo.com.br>"

    # 8. Verificar entregabilidade (quota + supressões)
    deliv = client.get("/api/v1/deliverability/summary", headers=admin_headers)
    assert deliv.status_code == 200
    assert deliv.json()["daily_quota"] == 5000
    assert deliv.json()["dkim_status"] == "healthy"

    sup_create = client.post(
        "/api/v1/deliverability/suppressions",
        headers=admin_headers,
        json={"email": "bounce@exemplo.com"},
    )
    assert sup_create.status_code == 201
    sup_id = sup_create.json()["id"]
    sup_list = client.get("/api/v1/deliverability/suppressions", headers=admin_headers)
    assert len(sup_list.json()) == 1
    sup_del = client.delete(f"/api/v1/deliverability/suppressions/{sup_id}", headers=admin_headers)
    assert sup_del.status_code == 200

    # 9. Verificar audit_logs
    logs = client.get("/api/v1/audit-logs?limit=20", headers=admin_headers).json()["items"]
    actions = {l["action"] for l in logs}
    assert "alias.migrate_to_mailbox" in actions
    assert "thread.reply" in actions
    assert "suppression.create" in actions
    assert "suppression.delete" in actions

    # 10. Mailbox list inclui contador
    mb_list = client.get("/api/v1/mailboxes", headers=admin_headers)
    assert mb_list.status_code == 200
    assert mb_list.json()[0]["id"] == mailbox_id

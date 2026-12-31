from __future__ import annotations

from app.services.dns_audit import evaluate_dns_audit

DOMAIN = "gadap.com.br"
ZONE_ID = "ffef134c75fa1a719ad0eeefc047d937"

HEALTHY_RECORDS = [
    {"id": "1", "type": "MX", "name": DOMAIN, "content": "route1.mx.cloudflare.net", "priority": 10},
    {"id": "2", "type": "MX", "name": DOMAIN, "content": "route2.mx.cloudflare.net", "priority": 20},
    {"id": "3", "type": "MX", "name": DOMAIN, "content": "route3.mx.cloudflare.net", "priority": 30},
    {"id": "4", "type": "TXT", "name": DOMAIN, "content": '"v=spf1 include:_spf.mx.cloudflare.net ~all"'},
    {
        "id": "5",
        "type": "TXT",
        "name": f"_dmarc.{DOMAIN}",
        "content": '"v=DMARC1; p=quarantine; rua=mailto:postmaster@gadap.com.br"',
    },
    {
        "id": "6",
        "type": "TXT",
        "name": f"cf2024-1._domainkey.{DOMAIN}",
        "content": '"v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A"',
    },
]


def test_dns_audit_healthy_100() -> None:
    report = evaluate_dns_audit(
        domain=DOMAIN,
        zone_id=ZONE_ID,
        routing_settings={"enabled": True, "status": "ready"},
        routing_dns=[],
        dns_records=HEALTHY_RECORDS,
    )
    assert report.overall_status == "healthy"
    assert report.score == 100
    assert all(c.status == "healthy" for c in report.checks)


def test_dns_audit_duplicate_spf_is_critical() -> None:
    records = list(HEALTHY_RECORDS) + [
        {"id": "6", "type": "TXT", "name": DOMAIN, "content": "v=spf1 include:outro.exemplo.com ~all"}
    ]
    report = evaluate_dns_audit(
        domain=DOMAIN,
        zone_id=ZONE_ID,
        routing_settings={"enabled": True, "status": "ready"},
        routing_dns=[],
        dns_records=records,
    )
    spf_check = next(c for c in report.checks if c.key == "spf_record")
    assert spf_check.status == "critical"
    assert report.overall_status == "critical"


def test_dns_audit_conflicting_mx_warning() -> None:
    records = list(HEALTHY_RECORDS) + [
        {"id": "7", "type": "MX", "name": DOMAIN, "content": "aspmx.l.google.com", "priority": 5}
    ]
    report = evaluate_dns_audit(
        domain=DOMAIN,
        zone_id=ZONE_ID,
        routing_settings={"enabled": True, "status": "ready"},
        routing_dns=[],
        dns_records=records,
    )
    mx_check = next(c for c in report.checks if c.key == "mx_records")
    assert mx_check.status == "warning"
    assert report.overall_status == "warning"


def test_dns_audit_dmarc_p_none_warning() -> None:
    records = [r for r in HEALTHY_RECORDS if r["name"] != f"_dmarc.{DOMAIN}"] + [
        {"id": "8", "type": "TXT", "name": f"_dmarc.{DOMAIN}", "content": "v=DMARC1; p=none"}
    ]
    report = evaluate_dns_audit(
        domain=DOMAIN,
        zone_id=ZONE_ID,
        routing_settings={"enabled": True, "status": "ready"},
        routing_dns=[],
        dns_records=records,
    )
    dmarc_check = next(c for c in report.checks if c.key == "dmarc_record")
    assert dmarc_check.status == "warning"
    assert dmarc_check.score == 10


def test_dns_audit_missing_dmarc_critical() -> None:
    records = [r for r in HEALTHY_RECORDS if r["name"] != f"_dmarc.{DOMAIN}"]
    report = evaluate_dns_audit(
        domain=DOMAIN,
        zone_id=ZONE_ID,
        routing_settings={"enabled": True, "status": "ready"},
        routing_dns=[],
        dns_records=records,
    )
    dmarc_check = next(c for c in report.checks if c.key == "dmarc_record")
    assert dmarc_check.status == "critical"
    assert dmarc_check.score == 0
    assert report.overall_status == "critical"

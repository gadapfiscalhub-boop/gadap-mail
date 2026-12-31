from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.schemas.email_routing import (
    AuditOverallStatus,
    DnsAuditReport,
    DnsCheckItem,
    DnsRecordSummary,
)

DEFAULT_CF_MX_HOSTS = frozenset(
    {
        "route1.mx.cloudflare.net",
        "route2.mx.cloudflare.net",
        "route3.mx.cloudflare.net",
    }
)
CF_SPF_INCLUDE = "include:_spf.mx.cloudflare.net"
_DMARC_POLICY_RE = re.compile(r"\bp\s*=\s*(none|quarantine|reject)\b", re.IGNORECASE)
_DMARC_RUA_RE = re.compile(r"\brua\s*=", re.IGNORECASE)


def _strip_quotes(txt_content: str) -> str:
    return txt_content.strip().strip('"').replace('" "', "").strip()


def evaluate_dns_audit(
    *,
    domain: str,
    zone_id: str,
    routing_settings: dict[str, Any],
    routing_dns: list[dict[str, Any]],
    dns_records: list[dict[str, Any]],
) -> DnsAuditReport:
    """Avalia saúde DNS (Email Routing, MX, SPF, DMARC e DKIM) — 5 pilares × 20 pts = 100."""
    norm_domain = domain.strip().lower().rstrip(".")
    dmarc_host = f"_dmarc.{norm_domain}"
    dkim_suffix = f"._domainkey.{norm_domain}"

    checks: list[DnsCheckItem] = []

    # 1. Email Routing habilitado (20 pts)
    er_enabled = bool(routing_settings.get("enabled", False))
    er_status = str(routing_settings.get("status", "")).lower()
    if er_enabled and er_status in ("ready", ""):
        checks.append(
            DnsCheckItem(
                key="email_routing_enabled",
                title="Cloudflare Email Routing",
                status="healthy",
                score=20,
                summary="Email Routing está ativo e pronto na zona.",
                records_found=[f"enabled={er_enabled}", f"status={er_status or 'unknown'}"],
            )
        )
    elif er_enabled:
        checks.append(
            DnsCheckItem(
                key="email_routing_enabled",
                title="Cloudflare Email Routing",
                status="warning",
                score=10,
                summary=f"Email Routing ativo, mas com status '{er_status}'.",
                records_found=[f"enabled={er_enabled}", f"status={er_status}"],
                recommendation="Verifique no painel Cloudflare se há conflitos ou registros DNS pendentes.",
            )
        )
    else:
        checks.append(
            DnsCheckItem(
                key="email_routing_enabled",
                title="Cloudflare Email Routing",
                status="critical",
                score=0,
                summary="Cloudflare Email Routing está desabilitado para o domínio.",
                records_found=[f"enabled={er_enabled}", f"status={er_status or 'disabled'}"],
                recommendation="Habilite o Email Routing na zona gadap.com.br via painel Cloudflare ou `cf email-routing enable`.",
            )
        )

    expected_mx: set[str] = set()
    for item in routing_dns:
        if str(item.get("type", "")).upper() == "MX" and item.get("content"):
            expected_mx.add(str(item["content"]).strip().lower().rstrip("."))
    if not expected_mx:
        expected_mx = set(DEFAULT_CF_MX_HOSTS)

    relevant_records: list[DnsRecordSummary] = []
    mx_found: list[str] = []
    spf_found: list[str] = []
    dmarc_found: list[str] = []
    dkim_found: list[str] = []

    for rec in dns_records:
        r_type = str(rec.get("type", "")).upper()
        r_name = str(rec.get("name", "")).strip().lower().rstrip(".")
        r_content = _strip_quotes(str(rec.get("content", "")))

        is_root = r_name == norm_domain
        is_dmarc = r_name == dmarc_host
        is_dkim = r_name.endswith(dkim_suffix) and r_type in ("TXT", "CNAME")
        is_resend_cname = (
            r_type == "CNAME" and r_name in (f"send.{norm_domain}", f"rsend.{norm_domain}")
        )

        if r_type == "MX" and is_root:
            mx_host = r_content.lower().rstrip(".")
            mx_found.append(mx_host)
            relevant_records.append(
                DnsRecordSummary(
                    id=rec.get("id"),
                    type=r_type,
                    name=r_name,
                    content=r_content,
                    priority=rec.get("priority"),
                    proxied=rec.get("proxied"),
                    ttl=rec.get("ttl"),
                )
            )
        elif r_type == "TXT" and is_root and r_content.lower().startswith("v=spf1"):
            spf_found.append(r_content)
            relevant_records.append(
                DnsRecordSummary(
                    id=rec.get("id"),
                    type=r_type,
                    name=r_name,
                    content=r_content,
                    ttl=rec.get("ttl"),
                )
            )
        elif r_type == "TXT" and is_dmarc and r_content.lower().startswith("v=dmarc1"):
            dmarc_found.append(r_content)
            relevant_records.append(
                DnsRecordSummary(
                    id=rec.get("id"),
                    type=r_type,
                    name=r_name,
                    content=r_content,
                    ttl=rec.get("ttl"),
                )
            )
        elif is_dkim or is_resend_cname:
            dkim_found.append(f"{r_type} {r_name} -> {r_content}")
            relevant_records.append(
                DnsRecordSummary(
                    id=rec.get("id"),
                    type=r_type,
                    name=r_name,
                    content=r_content,
                    ttl=rec.get("ttl"),
                )
            )

    # 2. Registros MX (20 pts)
    mx_set = set(mx_found)
    missing_mx = sorted(expected_mx - mx_set)
    foreign_mx = sorted(mx_set - expected_mx)

    if not mx_found:
        checks.append(
            DnsCheckItem(
                key="mx_records",
                title="Registros MX",
                status="critical",
                score=0,
                summary="Nenhum registro MX encontrado na raiz do domínio.",
                records_found=[],
                recommendation=f"Adicione os registros MX da Cloudflare: {', '.join(sorted(expected_mx))}.",
            )
        )
    elif missing_mx and foreign_mx:
        checks.append(
            DnsCheckItem(
                key="mx_records",
                title="Registros MX",
                status="critical",
                score=4,
                summary="Registros MX conflitantes de terceiros detectados e MX da Cloudflare ausentes.",
                records_found=mx_found,
                recommendation=f"Remova MX conflitantes ({', '.join(foreign_mx)}) e configure {', '.join(missing_mx)}.",
            )
        )
    elif missing_mx:
        checks.append(
            DnsCheckItem(
                key="mx_records",
                title="Registros MX",
                status="warning",
                score=12,
                summary=f"Faltam {len(missing_mx)} registro(s) MX esperado(s) da Cloudflare.",
                records_found=mx_found,
                recommendation=f"Adicione os registros MX ausentes: {', '.join(missing_mx)}.",
            )
        )
    elif foreign_mx:
        checks.append(
            DnsCheckItem(
                key="mx_records",
                title="Registros MX",
                status="warning",
                score=12,
                summary="Todos os MX da Cloudflare estão presentes, mas há MX adicionais não reconhecidos.",
                records_found=mx_found,
                recommendation=f"Revise e remova MX redundantes/conflitantes: {', '.join(foreign_mx)}.",
            )
        )
    else:
        checks.append(
            DnsCheckItem(
                key="mx_records",
                title="Registros MX",
                status="healthy",
                score=20,
                summary="Todos os registros MX do Cloudflare Email Routing estão configurados corretamente.",
                records_found=sorted(mx_found),
            )
        )

    # 3. Registro SPF (20 pts) — RFC 7208
    if len(spf_found) == 0:
        checks.append(
            DnsCheckItem(
                key="spf_record",
                title="Registro SPF",
                status="critical",
                score=0,
                summary="Nenhum registro SPF (v=spf1) encontrado na raiz do domínio.",
                records_found=[],
                recommendation=f'Crie o TXT em {norm_domain}: "v=spf1 {CF_SPF_INCLUDE} ~all".',
            )
        )
    elif len(spf_found) > 1:
        checks.append(
            DnsCheckItem(
                key="spf_record",
                title="Registro SPF",
                status="critical",
                score=4,
                summary=f"Foram encontrados {len(spf_found)} registros SPF duplicados (viola RFC 7208 e gera permerror).",
                records_found=spf_found,
                recommendation="Unifique todos os mecanismos em um único registro TXT v=spf1.",
            )
        )
    else:
        spf = spf_found[0]
        spf_lower = spf.lower()
        has_cf_include = CF_SPF_INCLUDE in spf_lower
        has_strict_all = ("-all" in spf_lower) or ("~all" in spf_lower)
        has_permissive_all = ("+all" in spf_lower) or ("?all" in spf_lower)

        if has_cf_include and has_strict_all and not has_permissive_all:
            checks.append(
                DnsCheckItem(
                    key="spf_record",
                    title="Registro SPF",
                    status="healthy",
                    score=20,
                    summary="Registro SPF único, inclui Cloudflare Email Routing e possui qualificador seguro (~all/-all).",
                    records_found=spf_found,
                )
            )
        elif has_permissive_all:
            checks.append(
                DnsCheckItem(
                    key="spf_record",
                    title="Registro SPF",
                    status="warning",
                    score=8,
                    summary="Registro SPF encontrado, porém utiliza qualificador permissivo (?all ou +all).",
                    records_found=spf_found,
                    recommendation=f"Substitua por '~all' ou '-all' mantendo '{CF_SPF_INCLUDE}'.",
                )
            )
        else:
            checks.append(
                DnsCheckItem(
                    key="spf_record",
                    title="Registro SPF",
                    status="warning",
                    score=12,
                    summary="Registro SPF único encontrado, mas não inclui explicitamente a Cloudflare.",
                    records_found=spf_found,
                    recommendation=f"Adicione '{CF_SPF_INCLUDE}' ao seu registro SPF existente.",
                )
            )

    # 4. Registro DMARC (20 pts)
    if len(dmarc_found) == 0:
        checks.append(
            DnsCheckItem(
                key="dmarc_record",
                title="Registro DMARC",
                status="critical",
                score=0,
                summary=f"Nenhum registro DMARC encontrado em {dmarc_host}.",
                records_found=[],
                recommendation=f'Crie o TXT em {dmarc_host}: "v=DMARC1; p=quarantine; rua=mailto:postmaster@{norm_domain}; adkim=r; aspf=r; pct=100".',
            )
        )
    elif len(dmarc_found) > 1:
        checks.append(
            DnsCheckItem(
                key="dmarc_record",
                title="Registro DMARC",
                status="critical",
                score=4,
                summary=f"Foram encontrados {len(dmarc_found)} registros DMARC em {dmarc_host}.",
                records_found=dmarc_found,
                recommendation="Mantenha apenas um registro TXT v=DMARC1 em _dmarc.",
            )
        )
    else:
        dmarc = dmarc_found[0]
        policy_match = _DMARC_POLICY_RE.search(dmarc)
        policy = policy_match.group(1).lower() if policy_match else "missing"
        has_rua = bool(_DMARC_RUA_RE.search(dmarc))

        if policy in ("reject", "quarantine") and has_rua:
            checks.append(
                DnsCheckItem(
                    key="dmarc_record",
                    title="Registro DMARC",
                    status="healthy",
                    score=20,
                    summary=f"Política DMARC ativa (p={policy}) com relatório agregado (rua=) configurado.",
                    records_found=dmarc_found,
                )
            )
        elif policy in ("reject", "quarantine"):
            checks.append(
                DnsCheckItem(
                    key="dmarc_record",
                    title="Registro DMARC",
                    status="warning",
                    score=16,
                    summary=f"Política DMARC ativa (p={policy}), mas sem endereço de relatório agregado (rua=).",
                    records_found=dmarc_found,
                    recommendation=f"Adicione 'rua=mailto:postmaster@{norm_domain}' para monitorar falhas de autenticação.",
                )
            )
        elif policy == "none":
            checks.append(
                DnsCheckItem(
                    key="dmarc_record",
                    title="Registro DMARC",
                    status="warning",
                    score=10,
                    summary="DMARC configurado apenas em modo monitoramento (p=none).",
                    records_found=dmarc_found,
                    recommendation="Após validar relatórios agregados, evolua a política para p=quarantine ou p=reject.",
                )
            )
        else:
            checks.append(
                DnsCheckItem(
                    key="dmarc_record",
                    title="Registro DMARC",
                    status="critical",
                    score=4,
                    summary="Registro DMARC presente, mas sem diretiva válida p= (none/quarantine/reject).",
                    records_found=dmarc_found,
                    recommendation=f"Corrija o registro em {dmarc_host} incluindo p=quarantine ou p=reject.",
                )
            )

    # 5. Registro DKIM / Email Sending (20 pts — Fase 2)
    if dkim_found:
        checks.append(
            DnsCheckItem(
                key="dkim_record",
                title="DKIM (Email Sending)",
                status="healthy",
                score=20,
                summary=f"{len(dkim_found)} registro(s) DKIM encontrado(s) em *._domainkey.{norm_domain}.",
                records_found=dkim_found,
            )
        )
    else:
        checks.append(
            DnsCheckItem(
                key="dkim_record",
                title="DKIM (Email Sending)",
                status="warning",
                score=0,
                summary=f"Nenhum registro DKIM encontrado em *._domainkey.{norm_domain} (necessário para envio como @{norm_domain}).",
                records_found=[],
                recommendation=f"Configure o domínio {norm_domain} no Resend (ou Cloudflare Email Sending) e publique os registros DKIM/Return-Path em DNS Only.",
            )
        )

    total_score = sum(check.score for check in checks)
    if any(check.status == "critical" for check in checks):
        overall_status: AuditOverallStatus = "critical"
    elif any(check.status == "warning" for check in checks):
        overall_status = "warning"
    else:
        overall_status = "healthy"

    return DnsAuditReport(
        domain=norm_domain,
        zone_id=zone_id,
        overall_status=overall_status,
        score=total_score,
        audited_at=datetime.now(timezone.utc),
        checks=checks,
        all_relevant_records=relevant_records,
    )

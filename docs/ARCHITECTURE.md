# Arquitetura GADAP Mail — Modelo 1 → Modelo 2

Este documento descreve a arquitetura evolutiva do **GADAP Mail**, gestor institucional de e-mails para o domínio `@gadap.com.br` (zona Cloudflare `gadap.com.br`, Zone ID `ffef134c75fa1a719ad0eeefc047d937`).

---

## Visão Geral da Evolução

| Dimensão | Modelo 1 (Fase 1 — Atual) | Modelo 2 (Fase 2 — Evolução Planejada) |
| :--- | :--- | :--- |
| **Recebimento** | Cloudflare Email Routing API v4 (encaminhamento para destinos verificados e `catch-all: drop`) | Cloudflare Email Workers (`email()`) + roteamento híbrido (`forward`, `drop`, `worker`, `mailbox`) |
| **Envio** | Não armazenado (uso de clientes dos destinos verificados) | Cloudflare Email Sending / SMTP autenticado com DKIM dedicado |
| **Persistência** | Supabase Postgres: metadados de aliases, destinos, snapshots DNS e `audit_logs` imutável | Threads, mensagens e anexos (Supabase + Cloudflare R2) |
| **Autenticação** | Supabase Auth + MFA TOTP obrigatório (`aal2`) + `app_metadata.gadap_role` | Mesmo núcleo IAM + políticas granulares por caixa postal/departamento |
| **Interface** | Painel Administrativo Next.js (App Router) + Proxy BFF server-side | Painel Admin + Webmail institucional `@gadap.com.br` |

---

## Diagrama — Modelo 1 (Fase 1)

```text
[Admin Browser]
      │
      │ (HTTPS + Cookie SSR, sem tokens Cloudflare/service_role)
      ▼
[Next.js App Router + src/proxy.ts]
      │  • Verifica sessão + MFA aal2 em /admin/*
      │  • /api/backend/[...path] lê access_token server-side
      ▼
[FastAPI Backend (API / BFF)]
      │  • Valida JWT via JWKS (ES256/RS256) + aal == 'aal2'
      │  • Autoriza exclusivamente via app_metadata.gadap_role
      │  • Mascara segredos em logs (SecretRedactionFilter)
      │  • Injeta X-Request-ID em todas as operações
      ├────────────────────────────────────────┐
      ▼                                        ▼
[Cloudflare API v4]                    [Supabase Postgres]
  • /zones/{zone_id}/email/routing       • public.admin_users
  • /zones/{zone_id}/email/routing/rules • public.mail_aliases (routing_mode)
  • .../rules/catch_all (drop)           • public.destination_addresses
  • /zones/{zone_id}/dns_records         • public.dns_audit_snapshots
  • /accounts/{acct}/email/routing/...   • public.audit_logs (append-only)
```

---

## Contratos Preparados para o Modelo 2

Sem acoplar a Fase 1 a recursos ainda não implantados, dois pontos de extensão já foram definidos:

1. **Interface `EmailRoutingProvider` (`backend/app/clients/cloudflare.py`)**: abstrai listagem/criação/atualização/exclusão de regras, destinos, `catch-all` e DNS, permitindo encadear um provedor híbrido (Workers + R2) na Fase 2 sem alterar as rotas FastAPI.
2. **Schema `public.mail_aliases`**: a coluna `routing_mode` já suporta os valores `'forward'`, `'drop'`, `'worker'` e `'mailbox'`, além do campo extensível `metadata jsonb`.

---

## Diagrama — Modelo 2 (Fase 2 — Implementada)

```text
[E-mail Inbound -> @gadap.com.br]
      │
      ▼ (Cloudflare Email Routing: action = worker)
[Cloudflare Email Worker (workers/inbound-mail)]
      │  • Bufferiza message.raw 1x + parse MIME (postal-mime)
      │  • Salva anexos binários no R2 (gadap-mail-attachments)
      │  • Assina payload com HMAC-SHA256 + timestamp (anti-replay)
      ▼ POST /api/v1/internal/inbound-ingest
[FastAPI Backend]
      │  • Valida HMAC + janela anti-replay + idempotência (Message-ID)
      │  • Sanitiza HTML (allowlist estrita anti-XSS) e agrupa em threads
      │  • Persiste no Supabase (mailboxes, members, threads, messages, attachments)
      │  • Envia respostas/mensagens via Cloudflare Email Sending API v4
      ▼
[Next.js Frontend]
      • /admin/aliases        -> Migração guiada Forward (M1) -> Worker/Mailbox (M2)
      • /admin/mailboxes      -> Caixas postais, membros e forward híbrido
      • /admin/deliverability -> Quota diária, DKIM e supressões
      • /mail                 -> Webmail institucional (3 colunas, MFA aal2)
```

---

## Decisões de Segurança (Defense in Depth)

- **RLS Restritivo em 100% das tabelas expostas**: todas as tabelas em `public` possuem política `AS RESTRICTIVE` exigindo `auth.jwt() ->> 'aal' = 'aal2'`, combinada com validação de papel em `public.admin_users` e `app_metadata.gadap_role`.
- **`user_metadata` proibido para autorização**: tanto no Postgres (`private.is_gadap_admin`) quanto no FastAPI (`SupabaseJWTVerifier`).
- **Imutabilidade de Auditoria**: trigger `BEFORE UPDATE OR DELETE` em `public.audit_logs` bloqueia mutações mesmo para roles privilegiadas.
- **Catch-All Seguro**: operação dedicada `POST /api/v1/catch-all/enforce-drop` aplica `{ matchers: [{ type: "all" }], actions: [{ type: "drop" }], enabled: true }`.
- **Auditoria DNS Contínua**: verificação ponderada (0–100) de Email Routing habilitado, registros MX da Cloudflare, SPF único (RFC 7208) e política DMARC.

# Governança de Segredos — GADAP Mail

Este documento define as regras obrigatórias para criação, uso, armazenamento, rotação e auditoria de segredos no **GADAP Mail**.

---

## 1. Classificação de Variáveis

| Variável | Classificação | Onde pode residir | Exposta ao browser? |
| :--- | :--- | :--- | :--- |
| `GADAP_DOMAIN` | Pública | Raiz, Backend, Frontend | Sim (`NEXT_PUBLIC_GADAP_DOMAIN`) |
| `CLOUDFLARE_ZONE_ID` | Pública (ID de zona) | Raiz, Backend, Frontend | Sim (`NEXT_PUBLIC_CLOUDFLARE_ZONE_ID`) |
| `CLOUDFLARE_ACCOUNT_ID` | Interna | `backend/.env` | Não |
| `NEXT_PUBLIC_SUPABASE_URL` | Pública | `frontend/.env.local` | Sim |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Pública (protegida por RLS) | `frontend/.env.local` | Sim |
| `FASTAPI_INTERNAL_URL` | Interna (servidor) | `frontend/.env.local` (sem prefixo `NEXT_PUBLIC_`) | Não |
| `CLOUDFLARE_API_TOKEN` | **Crítica (Segredo)** | `backend/.env` / Secret Manager | **NUNCA** |
| `SUPABASE_SERVICE_ROLE_KEY` | **Crítica (Segredo)** | `backend/.env` / Secret Manager | **NUNCA** |
| `SUPABASE_JWT_SECRET` | **Crítica (Legado HS256)** | `backend/.env` / Secret Manager | **NUNCA** |
| `RESEND_API_KEY` | **Crítica (Envio Outbound)** | `backend/.env` / Secret Manager | **NUNCA** |

> **Cota compartilhada do Resend:** o plano gratuito (100 e-mails/dia e 3.000/mês) é por conta e soma todos os sistemas GADAP. O recebimento permanece no Cloudflare Email Routing (não ativar *Enable receiving* no Resend).

---

## 2. Escopos Mínimos do Cloudflare API Token

**Nunca utilize a Global API Key da Cloudflare.** Crie um **Scoped API Token** dedicado ao GADAP Mail com os escopos mínimos abaixo:

| Escopo | Recurso | Permissão | Finalidade |
| :--- | :--- | :--- | :--- |
| **Account** | `Email Routing Addresses` | `Edit` | Listar, criar e remover destinos verificados |
| **Zone** | `gadap.com.br` (`ffef134c75fa1a719ad0eeefc047d937`) → `Email Routing Rules` | `Edit` | Gerenciar aliases e regra `catch-all: drop` |
| **Zone** | `gadap.com.br` (`ffef134c75fa1a719ad0eeefc047d937`) → `DNS` | `Read` | Auditar registros MX, SPF, DMARC e DKIM (somente leitura) |

### Escopos Adicionais para a Fase 2 (Modelo 2)

| Escopo | Recurso | Permissão | Finalidade |
| :--- | :--- | :--- | :--- |
| **Account** | `Workers Scripts` | `Edit` | Deploy e gestão do Worker `gadap-inbound-mail` via `cf` CLI |
| **Account** | `Workers R2 Storage` | `Edit` | Criar e gerenciar o bucket `gadap-mail-attachments` |
| **Account** | `Email Sending` | `Edit` | Enviar e-mails transacionais/respostas, consultar quota e supressões |
| **Zone** | `gadap.com.br` → `Analytics` | `Read` | Consultar métricas de entregabilidade (`emailSendingAdaptiveGroups`) |

### Segredo Compartilhado Worker ↔ FastAPI (HMAC-SHA256)

- **`INBOUND_WORKER_HMAC_SECRET`**: segredo exclusivo de servidor (nunca presente em `frontend/src/`).
  - No Worker: envie via `cf deploy --secrets-file <arquivo-ignorado>` (ou `npx wrangler secret put INBOUND_WORKER_HMAC_SECRET --name gadap-inbound-mail`).
  - No FastAPI: configure em `backend/.env`.
  - Todas as chamadas `POST /api/v1/internal/inbound-ingest` e `GET /internal/attachments` exigem `X-GADAP-Timestamp` + `X-GADAP-Signature` (HMAC-SHA256) com janela anti-replay (`INBOUND_HMAC_MAX_SKEW_SECONDS=300`).

### Cloudflare CLI (`cf` v1.4.0)

- Desenvolvimento / build / dry-run: `cf dev`, `cf build`, `cf deploy --dry-run` (sempre usando `cloudflare.config.ts`).
- Login local interativo: `cf auth login` / `cf auth whoami`.
- CI / automação: utilize `CLOUDFLARE_API_TOKEN` com os escopos mínimos acima.

> **Recomendação:** restrinja o token por IP de egress do servidor FastAPI (`Client IP Address Filtering`) e defina data de expiração (TTL máximo de 90 dias).

---

## 3. Regras de Autorização Supabase

1. **Chave `service_role`**: usada exclusivamente no backend FastAPI para persistir `public.audit_logs` e `public.dns_audit_snapshots`. Jamais importe ou referencie `SUPABASE_SERVICE_ROLE_KEY` dentro de `frontend/src/`.
2. **Autorização baseada em `app_metadata`**: o papel administrativo (`super_admin`, `admin`, `auditor`) deve residir exclusivamente em `raw_app_meta_data` / `app_metadata.gadap_role` e ser espelhado em `public.admin_users`. **Jamais use `user_metadata`**, pois o próprio usuário pode editá-lo.
3. **MFA Obrigatório (`aal2`)**: tanto o RLS (política `AS RESTRICTIVE`) quanto o FastAPI exigem `aal = 'aal2'` no JWT.

---

## 4. Redação Automática em Logs

O backend registra `SecretRedactionFilter` (`backend/app/core/logging.py`), que mascara automaticamente:
- Cabeçalhos `Authorization: Bearer ...`
- Tokens JWT (`eyJ...`)
- Valores exatos de `CLOUDFLARE_API_TOKEN`, `SUPABASE_SERVICE_ROLE_KEY` e `SUPABASE_JWT_SECRET` carregados no ambiente.

---

## 5. Rotação e Resposta a Incidentes

- **Frequência de rotação**: trimestral (90 dias) para `CLOUDFLARE_API_TOKEN` e imediatamente em caso de suspeita de vazamento ou desligamento de administrador.
- **Revogação rápida**:
  1. Revogue o token no painel Cloudflare (`My Profile → API Tokens`).
  2. Emita novo token com os escopos mínimos da seção 2.
  3. Atualize o cofre de segredos e reinicie o serviço FastAPI.
  4. Revise `public.audit_logs` filtrando pelo período suspeito.

---

## 6. Checklist Pré-Deploy

- [ ] Executar `powershell -ExecutionPolicy Bypass -File scripts/check-secrets.ps1` com exit code `0`.
- [ ] Confirmar `APP_ENV=production` no FastAPI (valida presença obrigatória de `CLOUDFLARE_API_TOKEN` e `SUPABASE_URL`).
- [ ] Confirmar que `CLOUDFLARE_API_TOKEN` não possui permissões fora de `gadap.com.br` + `Email Routing Addresses`.
- [ ] Confirmar que o projeto Supabase utiliza chaves de assinatura assimétricas (`ES256`/`RS256`) com JWKS ativo.
- [ ] Confirmar que todos os usuários em `public.admin_users` possuem MFA TOTP verificado.
- [ ] Confirmar que o script de verificação não encontrou `.env` reais versionados no Git.

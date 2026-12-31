# GADAP Mail

Gestor institucional de e-mails para **`@gadap.com.br`** seguindo a arquitetura **Modelo 1 → Modelo 2**:

- **Frontend:** Next.js (App Router) + Tailwind CSS v4 + `@supabase/ssr`
- **Backend / BFF:** FastAPI (Python 3.14) + `PyJWT[crypto]` (JWKS) + `httpx`
- **Identidade, Persistência e Auditoria:** Supabase (RLS restritivo + MFA obrigatório `aal2` + `audit_logs` imutável)
- **Roteamento de E-mail (Modelo 1):** Cloudflare Email Routing API v4 (zona `gadap.com.br`, Zone ID `ffef134c75fa1a719ad0eeefc047d937`)

Documentação complementar:
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — evolução Modelo 1 → Modelo 2 e decisões de segurança
- [docs/SECRETS_GOVERNANCE.md](docs/SECRETS_GOVERNANCE.md) — escopos mínimos Cloudflare, classificação de segredos e checklist pré-deploy

---

## Estrutura do Projeto

```text
c:\GADAP Mail\
├── backend/              # API FastAPI (Fase 1 + Fase 2: HMAC, mailboxes, envio, DKIM, testes pytest)
├── frontend/             # Painel Admin + Webmail /mail em Next.js 16 (App Router + proxy.ts + BFF)
├── workers/
│   └── inbound-mail/     # Cloudflare Email Worker (cf v1.4.0, cloudflare.config.ts, R2, HMAC, postal-mime)
├── supabase/             # config.toml e migrations (Fase 1 + Fase 2 RLS/MFA aal2)
├── docs/                 # Arquitetura e governança de segredos
├── scripts/              # Auditoria automatizada de segredos (check-secrets.ps1)
└── .env.example          # Referência consolidada de variáveis de ambiente
```

### 4. Cloudflare Email Worker (`cf` CLI v1.4.0)

```powershell
cd "c:\GADAP Mail\workers\inbound-mail"
npm install
npm run typecheck
npm run test
cf build
cf deploy --dry-run
# Para deploy real após configurar credenciais (cf auth login ou CLOUDFLARE_API_TOKEN):
# cf deploy --secrets-file .dev.vars
```

---

## Setup Local

### 1. Supabase (Schema, RLS e Primeiro Admin)

1. Aplique a migration [`supabase/migrations/20261229000001_phase1_init.sql`](supabase/migrations/20261229000001_phase1_init.sql) no seu projeto Supabase (via Supabase CLI `supabase db push` ou SQL Editor).
2. Ative **MFA (TOTP)** em *Authentication → Multi-Factor Authentication*.
3. Crie o primeiro usuário administrador e defina `app_metadata.gadap_role` (nunca `user_metadata`):

```sql
-- Substitua <USER_UUID> e o e-mail pelo administrador real
UPDATE auth.users
SET raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb) || '{"gadap_role": "super_admin"}'::jsonb
WHERE id = '<USER_UUID>';

INSERT INTO public.admin_users (user_id, email, full_name, role, is_active)
VALUES ('<USER_UUID>', 'admin@gadap.com.br', 'Administrador GADAP', 'super_admin', true);
```

### 2. Backend FastAPI

```powershell
cd "c:\GADAP Mail\backend"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
# Preencha CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, SUPABASE_URL e SUPABASE_SERVICE_ROLE_KEY em backend/.env
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 3. Frontend Next.js

```powershell
cd "c:\GADAP Mail\frontend"
npm install
Copy-Item .env.example .env.local
# Preencha NEXT_PUBLIC_SUPABASE_URL e NEXT_PUBLIC_SUPABASE_ANON_KEY em frontend/.env.local
npm run dev
```

Acesse `http://localhost:3000` (redireciona para `/admin`, que exige login + MFA `aal2`).

---

## Verificação e Testes

```powershell
# Testes unitários e de integração do backend
& "c:\GADAP Mail\backend\.venv\Scripts\pytest.exe" "c:\GADAP Mail\backend\tests" -v

# Lint e build de produção do frontend
Set-Location "c:\GADAP Mail\frontend"; npm run lint; npm run build

# Auditoria de governança de segredos
powershell -ExecutionPolicy Bypass -File "c:\GADAP Mail\scripts\check-secrets.ps1"
```

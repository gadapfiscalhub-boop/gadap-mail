-- =============================================================================
-- GADAP Mail — Fase 1 (Modelo 1 → Modelo 2)
-- Schema inicial, RLS restritivo com MFA aal2 e audit_logs imutável
-- =============================================================================

create extension if not exists pgcrypto;

-- -----------------------------------------------------------------------------
-- 1. Schema privado (não exposto via PostgREST / Data API)
-- -----------------------------------------------------------------------------
create schema if not exists private;

revoke all on schema private from public, anon, authenticated;
grant usage on schema private to authenticated;

-- -----------------------------------------------------------------------------
-- 2. Tabelas em public
-- -----------------------------------------------------------------------------
create table if not exists public.admin_users (
  user_id uuid primary key references auth.users (id) on delete cascade,
  email text not null unique check (email = lower(email)),
  full_name text,
  role text not null check (role in ('super_admin', 'admin', 'auditor')),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.mail_aliases (
  id uuid primary key default gen_random_uuid(),
  cf_rule_id text unique,
  cf_tag text,
  local_part text not null unique check (local_part ~ '^[a-z0-9._+-]{1,64}$'),
  alias_email text generated always as (local_part || '@gadap.com.br') stored,
  routing_mode text not null default 'forward' check (routing_mode in ('forward', 'drop', 'worker', 'mailbox')),
  destination_email text,
  enabled boolean not null default true,
  priority integer not null default 0,
  name text,
  department text,
  notes text,
  metadata jsonb not null default '{}'::jsonb,
  created_by uuid references auth.users (id) on delete set null,
  updated_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.destination_addresses (
  id uuid primary key default gen_random_uuid(),
  cf_address_id text not null unique,
  email text not null unique check (email = lower(email)),
  verified_at timestamptz,
  owner_name text,
  notes text,
  synced_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.dns_audit_snapshots (
  id uuid primary key default gen_random_uuid(),
  zone_id text not null,
  domain text not null,
  overall_status text not null check (overall_status in ('healthy', 'warning', 'critical')),
  score integer not null check (score between 0 and 100),
  report jsonb not null,
  audited_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now()
);

create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor_user_id uuid references auth.users (id) on delete set null,
  actor_email text,
  actor_aal text not null,
  action text not null,
  resource_type text not null,
  resource_id text,
  request_id text,
  ip_address inet,
  user_agent text,
  status text not null check (status in ('success', 'failure')),
  before_state jsonb,
  after_state jsonb,
  error_message text,
  created_at timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- 3. Índices operacionais e de auditoria
-- -----------------------------------------------------------------------------
create index if not exists idx_audit_logs_created_at
  on public.audit_logs (created_at desc);

create index if not exists idx_audit_logs_action
  on public.audit_logs (action);

create index if not exists idx_audit_logs_resource
  on public.audit_logs (resource_type, resource_id);

create index if not exists idx_mail_aliases_enabled
  on public.mail_aliases (enabled);

create index if not exists idx_dns_audit_snapshots_created_at
  on public.dns_audit_snapshots (created_at desc);

-- -----------------------------------------------------------------------------
-- 4. Funções auxiliares privadas
-- -----------------------------------------------------------------------------
-- Autorização estrita: exige MFA aal2, registro ativo em admin_users e papel em app_metadata.
-- NUNCA utiliza user_metadata (editável pelo próprio usuário).
create or replace function private.is_gadap_admin(
  allowed_roles text[] default array['super_admin', 'admin']
)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select
    (select auth.uid()) is not null
    and coalesce((select auth.jwt()) ->> 'aal', '') = 'aal2'
    and coalesce((select auth.jwt()) -> 'app_metadata' ->> 'gadap_role', '') = any (allowed_roles)
    and exists (
      select 1
      from public.admin_users au
      where au.user_id = (select auth.uid())
        and au.is_active = true
        and au.role = any (allowed_roles)
    );
$$;

revoke all on function private.is_gadap_admin(text[]) from public, anon;
grant execute on function private.is_gadap_admin(text[]) to authenticated;

create or replace function private.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

revoke all on function private.set_updated_at() from public, anon, authenticated;

create or replace function private.prevent_audit_log_mutation()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  raise exception 'public.audit_logs is immutable (append-only)';
end;
$$;

revoke all on function private.prevent_audit_log_mutation() from public, anon, authenticated;

-- Triggers de updated_at
drop trigger if exists trg_admin_users_updated_at on public.admin_users;
create trigger trg_admin_users_updated_at
  before update on public.admin_users
  for each row execute function private.set_updated_at();

drop trigger if exists trg_mail_aliases_updated_at on public.mail_aliases;
create trigger trg_mail_aliases_updated_at
  before update on public.mail_aliases
  for each row execute function private.set_updated_at();

drop trigger if exists trg_destination_addresses_updated_at on public.destination_addresses;
create trigger trg_destination_addresses_updated_at
  before update on public.destination_addresses
  for each row execute function private.set_updated_at();

-- Trigger de imutabilidade em audit_logs
drop trigger if exists trg_audit_logs_immutable on public.audit_logs;
create trigger trg_audit_logs_immutable
  before update or delete on public.audit_logs
  for each row execute function private.prevent_audit_log_mutation();

-- -----------------------------------------------------------------------------
-- 5. Privilégios explícitos e Row Level Security (RLS)
-- -----------------------------------------------------------------------------
revoke all on table public.admin_users from public, anon;
revoke all on table public.mail_aliases from public, anon;
revoke all on table public.destination_addresses from public, anon;
revoke all on table public.dns_audit_snapshots from public, anon;
revoke all on table public.audit_logs from public, anon;

grant select, insert, update, delete on table public.admin_users to authenticated;
grant select, insert, update, delete on table public.mail_aliases to authenticated;
grant select, insert, update, delete on table public.destination_addresses to authenticated;
grant select, insert on table public.dns_audit_snapshots to authenticated;
grant select, insert on table public.audit_logs to authenticated;

alter table public.admin_users enable row level security;
alter table public.mail_aliases enable row level security;
alter table public.destination_addresses enable row level security;
alter table public.dns_audit_snapshots enable row level security;
alter table public.audit_logs enable row level security;

-- ---- admin_users ----
create policy "admin_users_require_aal2"
  on public.admin_users
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "admin_users_select_admins"
  on public.admin_users
  for select
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin', 'auditor']));

create policy "admin_users_insert_super_admin"
  on public.admin_users
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin']));

create policy "admin_users_update_super_admin"
  on public.admin_users
  for update
  to authenticated
  using (private.is_gadap_admin(array['super_admin']))
  with check (private.is_gadap_admin(array['super_admin']));

create policy "admin_users_delete_super_admin"
  on public.admin_users
  for delete
  to authenticated
  using (private.is_gadap_admin(array['super_admin']));

-- ---- mail_aliases ----
create policy "mail_aliases_require_aal2"
  on public.mail_aliases
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mail_aliases_select_admins"
  on public.mail_aliases
  for select
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin', 'auditor']));

create policy "mail_aliases_insert_admins"
  on public.mail_aliases
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "mail_aliases_update_admins"
  on public.mail_aliases
  for update
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']))
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "mail_aliases_delete_admins"
  on public.mail_aliases
  for delete
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']));

-- ---- destination_addresses ----
create policy "destination_addresses_require_aal2"
  on public.destination_addresses
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "destination_addresses_select_admins"
  on public.destination_addresses
  for select
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin', 'auditor']));

create policy "destination_addresses_insert_admins"
  on public.destination_addresses
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "destination_addresses_update_admins"
  on public.destination_addresses
  for update
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']))
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "destination_addresses_delete_admins"
  on public.destination_addresses
  for delete
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']));

-- ---- dns_audit_snapshots ----
create policy "dns_audit_snapshots_require_aal2"
  on public.dns_audit_snapshots
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "dns_audit_snapshots_select_admins"
  on public.dns_audit_snapshots
  for select
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin', 'auditor']));

create policy "dns_audit_snapshots_insert_admins"
  on public.dns_audit_snapshots
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

-- ---- audit_logs (append-only: sem políticas de UPDATE ou DELETE) ----
create policy "audit_logs_require_aal2"
  on public.audit_logs
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "audit_logs_select_admins"
  on public.audit_logs
  for select
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin', 'auditor']));

create policy "audit_logs_insert_admins"
  on public.audit_logs
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

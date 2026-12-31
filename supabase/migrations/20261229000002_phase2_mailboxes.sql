-- =============================================================================
-- GADAP Mail — Fase 2 (Modelo 1 → Modelo 2)
-- Caixas postais (@gadap.com.br), membros, threads, mensagens e anexos (R2)
-- Mantém 100% da segurança da Fase 1: RLS + RESTRICTIVE aal2 + sem user_metadata
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Tabelas em public
-- -----------------------------------------------------------------------------
create table if not exists public.mailboxes (
  id uuid primary key default gen_random_uuid(),
  alias_id uuid references public.mail_aliases (id) on delete set null,
  local_part text not null unique check (local_part ~ '^[a-z0-9._+-]{1,64}$'),
  address text generated always as (local_part || '@gadap.com.br') stored,
  display_name text not null,
  quota_mb integer not null default 1024 check (quota_mb > 0),
  hybrid_forward_to text,
  is_active boolean not null default true,
  created_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.mailbox_members (
  mailbox_id uuid not null references public.mailboxes (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  member_role text not null check (member_role in ('owner', 'member', 'readonly')),
  created_at timestamptz not null default now(),
  primary key (mailbox_id, user_id)
);

create table if not exists public.mail_threads (
  id uuid primary key default gen_random_uuid(),
  mailbox_id uuid not null references public.mailboxes (id) on delete cascade,
  subject text not null default '(Sem assunto)',
  normalized_subject text not null default '',
  snippet text not null default '',
  folder text not null default 'inbox' check (folder in ('inbox', 'sent', 'archive', 'trash', 'spam')),
  unread_count integer not null default 0 check (unread_count >= 0),
  message_count integer not null default 0 check (message_count >= 0),
  last_message_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.mail_messages (
  id uuid primary key default gen_random_uuid(),
  thread_id uuid not null references public.mail_threads (id) on delete cascade,
  mailbox_id uuid not null references public.mailboxes (id) on delete cascade,
  direction text not null check (direction in ('inbound', 'outbound')),
  from_address text not null,
  from_name text,
  to_addresses text[] not null default '{}',
  cc_addresses text[] not null default '{}',
  bcc_addresses text[] not null default '{}',
  reply_to text,
  subject text not null default '(Sem assunto)',
  message_id text not null,
  in_reply_to text,
  references_ids text[] not null default '{}',
  body_text text not null default '',
  body_html_sanitized text not null default '',
  raw_size_bytes integer not null default 0,
  is_read boolean not null default false,
  delivery_status text not null default 'received'
    check (delivery_status in ('received', 'queued', 'delivered', 'bounced', 'failed')),
  auth_results jsonb not null default '{}'::jsonb,
  cf_metadata jsonb not null default '{}'::jsonb,
  sent_or_received_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  unique (mailbox_id, message_id)
);

create table if not exists public.mail_attachments (
  id uuid primary key default gen_random_uuid(),
  message_id uuid not null references public.mail_messages (id) on delete cascade,
  mailbox_id uuid not null references public.mailboxes (id) on delete cascade,
  r2_key text not null unique,
  filename text not null,
  content_type text not null,
  size_bytes integer not null check (size_bytes >= 0),
  sha256 text not null,
  created_at timestamptz not null default now()
);

-- -----------------------------------------------------------------------------
-- 2. Índices de performance
-- -----------------------------------------------------------------------------
create index if not exists idx_mailbox_members_user_id
  on public.mailbox_members (user_id);

create index if not exists idx_mail_threads_mailbox_folder_date
  on public.mail_threads (mailbox_id, folder, last_message_at desc);

create index if not exists idx_mail_messages_thread_date
  on public.mail_messages (thread_id, sent_or_received_at asc);

create index if not exists idx_mail_messages_in_reply_to
  on public.mail_messages (mailbox_id, in_reply_to);

create index if not exists idx_mail_attachments_message_id
  on public.mail_attachments (message_id);

-- -----------------------------------------------------------------------------
-- 3. Função privada de controle de acesso por caixa postal
-- -----------------------------------------------------------------------------
create or replace function private.can_access_mailbox(
  target_mailbox_id uuid,
  allowed_member_roles text[] default array['owner', 'member', 'readonly']
)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select
    private.is_gadap_admin(array['super_admin', 'admin'])
    or (
      (select auth.uid()) is not null
      and coalesce((select auth.jwt()) ->> 'aal', '') = 'aal2'
      and exists (
        select 1
        from public.mailbox_members mm
        where mm.mailbox_id = target_mailbox_id
          and mm.user_id = (select auth.uid())
          and mm.member_role = any (allowed_member_roles)
      )
    );
$$;

revoke all on function private.can_access_mailbox(uuid, text[]) from public, anon;
grant execute on function private.can_access_mailbox(uuid, text[]) to authenticated;

-- Triggers de updated_at
drop trigger if exists trg_mailboxes_updated_at on public.mailboxes;
create trigger trg_mailboxes_updated_at
  before update on public.mailboxes
  for each row execute function private.set_updated_at();

drop trigger if exists trg_mail_threads_updated_at on public.mail_threads;
create trigger trg_mail_threads_updated_at
  before update on public.mail_threads
  for each row execute function private.set_updated_at();

-- -----------------------------------------------------------------------------
-- 4. Privilégios explícitos e Row Level Security (RLS)
-- -----------------------------------------------------------------------------
revoke all on table public.mailboxes from public, anon;
revoke all on table public.mailbox_members from public, anon;
revoke all on table public.mail_threads from public, anon;
revoke all on table public.mail_messages from public, anon;
revoke all on table public.mail_attachments from public, anon;

grant select, insert, update, delete on table public.mailboxes to authenticated;
grant select, insert, update, delete on table public.mailbox_members to authenticated;
grant select, insert, update, delete on table public.mail_threads to authenticated;
grant select, insert, update, delete on table public.mail_messages to authenticated;
grant select, insert, update, delete on table public.mail_attachments to authenticated;

alter table public.mailboxes enable row level security;
alter table public.mailbox_members enable row level security;
alter table public.mail_threads enable row level security;
alter table public.mail_messages enable row level security;
alter table public.mail_attachments enable row level security;

-- ---- mailboxes ----
create policy "mailboxes_require_aal2"
  on public.mailboxes
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mailboxes_select_accessible"
  on public.mailboxes
  for select
  to authenticated
  using (
    private.is_gadap_admin(array['super_admin', 'admin', 'auditor'])
    or private.can_access_mailbox(id, array['owner', 'member', 'readonly'])
  );

create policy "mailboxes_insert_admins"
  on public.mailboxes
  for insert
  to authenticated
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "mailboxes_update_admins"
  on public.mailboxes
  for update
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']))
  with check (private.is_gadap_admin(array['super_admin', 'admin']));

create policy "mailboxes_delete_admins"
  on public.mailboxes
  for delete
  to authenticated
  using (private.is_gadap_admin(array['super_admin', 'admin']));

-- ---- mailbox_members ----
create policy "mailbox_members_require_aal2"
  on public.mailbox_members
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mailbox_members_select_accessible"
  on public.mailbox_members
  for select
  to authenticated
  using (
    private.is_gadap_admin(array['super_admin', 'admin', 'auditor'])
    or user_id = (select auth.uid())
    or private.can_access_mailbox(mailbox_id, array['owner'])
  );

create policy "mailbox_members_insert_admins_or_owner"
  on public.mailbox_members
  for insert
  to authenticated
  with check (
    private.is_gadap_admin(array['super_admin', 'admin'])
    or private.can_access_mailbox(mailbox_id, array['owner'])
  );

create policy "mailbox_members_update_admins_or_owner"
  on public.mailbox_members
  for update
  to authenticated
  using (
    private.is_gadap_admin(array['super_admin', 'admin'])
    or private.can_access_mailbox(mailbox_id, array['owner'])
  )
  with check (
    private.is_gadap_admin(array['super_admin', 'admin'])
    or private.can_access_mailbox(mailbox_id, array['owner'])
  );

create policy "mailbox_members_delete_admins_or_owner"
  on public.mailbox_members
  for delete
  to authenticated
  using (
    private.is_gadap_admin(array['super_admin', 'admin'])
    or private.can_access_mailbox(mailbox_id, array['owner'])
  );

-- ---- mail_threads ----
create policy "mail_threads_require_aal2"
  on public.mail_threads
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mail_threads_select_accessible"
  on public.mail_threads
  for select
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner', 'member', 'readonly']));

create policy "mail_threads_insert_writers"
  on public.mail_threads
  for insert
  to authenticated
  with check (private.can_access_mailbox(mailbox_id, array['owner', 'member']));

create policy "mail_threads_update_writers"
  on public.mail_threads
  for update
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner', 'member']))
  with check (private.can_access_mailbox(mailbox_id, array['owner', 'member']));

create policy "mail_threads_delete_owners"
  on public.mail_threads
  for delete
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner']));

-- ---- mail_messages ----
create policy "mail_messages_require_aal2"
  on public.mail_messages
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mail_messages_select_accessible"
  on public.mail_messages
  for select
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner', 'member', 'readonly']));

create policy "mail_messages_insert_writers"
  on public.mail_messages
  for insert
  to authenticated
  with check (private.can_access_mailbox(mailbox_id, array['owner', 'member']));

create policy "mail_messages_update_writers"
  on public.mail_messages
  for update
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner', 'member']))
  with check (private.can_access_mailbox(mailbox_id, array['owner', 'member']));

create policy "mail_messages_delete_owners"
  on public.mail_messages
  for delete
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner']));

-- ---- mail_attachments ----
create policy "mail_attachments_require_aal2"
  on public.mail_attachments
  as restrictive
  for all
  to authenticated
  using ((select auth.jwt() ->> 'aal') = 'aal2')
  with check ((select auth.jwt() ->> 'aal') = 'aal2');

create policy "mail_attachments_select_accessible"
  on public.mail_attachments
  for select
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner', 'member', 'readonly']));

create policy "mail_attachments_insert_writers"
  on public.mail_attachments
  for insert
  to authenticated
  with check (private.can_access_mailbox(mailbox_id, array['owner', 'member']));

create policy "mail_attachments_delete_owners"
  on public.mail_attachments
  for delete
  to authenticated
  using (private.can_access_mailbox(mailbox_id, array['owner']));

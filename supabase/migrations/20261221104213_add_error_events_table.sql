-- Error and issue events for the owner-only /admin dashboard.
-- Already applied to the live clipfarmer project as add_error_events_table.
-- Writes go through the Pages worker with the service role key.

create table if not exists public.error_events (
  id uuid primary key default gen_random_uuid(),
  session_id text references public.chat_sessions(id) on delete set null,
  user_email text,
  source text not null check (source in ('client', 'worker', 'clipserver', 'swarm')),
  severity text not null default 'error' check (severity in ('warn', 'error', 'critical')),
  code text,
  route text,
  message text not null,
  details jsonb not null default '{}'::jsonb,
  page_path text,
  user_agent text,
  created_at timestamptz not null default now()
);

create index if not exists idx_error_events_created_at on public.error_events (created_at desc);
create index if not exists idx_error_events_source_created on public.error_events (source, created_at desc);
create index if not exists idx_error_events_session_id on public.error_events (session_id);

alter table public.error_events enable row level security;

drop policy if exists "admin_read_error_events" on public.error_events;
create policy "admin_read_error_events"
  on public.error_events
  for select
  to authenticated
  using ((select lower(coalesce(auth.jwt() ->> 'email', ''))) = 'meltedlamp1@gmail.com');

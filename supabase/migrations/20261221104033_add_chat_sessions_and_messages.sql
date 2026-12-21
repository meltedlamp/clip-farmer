-- Chat session and message logs for the owner-only /admin dashboard.
-- Already applied to the live clipfarmer project as add_chat_sessions_and_messages.
-- Writes go through the Pages worker with the service role key.
-- Browser clients never receive SUPABASE_SERVICE_ROLE_KEY.

create table if not exists public.chat_sessions (
  id text primary key,
  user_id uuid references auth.users(id) on delete set null,
  user_email text,
  visitor_label text not null default 'Guest',
  title text not null default 'New chat',
  last_task text,
  page_path text,
  message_count integer not null default 0,
  created_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now()
);

create table if not exists public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  session_id text not null references public.chat_sessions(id) on delete cascade,
  role text not null check (role in ('user', 'assistant', 'system')),
  task text,
  content text not null,
  model text,
  swarm_meta text,
  created_at timestamptz not null default now()
);

create index if not exists idx_chat_sessions_last_seen_at on public.chat_sessions (last_seen_at desc);
create index if not exists idx_chat_sessions_user_id on public.chat_sessions (user_id);
create index if not exists idx_chat_messages_session_created on public.chat_messages (session_id, created_at asc);
create index if not exists idx_chat_messages_created_at on public.chat_messages (created_at desc);

alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;

drop policy if exists "admin_read_chat_sessions" on public.chat_sessions;
create policy "admin_read_chat_sessions"
  on public.chat_sessions
  for select
  to authenticated
  using ((select lower(coalesce(auth.jwt() ->> 'email', ''))) = 'meltedlamp1@gmail.com');

drop policy if exists "admin_read_chat_messages" on public.chat_messages;
create policy "admin_read_chat_messages"
  on public.chat_messages
  for select
  to authenticated
  using ((select lower(coalesce(auth.jwt() ->> 'email', ''))) = 'meltedlamp1@gmail.com');

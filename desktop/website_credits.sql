-- Clip Farmer credits for the website backend (Supabase / Postgres).
-- Add to supabase/schema.sql in the website repo. The desktop app calls these RPCs when
-- admin_config.json has "server_mode": true and the user logged in with a website account.
-- No payments: plans are a placeholder.

create table if not exists public.cf_credits (
  user_id uuid primary key references auth.users (id) on delete cascade,
  balance integer not null default 100 check (balance >= 0),
  last_refill date not null default current_date,
  updated_at timestamptz not null default now()
);

create table if not exists public.cf_credit_ledger (
  id bigserial primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  delta integer not null,
  what text not null,
  balance integer not null,
  created_at timestamptz not null default now()
);

create table if not exists public.cf_credit_config (
  id boolean primary key default true check (id),
  daily_refill integer not null default 100,
  cap integer not null default 150
);
insert into public.cf_credit_config (id) values (true) on conflict do nothing;

alter table public.cf_credits enable row level security;
alter table public.cf_credit_ledger enable row level security;
alter table public.cf_credit_config enable row level security;
create policy "own credits" on public.cf_credits for select using (auth.uid() = user_id);
create policy "own ledger" on public.cf_credit_ledger for select using (auth.uid() = user_id);
-- no insert/update policies: only the security-definer functions below change balances.

create or replace function public.cf_refill() returns public.cf_credits
language plpgsql security definer set search_path = public as $$
declare r public.cf_credits; cfg public.cf_credit_config; add_amt integer;
begin
  select * into cfg from public.cf_credit_config where id;
  insert into public.cf_credits (user_id, balance) values (auth.uid(), cfg.daily_refill)
    on conflict (user_id) do nothing;
  select * into r from public.cf_credits where user_id = auth.uid() for update;
  if r.last_refill < current_date then           -- server clock: client clock rollback can't refill
    add_amt := greatest(0, least(cfg.daily_refill, cfg.cap - r.balance));
    update public.cf_credits set balance = balance + add_amt, last_refill = current_date, updated_at = now()
      where user_id = auth.uid() returning * into r;
    insert into public.cf_credit_ledger (user_id, delta, what, balance) values (auth.uid(), add_amt, 'refill', r.balance);
  end if;
  return r;
end $$;

create or replace function public.cf_balance() returns json
language plpgsql security definer set search_path = public as $$
declare r public.cf_credits;
begin
  r := public.cf_refill();
  return json_build_object('balance', r.balance, 'last_refill', r.last_refill,
                           'refill_at', (current_date + 1)::timestamptz);
end $$;

create or replace function public.cf_spend_credits(p_amount integer, p_what text) returns json
language plpgsql security definer set search_path = public as $$
declare r public.cf_credits;
begin
  if p_amount <= 0 or p_amount > 500 then return json_build_object('ok', false, 'error', 'bad amount'); end if;
  r := public.cf_refill();
  if r.balance < p_amount then
    return json_build_object('ok', false, 'balance', r.balance);
  end if;
  update public.cf_credits set balance = balance - p_amount, updated_at = now()
    where user_id = auth.uid() returning * into r;
  insert into public.cf_credit_ledger (user_id, delta, what, balance) values (auth.uid(), -p_amount, left(p_what, 40), r.balance);
  return json_build_object('ok', true, 'balance', r.balance);
end $$;

revoke all on function public.cf_refill() from public;
grant execute on function public.cf_balance() to authenticated;
grant execute on function public.cf_spend_credits(integer, text) to authenticated;

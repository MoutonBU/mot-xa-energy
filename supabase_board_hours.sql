-- Hours per project for the Projects board. Run once in Supabase > SQL editor.
create table if not exists public.board_hours (
  id uuid primary key default gen_random_uuid(),
  project_id text not null,
  email text not null,
  day date not null default current_date,
  minutes integer not null check (minutes > 0 and minutes <= 1440),
  note text,
  deleted boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists board_hours_project on public.board_hours (project_id);
create index if not exists board_hours_updated on public.board_hours (updated_at);
alter table public.board_hours enable row level security;

-- everyone on the board sees all hours (so a project can be totalled); each person adds and changes only their own
drop policy if exists "board members read hours" on public.board_hours;
create policy "board members read hours" on public.board_hours for select to authenticated
  using (exists (select 1 from public.board_members m where lower(m.email) = lower(auth.jwt() ->> 'email')));
drop policy if exists "log own hours" on public.board_hours;
create policy "log own hours" on public.board_hours for insert to authenticated
  with check (lower(email) = lower(auth.jwt() ->> 'email')
              and exists (select 1 from public.board_members m where lower(m.email) = lower(auth.jwt() ->> 'email')));
drop policy if exists "change own hours" on public.board_hours;
create policy "change own hours" on public.board_hours for update to authenticated
  using (lower(email) = lower(auth.jwt() ->> 'email')) with check (lower(email) = lower(auth.jwt() ->> 'email'));

-- keep updated_at current, so every computer picks up a change
create or replace function public.board_hours_touch() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
drop trigger if exists board_hours_touch on public.board_hours;
create trigger board_hours_touch before update on public.board_hours for each row execute function public.board_hours_touch();

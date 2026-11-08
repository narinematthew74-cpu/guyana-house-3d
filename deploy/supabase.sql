-- Apply once to a Supabase project. Use the public publishable key, never a service-role key in the app.
create table public.projects (
  owner_id uuid not null references auth.users(id) on delete cascade,
  id text not null check (id ~ '^[a-zA-Z0-9_-]{1,128}$'),
  name text not null,
  document jsonb not null,
  assets jsonb not null default '{}',
  revision bigint not null check (revision > 0),
  parcel_id text,
  parcel_status text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (owner_id, id),
  check (octet_length(document::text) <= 5242880),
  check (octet_length(assets::text) <= 16777216)
);
alter table public.projects enable row level security;
revoke all on public.projects from anon;
grant select, insert, update, delete on public.projects to authenticated;
create policy "Owners read their projects" on public.projects for select to authenticated using ((select auth.uid()) = owner_id);
create policy "Owners create their projects" on public.projects for insert to authenticated with check ((select auth.uid()) = owner_id);
create policy "Owners update their projects" on public.projects for update to authenticated using ((select auth.uid()) = owner_id) with check ((select auth.uid()) = owner_id);
create policy "Owners delete their projects" on public.projects for delete to authenticated using ((select auth.uid()) = owner_id);

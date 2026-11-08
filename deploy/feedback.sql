-- Apply after supabase.sql. Intake stays private and pending; approval/training occurs offline.
create table public.ai_feedback_submissions (
  owner_id uuid not null references auth.users(id) on delete cascade,
  id text not null check (id ~ '^[a-zA-Z0-9_-]{1,128}$'),
  project_id text not null,
  status text not null default 'pending' check (status in ('pending', 'withdrawn')),
  review jsonb not null check (jsonb_typeof(review) = 'object'),
  assets jsonb not null check (jsonb_typeof(assets) = 'object'),
  prepared_image_hashes jsonb not null check (jsonb_typeof(prepared_image_hashes) = 'object'),
  consent jsonb not null check (
    consent @> '{"version":"ghx.training-consent/1","training":true,"rightsConfirmed":true,"redacted":true}'::jsonb
  ),
  payload_hash text not null check (payload_hash ~ '^[a-f0-9]{64}$'),
  example_count integer not null check (example_count between 1 and 512),
  sheet_count integer not null check (sheet_count between 1 and 8),
  created_at timestamptz not null default now(),
  withdrawn_at timestamptz,
  primary key (owner_id, id),
  foreign key (owner_id, project_id) references public.projects(owner_id, id) on delete cascade,
  check (octet_length(review::text) <= 2097152),
  check (octet_length(assets::text) <= 16777216),
  check (octet_length(consent::text) <= 4096),
  check (octet_length(prepared_image_hashes::text) <= 8192)
);
alter table public.ai_feedback_submissions enable row level security;
revoke all on public.ai_feedback_submissions from anon, authenticated;
grant select, insert on public.ai_feedback_submissions to authenticated;
grant update (status) on public.ai_feedback_submissions to authenticated;
create policy "Owners read their correction contributions" on public.ai_feedback_submissions for select to authenticated using ((select auth.uid()) = owner_id);
create policy "Owners contribute pending corrections" on public.ai_feedback_submissions for insert to authenticated with check (
  (select auth.uid()) = owner_id and status = 'pending' and withdrawn_at is null
  and exists (select 1 from public.projects where projects.owner_id = (select auth.uid()) and projects.id = project_id)
);
create policy "Owners withdraw their corrections" on public.ai_feedback_submissions for update to authenticated using ((select auth.uid()) = owner_id) with check ((select auth.uid()) = owner_id and status = 'withdrawn');

-- Supabase's REST endpoint is also reachable with the public key. Browser claims of
-- approval or another reviewer identity must not survive that alternate entry point.
-- Direct REST inserts share these limits: at most 50 retained receipts per owner
-- (including withdrawn), and 64 MiB of pending review + assets + consent JSON text.
-- The owner lock serializes concurrent inserts; existing IDs bypass quota so retries
-- still reach the primary-key conflict and return an idempotent receipt from the API.
create function public.pending_ai_feedback() returns trigger language plpgsql set search_path = '' as $$
declare
  retained_count bigint;
  pending_bytes bigint;
  incoming_bytes bigint;
begin
  if new.owner_id is distinct from auth.uid() then raise exception 'Invalid correction owner'; end if;
  if new.status <> 'pending' then raise exception 'New corrections must be pending'; end if;
  if jsonb_typeof(new.review->'examples') is distinct from 'array'
    or jsonb_typeof(new.review->'sheets') is distinct from 'array' then
    raise exception 'Invalid correction review';
  end if;
  if jsonb_array_length(new.review->'examples') <> new.example_count
    or jsonb_array_length(new.review->'sheets') <> new.sheet_count then
    raise exception 'Correction counts do not match';
  end if;
  new.review := jsonb_set(new.review, '{examples}', (
    select jsonb_agg(jsonb_set(jsonb_set(example, '{reviewer}', to_jsonb(new.owner_id::text)), '{validationStatus}', '"pending"'::jsonb))
    from jsonb_array_elements(new.review->'examples') as items(example)
  ));
  new.created_at := now();
  new.withdrawn_at := null;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(new.owner_id::text, 0));
  if not exists (select 1 from public.ai_feedback_submissions where owner_id = new.owner_id and id = new.id) then
    select count(*), coalesce(sum(case when status = 'pending' then
      octet_length(review::text)::bigint + octet_length(assets::text)::bigint + octet_length(consent::text)::bigint
      else 0 end), 0)
    into retained_count, pending_bytes
    from public.ai_feedback_submissions where owner_id = new.owner_id;
    incoming_bytes := octet_length(new.review::text)::bigint + octet_length(new.assets::text)::bigint + octet_length(new.consent::text)::bigint;
    if retained_count >= 50 or pending_bytes + incoming_bytes > 67108864 then
      raise exception using errcode = 'P0001', message = 'GHX_FEEDBACK_QUOTA';
    end if;
  end if;
  return new;
end;
$$;
create trigger pending_ai_feedback before insert on public.ai_feedback_submissions for each row execute function public.pending_ai_feedback();

-- Withdrawal is irreversible. Remove contributed drawing bytes while retaining an audit receipt.
create function public.withdraw_ai_feedback() returns trigger language plpgsql set search_path = '' as $$
begin
  if new.status <> 'withdrawn' then raise exception 'Contributions can only be withdrawn'; end if;
  new.assets := '{}'::jsonb;
  new.prepared_image_hashes := '{}'::jsonb;
  new.withdrawn_at := coalesce(old.withdrawn_at, now());
  return new;
end;
$$;
create trigger withdraw_ai_feedback before update on public.ai_feedback_submissions for each row execute function public.withdraw_ai_feedback();

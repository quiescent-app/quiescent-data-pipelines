-- Everything the data pipeline may read from the app database.
--
-- Run it as the database owner, once per environment and again after each
-- change. Then set the login's password by hand, because this file is public:
--   alter role quiescent_reader password '...';
-- and list the team's and testers' accounts, which no metric counts:
--   insert into analytics.internal_users
--   select id from public.users where email in (...) on conflict do nothing;
--
-- These are functions and not views on purpose: docs/adr/0002-functions-not-views.md

begin;

create schema if not exists analytics;

create table if not exists analytics.internal_users (user_id uuid primary key);

-- Created here and not in the Neon console, which gives every role it creates
-- broad rights on every table.
do $$ begin
  if not exists (select from pg_roles where rolname = 'quiescent_reader') then
    create role quiescent_reader login;
  end if;
end $$;

-- Postgres cannot change a function's columns in place, so drop and create.
drop function if exists analytics.users();
drop function if exists analytics.reader_resources();
drop function if exists analytics.reader_sessions();
drop function if exists analytics.reader_annotations();

create function analytics.users()
returns table (
  id uuid,
  created_at timestamptz,
  is_internal boolean
)
language sql stable security definer set search_path = '' as $$
  select
    u.id,
    u.created_at,
    exists (select from analytics.internal_users i where i.user_id = u.id)
  from public.users u
$$;

create function analytics.reader_resources()
returns table (
  id uuid,
  user_id uuid,
  source_type text,
  source_domain text,
  status text,
  word_count integer,
  is_welcome_guide boolean,
  created_at timestamptz
)
language sql stable security definer set search_path = '' as $$
  select
    r.id,
    r.user_id,
    r.source_type,
    r.source_domain,
    r.status,
    -- The app's own expression (apps/web/api/model/library.model.ts), so the
    -- count matches the one readers see.
    -- shortcut: recounts every article on every run. Once the extract takes
    -- minutes, have the app store the count when it saves an article.
    regexp_count(
      regexp_replace(r.content, '<[^>]*>|&nbsp;|&#160;|&#x0*a0;|\u00a0', ' ', 'gi'),
      '[^[:space:]]+'
    ),
    -- Seeded for every new account (apps/web/api/content/welcome-guide.ts).
    coalesce(r.url = 'https://quiescent.app/welcome-guide', false),
    r.created_at
  from public.reader_resources r
$$;

create function analytics.reader_sessions()
returns table (
  id uuid,
  user_id uuid,
  resource_id uuid,
  initial_progress integer,
  progress integer,
  created_at timestamptz,
  updated_at timestamptz,
  ended_at timestamptz
)
language sql stable security definer set search_path = '' as $$
  select
    s.id,
    s.user_id,
    s.resource_id,
    s.initial_progress,
    s.progress,
    s.created_at,
    s.updated_at,
    s.ended_at
  from public.reader_sessions s
$$;

create function analytics.reader_annotations()
returns table (
  id uuid,
  user_id uuid,
  resource_id uuid,
  kind text,
  highlight_length integer,
  note_length integer,
  created_at timestamptz
)
language sql stable security definer set search_path = '' as $$
  select
    a.id,
    a.user_id,
    a.resource_id,
    a.kind,
    a.end_offset - a.start_offset,
    char_length(a.note),
    a.created_at
  from public.reader_annotations a
$$;

-- Postgres lets everyone call a new function unless told otherwise.
revoke execute on all functions in schema analytics from public;
grant usage on schema analytics to quiescent_reader;
grant execute on all functions in schema analytics to quiescent_reader;

commit;

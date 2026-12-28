-- =============================================================================
-- Kino+ Standalone Metadata Vault Schema (Supabase / PostgreSQL 15+)
-- Paste this script into Supabase Dashboard -> SQL Editor -> Run
--
-- Supports importing:
--   1. *.csv.gz   via Supabase Table Editor -> Import Data (after gunzip)
--      or psql: gunzip -c metadata_part_001.csv.gz | psql "$DB_URL" \
--               -c "\copy public.metadata_titles FROM STDIN WITH (FORMAT csv, HEADER true)"
--   2. *.jsonl.gz via Python/Node bulk upsert script (see /metadata -> Схема SQL)
-- =============================================================================

create extension if not exists pg_trgm;

create table if not exists public.metadata_titles (
  kino_id text primary key,
  site_id text,
  media_type text not null check (media_type in ('movie', 'tv')),
  tmdb_id bigint not null,
  imdb_id text,
  kp_id bigint,
  title_ru text not null default '',
  title_en text not null default '',
  original_title text not null default '',
  tagline_ru text not null default '',
  overview_ru text not null default '',
  overview_en text not null default '',
  release_date text,
  year integer,
  runtime integer,
  status text not null default '',
  age_rating text not null default '',
  rating_tmdb numeric(4,2),
  votes_tmdb integer not null default 0,
  rating_imdb numeric(4,2),
  votes_imdb integer not null default 0,
  popularity numeric(10,3) not null default 0,
  poster_url text not null default '',
  backdrop_url text not null default '',
  logo_url text not null default '',
  trailer_url text not null default '',
  genres jsonb not null default '[]'::jsonb,
  countries jsonb not null default '[]'::jsonb,
  languages jsonb not null default '[]'::jsonb,
  production_companies jsonb not null default '[]'::jsonb,
  cast_json jsonb not null default '[]'::jsonb,
  crew_json jsonb not null default '{}'::jsonb,
  keywords jsonb not null default '[]'::jsonb,
  seasons_summary jsonb not null default '[]'::jsonb,
  imdb_url text not null default '',
  tmdb_url text not null default '',
  updated_at timestamptz not null default now(),
  constraint uq_metadata_media_tmdb unique (media_type, tmdb_id)
);

-- Indexes for fast lookups by any ID and instant filtering/sorting
create index if not exists idx_metadata_site_id
  on public.metadata_titles (site_id) where site_id is not null;
create index if not exists idx_metadata_imdb_id
  on public.metadata_titles (imdb_id) where imdb_id is not null;
create index if not exists idx_metadata_kp_id
  on public.metadata_titles (kp_id) where kp_id is not null;
create index if not exists idx_metadata_year
  on public.metadata_titles (year desc nulls last);
create index if not exists idx_metadata_popularity
  on public.metadata_titles (popularity desc nulls last);
create index if not exists idx_metadata_votes_imdb
  on public.metadata_titles (votes_imdb desc nulls last);
create index if not exists idx_metadata_rating_tmdb
  on public.metadata_titles (rating_tmdb desc nulls last);
create index if not exists idx_metadata_genres_gin
  on public.metadata_titles using gin (genres);

-- Trigram indexes for fuzzy RU/EN title search across 1M+ rows
create index if not exists idx_metadata_title_ru_trgm
  on public.metadata_titles using gin (title_ru gin_trgm_ops);
create index if not exists idx_metadata_title_en_trgm
  on public.metadata_titles using gin (title_en gin_trgm_ops);
create index if not exists idx_metadata_orig_trgm
  on public.metadata_titles using gin (original_title gin_trgm_ops);

-- Track uploaded Telegram dump batches (optional manifest table)
create table if not exists public.metadata_export_batches (
  batch_id text primary key,
  part_number integer not null,
  source_mode text not null,
  format text not null,
  record_count integer not null,
  size_bytes bigint not null,
  sha256 text,
  telegram_chat_id bigint,
  telegram_msg_id bigint,
  filename text not null,
  created_at timestamptz not null default now()
);

-- Auto-update updated_at on upsert/update
create or replace function public.metadata_set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_metadata_titles_updated_at on public.metadata_titles;
create trigger trg_metadata_titles_updated_at
  before update on public.metadata_titles
  for each row
  execute function public.metadata_set_updated_at();

-- Helper RPC for fast search across title_ru, title_en, original_title, kino_id, imdb_id
create or replace function public.search_metadata_titles(
  p_query text,
  p_media_type text default null,
  p_limit integer default 24,
  p_offset integer default 0
)
returns setof public.metadata_titles
language sql
stable
as $$
  select *
  from public.metadata_titles
  where (p_media_type is null or p_media_type = 'all' or media_type = p_media_type)
    and (
      coalesce(trim(p_query), '') = ''
      or upper(kino_id) = upper(trim(p_query))
      or site_id = trim(p_query)
      or imdb_id = lower(trim(p_query))
      or title_ru ilike '%' || trim(p_query) || '%'
      or title_en ilike '%' || trim(p_query) || '%'
      or original_title ilike '%' || trim(p_query) || '%'
    )
  order by popularity desc nulls last, votes_imdb desc nulls last
  limit greatest(1, least(coalesce(p_limit, 24), 100))
  offset greatest(0, coalesce(p_offset, 0));
$$;

-- Row Level Security: public read-only catalog, server-only writes
alter table public.metadata_titles enable row level security;
alter table public.metadata_export_batches enable row level security;

drop policy if exists "metadata_titles_public_read" on public.metadata_titles;
create policy "metadata_titles_public_read"
  on public.metadata_titles
  for select
  to anon, authenticated
  using (true);

revoke insert, update, delete on table public.metadata_titles from anon, authenticated;
revoke all on table public.metadata_export_batches from anon, authenticated;

grant usage on schema public to service_role;
grant all on table public.metadata_titles, public.metadata_export_batches to service_role;

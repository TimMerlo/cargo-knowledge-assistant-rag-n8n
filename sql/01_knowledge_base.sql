-- Cargo knowledge assistant: document chunks with vectors + a log of questions (demo data only).
-- Run once in the Supabase SQL Editor.
create extension if not exists vector with schema extensions;

create table if not exists kb_chunks (
  id          bigint generated always as identity primary key,
  doc         text not null,                 -- file name, e.g. 02_dangerous_goods.md
  section     text not null,                 -- heading of the part
  content     text not null,                 -- text that is embedded and shown to Claude
  embedding   extensions.vector(1024) not null,   -- Voyage AI voyage-4
  loaded_at   timestamptz not null default now()
);
create index if not exists kb_chunks_embedding_idx on kb_chunks using hnsw (embedding extensions.vector_cosine_ops);
alter table kb_chunks enable row level security;   -- only the service key (n8n) can read/write

create table if not exists kb_questions (
  id              bigint generated always as identity primary key,
  asked_at        timestamptz not null default now(),
  session_id      text,
  question        text not null,
  answer          text,
  found_in_docs   boolean,                   -- false = the assistant said it could not find the answer
  top_similarity  real,
  sources         jsonb not null default '[]'
);
alter table kb_questions enable row level security;

-- Nearest chunks for a question vector (cosine similarity, 1 = identical meaning)
create or replace function match_kb_chunks(query_embedding extensions.vector(1024), match_count int default 5)
returns table (id bigint, doc text, section text, content text, similarity float)
language sql stable
set search_path = public, extensions
as $$
  select c.id, c.doc, c.section, c.content, 1 - (c.embedding <=> query_embedding) as similarity
  from kb_chunks c
  order by c.embedding <=> query_embedding
  limit match_count;
$$;
select 'knowledge base ready' as result;

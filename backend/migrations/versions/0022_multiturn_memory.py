"""Hierarchical Adaptive Memory and Multi-turn DialogueState tables."""
from app.db import run_sql

revision = "0022"
down_revision = "0021"

SQL = """
create table if not exists dialogue_state (
  session_id int primary key references chat_session on delete cascade,
  version int not null default 1,
  active_topic text,
  active_entities jsonb not null default '[]'::jsonb,
  last_answer_message_id int references chat_message on delete set null,
  last_passage_ids text[] not null default '{}',
  last_corpus_version text,
  pending_clarification jsonb,
  updated_at timestamptz not null default now()
);

create table if not exists session_summary (
  id serial primary key,
  session_id int not null references chat_session on delete cascade,
  version int not null,
  covered_until_message_id int not null default 0,
  structured_summary jsonb not null,
  provenance_message_ids int[] not null default '{}',
  token_count int not null default 0,
  consent_epoch int not null default 1,
  valid boolean not null default true,
  compaction_rounds int not null default 1,
  created_at timestamptz not null default now(),
  unique (session_id, version)
);
create index if not exists session_summary_latest_idx
  on session_summary (session_id, valid, version desc);

create table if not exists learner_memory_state (
  learner_id int primary key references learner on delete cascade,
  memory_epoch int not null default 1,
  updated_at timestamptz not null default now()
);

create table if not exists learner_memory (
  id uuid primary key,
  learner_id int not null references learner on delete cascade,
  memory_type text not null check (memory_type in ('learning_open_question', 'learning_goal', 'learning_preference', 'correction')),
  purpose text not null check (purpose in ('cross_session_context', 'personalization_preference')),
  module_id text references module on delete set null,
  semantic_key text not null,
  content text not null,
  content_unaccented text not null,
  search_tsv tsvector generated always as (to_tsvector('simple', coalesce(content, '') || ' ' || coalesce(content_unaccented, ''))) stored,
  source_session_id int references chat_session on delete set null,
  source_message_ids int[] not null default '{}',
  status text not null default 'active' check (status in ('active', 'superseded', 'archived', 'revoked', 'deleted')),
  version int not null default 1,
  consent_epoch int not null default 1,
  supersedes_id uuid references learner_memory(id) on delete set null,
  idempotency_key text,
  expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists learner_memory_scope_idx
  on learner_memory (learner_id, status, consent_epoch, created_at desc);
create index if not exists learner_memory_tsv_idx
  on learner_memory using gin (search_tsv);
create unique index if not exists learner_memory_idem_idx
  on learner_memory (learner_id, idempotency_key)
  where idempotency_key is not null;

create table if not exists memory_index (
  memory_id uuid primary key references learner_memory(id) on delete cascade,
  text_hash text not null,
  model_id text not null,
  embedding vector,
  index_status text not null default 'pending_index' check (index_status in ('ready', 'pending_index', 'invalidated')),
  updated_at timestamptz not null default now()
);

create table if not exists memory_suppression (
  id serial primary key,
  learner_id int not null references learner on delete cascade,
  source_message_id int,
  semantic_key_hash text,
  scope text not null check (scope in ('message', 'semantic_key', 'all')),
  epoch int not null,
  created_at timestamptz not null default now()
);
create index if not exists memory_suppression_epoch_idx
  on memory_suppression (learner_id, epoch);
create index if not exists memory_suppression_msg_idx
  on memory_suppression (learner_id, source_message_id);

create table if not exists memory_outbox (
  id bigserial primary key,
  job_type text not null check (job_type in ('summary', 'remember', 'cleanup')),
  learner_id int not null references learner on delete cascade,
  session_id int references chat_session on delete cascade,
  turn_id uuid,
  idempotency_key text not null unique,
  expected_epoch int not null,
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'pending' check (status in ('pending', 'done', 'skipped', 'failed')),
  attempts int not null default 0,
  last_error text,
  created_at timestamptz not null default now(),
  processed_at timestamptz
);
create index if not exists memory_outbox_pending_idx
  on memory_outbox (status, id);
"""


def upgrade():
    run_sql(SQL)


def downgrade():
    raise NotImplementedError("forward-only")

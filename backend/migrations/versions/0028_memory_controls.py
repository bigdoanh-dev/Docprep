"""Explicit learner notes, idempotent controls and durable forget barriers."""
from app.db import run_sql
revision='0028_memory_controls'
down_revision='0027_eval_delivery'


def upgrade():
    run_sql("""
    alter table learner add column memory_revision bigint not null default 0;
    alter table learner_context_memory alter column source_turn_id drop not null;
    alter table learner_context_memory add constraint memory_source_provenance check (
      source_turn_id is not null or coalesce((provenance->>'type'='explicit_note'
        and provenance->>'source'='authenticated_user_request'
        and provenance->>'source_operation_id' is not null),false));
    create unique index memory_explicit_active_key on learner_context_memory
      (learner_id,permission_epoch,module_id,(provenance->>'memory_key')) nulls not distinct
      where active and provenance->>'type'='explicit_note';
    create table learner_memory_operation (
      id uuid primary key,learner_id int not null references learner on delete cascade,
      request_key text not null,payload_hash text not null,action text not null,
      result jsonb not null default '{}',created_at timestamptz not null default clock_timestamp(),
      unique(learner_id,request_key));
    create table learner_memory_suppression (
      id uuid primary key,learner_id int not null references learner on delete cascade,
      module_id text references module on delete cascade,all_modules boolean not null default false,
      scope text not null check(scope in ('source','key','all')),
      source_turn_id uuid references ai_turn on delete cascade,memory_key text,cutoff_seq bigint,
      created_at timestamptz not null default clock_timestamp(),
      check ((scope='source' and source_turn_id is not null and memory_key is null)
          or (scope='key' and memory_key is not null and source_turn_id is null)
          or (scope='all' and memory_key is null and source_turn_id is null and cutoff_seq is not null)));
    create index memory_suppression_owner on learner_memory_suppression(learner_id,module_id,scope);
    create index memory_suppression_source on learner_memory_suppression(source_turn_id) where scope='source';
    """)


def downgrade():
    raise NotImplementedError('forward-only; never restore forgotten Memory automatically')

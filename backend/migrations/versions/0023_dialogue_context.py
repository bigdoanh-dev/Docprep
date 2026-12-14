"""Versioned service dialogue, fenced extractive summaries and authorized preferences."""
from app.db import run_sql

revision = '0023_context'
down_revision = '0022_turn_auth'


def upgrade():
    run_sql("""
    alter table learner add column if not exists context_epoch bigint not null default 1;
    alter table ai_turn add column if not exists user_message_id int references chat_message on delete set null;
    update ai_turn t set user_message_id=m.id from chat_message m
      where t.user_message_id is null and m.session_id=t.session_id and m.role='user'
        and m.created_at=t.created_at and
        (select count(*) from chat_message x where x.session_id=t.session_id and x.role='user'
          and x.created_at=t.created_at)=1;
    create table if not exists dialogue_state (
      session_id int primary key references chat_session on delete cascade,
      schema_version int not null, state_version bigint not null,
      permission_epoch bigint not null, data jsonb not null, updated_at timestamptz not null default now());
    create table if not exists conversation_summary (
      id uuid primary key, session_id int not null references chat_session on delete cascade,
      version bigint not null, base_version bigint not null,
      status text not null check(status in ('pending','running','ready','invalid','failed')),
      covered_turn_ids uuid[] not null, provenance jsonb not null,
      permission_epoch bigint not null, data jsonb not null default '{}',
      lease_token uuid, lease_until timestamptz, attempts int not null default 0,
      created_at timestamptz not null default now(), unique(session_id,version));
    create unique index if not exists summary_one_job on conversation_summary(session_id)
      where status in ('pending','running');
    create index if not exists summary_latest on conversation_summary(session_id,status,version desc);
    create table if not exists learner_context_memory (
      id uuid primary key, learner_id int not null references learner on delete cascade,
      module_id text references module on delete cascade,
      kind text not null check(kind in ('learner_statement','ai_claim','corpus_supported','known_incorrect',
        'learning_preference','assessment_evidence')),
      content text not null, provenance jsonb not null, permission_epoch bigint not null,
      source_turn_id uuid not null references ai_turn on delete cascade,
      active boolean not null default true, created_at timestamptz not null default now());
    create index if not exists learner_context_scope on learner_context_memory(learner_id,permission_epoch,active);
    create or replace function context_consent_changed() returns trigger language plpgsql
      security definer set search_path=public,pg_temp as $$
    declare lid int; k text;
    begin
      if TG_OP='DELETE' then lid:=OLD.learner_id; k:=OLD.kind;
      else lid:=NEW.learner_id; k:=NEW.kind; end if;
      if k in ('service','personalization') then
        perform pg_advisory_xact_lock(71103,lid);
        update learner set context_epoch=context_epoch+1 where id=lid;
        update conversation_summary set status='invalid',lease_token=null,lease_until=null
          where session_id in (select s.id from chat_session s join learner l on l.pseudonym_id=s.learner_pid
            where l.id=lid) and status<>'invalid';
        update learner_context_memory set active=false where learner_id=lid and active;
      end if;
      if TG_OP='DELETE' then return OLD; else return NEW; end if;
    end $$;
    revoke all on function context_consent_changed() from public;
    drop trigger if exists context_consent_change on consent_record;
    create trigger context_consent_change before insert or update or delete on consent_record
      for each row execute function context_consent_changed();
    """)


def downgrade():
    raise NotImplementedError('forward-only; restore into a separate database')

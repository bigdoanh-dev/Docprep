"""Budget accounting, private spans, release attestation and consent lifecycle."""
from app.db import run_sql
revision='0025_production'
down_revision='0024_terminal'


def upgrade():
    run_sql("""
    alter table ai_turn_event alter column created_at set default clock_timestamp();
    alter table ai_model_call add column if not exists task text,
      add column if not exists input_reserved bigint not null default 0,
      add column if not exists output_reserved bigint not null default 0,
      add column if not exists tokens_in bigint,add column if not exists tokens_out bigint,
      add column if not exists trace_id uuid,add column if not exists model_ref text,add column if not exists prompt_version text;
    create index if not exists ai_model_call_started on ai_model_call(started_at desc);
    create index if not exists ai_model_call_turn on ai_model_call(turn_id);
    alter table item_response add column if not exists assistance text not null default 'unknown';
    create table if not exists learner_profile_job (
      learner_id int primary key references learner on delete cascade,source_id int not null,
      status text not null default 'pending',attempts int not null default 0,
      lease_token uuid,lease_until timestamptz,next_attempt_at timestamptz not null default now(),error_code text);
    create index if not exists profile_job_pending on learner_profile_job(next_attempt_at,source_id) where status in ('pending','running');
    create table if not exists learner_topic_profile (
      learner_id int primary key references learner on delete cascade,source_id int not null,
      permission_epoch bigint not null,schema_version text not null,data jsonb not null,
      updated_at timestamptz not null default now());
    create or replace function observe_response_assistance() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    declare previous_at timestamptz;
    begin
      perform pg_advisory_xact_lock(71103,NEW.learner_id);
      select max(created_at) into previous_at from item_response where learner_id=NEW.learner_id and question_id=NEW.question_id;
      if exists(select 1 from ai_turn t where t.learner_id=NEW.learner_id and t.kind in ('hint','explain')
          and t.payload->>'question_id'=NEW.question_id and t.status='completed'
          and t.finished_at between coalesce(previous_at,'-infinity') and NEW.created_at)
        or exists(select 1 from chat_message m join chat_session s on s.id=m.session_id join learner l on l.pseudonym_id=s.learner_pid
          where l.id=NEW.learner_id and s.question_id=NEW.question_id and m.role='assistant'
          and m.created_at between coalesce(previous_at,'-infinity') and NEW.created_at) then
        NEW.assistance:='assisted';
      else NEW.assistance:='no_platform_hint';end if;
      return NEW;
    end $$;
    create or replace function enqueue_profile_refresh() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    begin
      insert into learner_profile_job(learner_id,source_id) values(NEW.learner_id,NEW.id)
        on conflict(learner_id) do update set source_id=greatest(learner_profile_job.source_id,excluded.source_id),
        status='pending',attempts=0,lease_token=null,lease_until=null,next_attempt_at=now(),error_code=null;
      return NEW;
    end $$;
    revoke all on function observe_response_assistance(),enqueue_profile_refresh() from public;
    drop trigger if exists response_assistance on item_response;
    create trigger response_assistance before insert on item_response for each row execute function observe_response_assistance();
    drop trigger if exists profile_refresh on item_response;
    create trigger profile_refresh after insert on item_response for each row execute function enqueue_profile_refresh();
    create index if not exists item_response_question_learner on item_response(question_id,learner_id,id);
    create or replace function invalidate_assessment_profile() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    declare qid text;
    begin
      if TG_TABLE_NAME='question' then qid:=NEW.id;
      elsif TG_OP='DELETE' then qid:=OLD.question_id;else qid:=NEW.question_id;end if;
      -- Job-before-cache order matches the consumer; label corrections cannot leave a stale profile readable.
      insert into learner_profile_job(learner_id,source_id)
        select learner_id,max(id) from item_response where question_id=qid group by learner_id
        on conflict(learner_id) do update set source_id=greatest(learner_profile_job.source_id,excluded.source_id),
        status='pending',attempts=0,lease_token=null,lease_until=null,next_attempt_at=now(),error_code=null;
      delete from learner_topic_profile where learner_id in(select learner_id from item_response where question_id=qid);
      if TG_OP='DELETE' then return OLD;else return NEW;end if;
    end $$;
    revoke all on function invalidate_assessment_profile() from public;
    drop trigger if exists profile_label_changed on question_bloom_label;
    create trigger profile_label_changed after insert or update or delete on question_bloom_label
      for each row execute function invalidate_assessment_profile();
    drop trigger if exists profile_question_changed on question;
    create trigger profile_question_changed after update of bloom_level_6,bloom_level,competency_code on question
      for each row execute function invalidate_assessment_profile();
    create table if not exists ai_stage_span (
      id bigint generated always as identity primary key,turn_id uuid not null references ai_turn on delete cascade,
      trace_id uuid,stage text not null,elapsed_ms double precision not null check(elapsed_ms>=0),
      outcome text not null,metadata jsonb not null default '{}',created_at timestamptz not null default now());
    create index if not exists ai_span_turn on ai_stage_span(turn_id,id);
    create index if not exists ai_span_retention on ai_stage_span(created_at);
    create table if not exists ai_circuit (
      resource text primary key,failures int not null default 0,open_until timestamptz,
      probe_turn uuid,probe_until timestamptz,updated_at timestamptz not null default now());
    create table if not exists corpus_evaluation (
      release_id uuid primary key references corpus_release on delete cascade,
      manifest_sha256 text not null,policy_version text not null,dataset_sha256 text not null,
      report jsonb not null,reviewer_ref text not null,created_at timestamptz not null default now());
    alter table consent_record add column if not exists policy_version text not null default 'legacy-unversioned',
      add column if not exists updated_at timestamptz not null default now();
    create or replace function consent_touch() returns trigger language plpgsql as $$
      begin NEW.updated_at:=clock_timestamp();return NEW;end $$;
    drop trigger if exists consent_touch on consent_record;
    create trigger consent_touch before update on consent_record for each row execute function consent_touch();
    create table if not exists consent_audit (
      id bigint generated always as identity primary key,learner_id int not null references learner on delete cascade,
      consent_record_id int not null,purpose text not null,version text not null,policy_version text not null,
      action text not null,changed_at timestamptz not null default clock_timestamp());
    create index if not exists consent_audit_owner on consent_audit(learner_id,id);
    create table if not exists data_lifecycle_job (
      id bigint generated always as identity primary key,learner_id int not null references learner on delete cascade,
      consent_record_id int not null unique,revoked_epoch bigint not null,
      purpose text not null default 'personalization',policy_version text not null,
      status text not null default 'pending' check(status in ('pending','running','done','failed')),
      attempts int not null default 0,lease_token uuid,lease_until timestamptz,
      next_attempt_at timestamptz not null default now(),error_code text,
      created_at timestamptz not null default now(),completed_at timestamptz);
    create index if not exists lifecycle_job_pending on data_lifecycle_job(next_attempt_at,id) where status in ('pending','running');
    create or replace function consent_lifecycle_audit() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    declare r consent_record; action_name text;
    begin
      if TG_OP='DELETE' then r:=OLD; else r:=NEW; end if;
      if TG_OP='INSERT' then action_name:='granted';
      elsif TG_OP='DELETE' then action_name:='deleted';
      elsif OLD.withdrawn_at is null and NEW.withdrawn_at is not null then action_name:='withdrawn';
      else action_name:='updated'; end if;
      -- On account erase the learner FK cascades this private audit, no orphan identities.
      if exists(select 1 from learner where id=r.learner_id) then
        insert into consent_audit(learner_id,consent_record_id,purpose,version,policy_version,action)
          values(r.learner_id,r.id,r.kind,r.version,r.policy_version,action_name);
        if r.kind='personalization' and (action_name='withdrawn' or (TG_OP='DELETE' and OLD.withdrawn_at is null)) then
          insert into data_lifecycle_job(learner_id,consent_record_id,revoked_epoch,policy_version)
            select r.learner_id,r.id,context_epoch,r.policy_version from learner where id=r.learner_id
            on conflict(consent_record_id) do nothing;
        end if;
      end if;
      if TG_OP='DELETE' then return OLD; end if;
      NEW.updated_at:=clock_timestamp();return NEW;
    end $$;
    revoke all on function consent_lifecycle_audit() from public;
    drop trigger if exists z_consent_audit on consent_record;
    create trigger z_consent_audit after insert or update or delete on consent_record
      for each row execute function consent_lifecycle_audit();
    """)


def downgrade():
    raise NotImplementedError('forward-only; restore to a separate approved database')

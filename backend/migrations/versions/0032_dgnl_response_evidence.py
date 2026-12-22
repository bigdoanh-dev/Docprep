"""Record DGNL evidence fields on item_response via observe_response_assistance()."""
from app.db import run_sql

revision = "0032_dgnl_response_evidence"
down_revision = "0031_chat_competency_code"


def upgrade():
    run_sql("""
    alter table item_response
      add column if not exists prior_exposure text not null default 'unknown',
      add column if not exists history_coverage text not null default 'unknown',
      add column if not exists support_log_status text not null default 'unknown',
      add column if not exists support_events jsonb not null default '[]'::jsonb;

    alter table item_response drop constraint if exists item_response_prior_exposure_check;
    alter table item_response add constraint item_response_prior_exposure_check
      check (prior_exposure in ('none_known', 'known', 'unknown'));

    alter table item_response drop constraint if exists item_response_history_coverage_check;
    alter table item_response add constraint item_response_history_coverage_check
      check (history_coverage in ('complete', 'partial', 'unknown'));

    alter table item_response drop constraint if exists item_response_support_log_status_check;
    alter table item_response add constraint item_response_support_log_status_check
      check (support_log_status in ('complete', 'partial', 'unknown'));

    alter table item_response drop constraint if exists item_response_support_events_check;
    alter table item_response add constraint item_response_support_events_check
      check (jsonb_typeof(support_events) = 'array');

    -- Deterministically backfill pre-0032 rows without fabricating unknown assistance logs.
    update item_response r
       set prior_exposure = case
             when exists (
               select 1 from item_response prev
                where prev.learner_id = r.learner_id
                  and prev.question_id = r.question_id
                  and (prev.created_at < r.created_at or (prev.created_at = r.created_at and prev.id < r.id))
             ) then 'known'
             else 'none_known'
           end,
           history_coverage = 'complete',
           support_log_status = case
             when r.assistance in ('no_platform_hint', 'assisted') then 'complete'
             else r.support_log_status
           end,
           support_events = case
             when r.assistance = 'assisted' and jsonb_array_length(r.support_events) = 0 then
               jsonb_build_array(
                 jsonb_build_object(
                   'kind', 'hint',
                   'at', to_char(r.created_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
                 )
               )
             else r.support_events
           end
     where r.prior_exposure = 'unknown' and r.history_coverage = 'unknown';

    create or replace function observe_response_assistance() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    declare
      previous_at timestamptz;
      observed_events jsonb;
    begin
      perform pg_advisory_xact_lock(71103, NEW.learner_id);
      select max(created_at) into previous_at
        from item_response
       where learner_id = NEW.learner_id
         and question_id = NEW.question_id
         and created_at <= NEW.created_at;

      if NEW.prior_exposure = 'unknown' then
        NEW.prior_exposure := case when previous_at is not null then 'known' else 'none_known' end;
      end if;
      if NEW.history_coverage = 'unknown' then
        NEW.history_coverage := 'complete';
      end if;

      select coalesce(
        jsonb_agg(
          jsonb_build_object(
            'kind', 'hint',
            'at', to_char(at_ts at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
          )
          order by at_ts
        ),
        '[]'::jsonb
      )
      into observed_events
      from (
        select t.finished_at as at_ts
          from ai_turn t
         where t.learner_id = NEW.learner_id
           and t.kind in ('hint', 'explain')
           and t.payload->>'question_id' = NEW.question_id
           and t.status = 'completed'
           and t.finished_at between coalesce(previous_at, '-infinity') and NEW.created_at
        union all
        select m.created_at as at_ts
          from chat_message m
          join chat_session s on s.id = m.session_id
          join learner l on l.pseudonym_id = s.learner_pid
         where l.id = NEW.learner_id
           and s.question_id = NEW.question_id
           and m.role = 'assistant'
           and (m.ai_turn_id is null or not exists (
                 select 1 from ai_turn t2
                  where t2.id = m.ai_turn_id
                    and t2.kind in ('hint', 'explain')
                    and t2.status = 'completed'
               ))
           and m.created_at between coalesce(previous_at, '-infinity') and NEW.created_at
      ) ev;

      if jsonb_array_length(observed_events) > 0 then
        NEW.assistance := 'assisted';
        if NEW.support_events is null or jsonb_array_length(NEW.support_events) = 0 then
          NEW.support_events := observed_events;
        end if;
      elsif NEW.support_events is not null and jsonb_array_length(NEW.support_events) > 0 then
        NEW.assistance := 'assisted';
      else
        NEW.assistance := 'no_platform_hint';
      end if;

      if NEW.support_log_status = 'unknown' then
        NEW.support_log_status := 'complete';
      end if;

      return NEW;
    end $$;

    revoke all on function observe_response_assistance() from public;
    drop trigger if exists response_assistance on item_response;
    create trigger response_assistance before insert on item_response
      for each row execute function observe_response_assistance();
    """)


def downgrade():
    run_sql("""
    create or replace function observe_response_assistance() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    declare previous_at timestamptz;
    begin
      perform pg_advisory_xact_lock(71103, NEW.learner_id);
      select max(created_at) into previous_at
        from item_response
       where learner_id = NEW.learner_id
         and question_id = NEW.question_id
         and created_at <= NEW.created_at;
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
    revoke all on function observe_response_assistance() from public;
    alter table item_response
      drop column if exists support_events,
      drop column if exists support_log_status,
      drop column if exists history_coverage,
      drop column if exists prior_exposure;
    """)

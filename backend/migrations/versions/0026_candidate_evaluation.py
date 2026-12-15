"""Separate private evaluation ledger turns; cannot queue or carry learner data."""
from app.db import run_sql
revision='0026_evaluation'
down_revision='0025_production'


def upgrade():
    run_sql("""
    alter table ai_turn drop constraint ai_turn_kind_check;
    alter table ai_turn drop constraint ai_turn_check;
    alter table ai_turn add constraint ai_turn_kind_check check (kind in ('chat','explain','hint','index','evaluation'));
    alter table ai_turn add constraint ai_turn_check check (
      (kind='index' and learner_id is null and session_id is null)
      or (kind='evaluation' and learner_id is null and session_id is null
          and route='internal:candidate-evaluation' and status<>'queued'
          and payload @> '{"evaluation_only":true}'::jsonb)
      or (kind not in ('index','evaluation') and learner_id is not null));
    create function evaluation_no_delivery() returns trigger language plpgsql as $$
    begin
      if exists(select 1 from ai_turn where id=(to_jsonb(NEW)->>TG_ARGV[0])::uuid and kind='evaluation') then
        raise exception 'evaluation_cannot_deliver';
      end if;
      return NEW;
    end $$;
    create trigger evaluation_no_outbox before insert or update on ai_outbox
      for each row execute function evaluation_no_delivery('turn_id');
    create trigger evaluation_no_message before insert or update on chat_message
      for each row execute function evaluation_no_delivery('ai_turn_id');
    """)


def downgrade():
    raise NotImplementedError('forward-only; restore into a separate database')

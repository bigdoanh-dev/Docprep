"""Private evaluation turns never emit Chat delivery events, including SQL recovery."""
from app.db import run_sql
revision='0027_eval_delivery'
down_revision='0026_evaluation'

def upgrade():
    run_sql("""
    create function evaluation_no_chat_event() returns trigger language plpgsql as $$
    begin
      if exists(select 1 from ai_turn where id=NEW.turn_id and kind='evaluation') then
        return null;
      end if;
      return NEW;
    end $$;
    create trigger evaluation_no_chat_event before insert or update on ai_turn_event
      for each row execute function evaluation_no_chat_event();
    revoke all on function evaluation_no_chat_event() from public;
    """)

def downgrade():
    raise NotImplementedError('forward-only; historical events preserved')

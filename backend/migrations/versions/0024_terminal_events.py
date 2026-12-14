"""Durable ordered turn events; terminal publication is part of the result transaction."""
from app.db import run_sql
revision = '0024_terminal'
down_revision = '0023_context'

def upgrade():
    run_sql("""
    -- Row locks need UPDATE privilege. Keep publication read-only for Chat by exposing
    -- this narrow definer function rather than granting UPDATE on corpus_release.
    create or replace function corpus_release_guard(requested_version text) returns table(trust text,status text)
      language sql security definer set search_path=public,pg_temp as $$
        select r.trust,r.status from corpus_release r where r.version=requested_version for share
      $$;
    revoke all on function corpus_release_guard(text) from public;
    alter table ai_turn add column if not exists event_seq bigint not null default 0;
    create table if not exists ai_turn_event (
      turn_id uuid not null references ai_turn on delete cascade,
      seq bigint not null, event text not null check(event in ('status','answer','final')),
      data jsonb not null default '{}', created_at timestamptz not null default now(),
      primary key(turn_id,seq));
    create table if not exists ai_memory_job (
      source_turn_id uuid primary key references ai_turn on delete cascade,
      state_version bigint not null,permission_epoch bigint not null,extractor_version text not null,
      status text not null default 'pending' check(status in ('pending','running','done','skipped','failed')),
      attempts int not null default 0,lease_token uuid,lease_until timestamptz,
      next_attempt_at timestamptz not null default now(),error_code text,
      created_at timestamptz not null default now());
    create index if not exists ai_memory_job_pending on ai_memory_job(next_attempt_at,created_at)
      where status in ('pending','running');
    create or replace function ai_accepted_event() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    begin
      update ai_turn set event_seq=1 where id=new.id;
      insert into ai_turn_event(turn_id,seq,event,data) values(new.id,1,'status',
        jsonb_build_object('status','accepted','turn_id',new.id::text));
      return new;
    end $$;
    drop trigger if exists ai_accepted_event on ai_turn;
    create trigger ai_accepted_event after insert on ai_turn for each row execute function ai_accepted_event();
    create or replace function ai_terminal_events() returns trigger language plpgsql security definer
      set search_path=public,pg_temp as $$
    begin
      if new.status in ('completed','failed','cancelled','interrupted') and old.status in ('queued','running') then
        if new.status='completed' then
          new.event_seq:=new.event_seq+1;
          insert into ai_turn_event(turn_id,seq,event) values(new.id,new.event_seq,'answer');
        end if;
        new.event_seq:=new.event_seq+1;
        insert into ai_turn_event(turn_id,seq,event) values(new.id,new.event_seq,'final');
      end if;
      return new;
    end $$;
    revoke all on function ai_accepted_event() from public;
    revoke all on function ai_terminal_events() from public;
    drop trigger if exists ai_terminal_events on ai_turn;
    create trigger ai_terminal_events before update of status on ai_turn
      for each row execute function ai_terminal_events();
    """)

def downgrade():
    raise NotImplementedError('forward-only')

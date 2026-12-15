"""Phase 1 durable request identity, authorization provenance and bounded dispatch.

Upgrade the published legacy Memory chain through its non-destructive bridge.
Existing legacy revisions are retained; no deployed revision is rewritten.
"""
from app.db import run_sql

revision = "0022_turn_auth"
down_revision = "0023_aiv2_bridge"


def upgrade():
    run_sql("""
    alter table chat_session add column if not exists state_version bigint not null default 0;
    alter table ai_turn add column if not exists client_message_id uuid,
      add column if not exists depends_on_turn uuid references ai_turn on delete set null,
      add column if not exists attempt int not null default 0,
      add column if not exists available_at timestamptz not null default now(),
      add column if not exists context jsonb not null default '{}';
    create unique index if not exists ai_turn_client_message on ai_turn(learner_id,client_message_id)
      where client_message_id is not null;
    drop index if exists ai_turn_one_active;
    create unique index if not exists ai_turn_one_running on ai_turn(learner_id) where status='running';
    create index if not exists ai_turn_session_order on ai_turn(session_id,seq);
    create index if not exists ai_turn_learner_created on ai_turn(learner_id,created_at);
    alter table ai_outbox add column if not exists attempts int not null default 0,
      add column if not exists next_attempt_at timestamptz not null default now(),
      add column if not exists last_error text;
    """)


def downgrade():
    raise NotImplementedError("forward-only; restore into a separate database")

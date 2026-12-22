"""Store resolved routing.competency_code directly on chat_message for learning analytics."""
from app.db import run_sql

revision = "0031_chat_competency_code"
down_revision = "0030_internal_issue_nodes"


def upgrade():
    run_sql("""
    alter table chat_message add column if not exists competency_code text;
    create index if not exists chat_message_competency_idx
      on chat_message (competency_code) where competency_code is not null;
    update chat_message
       set competency_code = teaching->'routing'->>'competency_code'
     where competency_code is null
       and teaching is not null
       and coalesce(teaching->'routing'->>'competency_code', '') <> '';
    """)


def downgrade():
    run_sql("""
    drop index if exists chat_message_competency_idx;
    alter table chat_message drop column if exists competency_code;
    """)

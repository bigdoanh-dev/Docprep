"""Business-owned imported assessment snapshots; Chat can only read them."""
from app.db import run_sql

revision = "0022"
down_revision = "0021"


def upgrade():
    run_sql("""
    create table if not exists learner_teaching_profile (
      learner_id bigint primary key references learner(id) on delete cascade,
      profiles jsonb not null check (jsonb_typeof(profiles) = 'object'),
      source text not null check (source in ('imported_demo', 'business')),
      updated_at timestamptz not null
    );
    alter table chat_message add column if not exists teaching jsonb;
    """)


def downgrade():
    raise NotImplementedError("forward-only")

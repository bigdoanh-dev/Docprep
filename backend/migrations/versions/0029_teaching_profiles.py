"""Reconcile BE2 teaching snapshots after Memory migrations; preserve either branch's data.

BE2 previously recorded revision 0022 for this additive schema. Memory recorded
the same revision for different tables. Reapply IF NOT EXISTS at the shared head
so databases already at the Memory head receive these tables too.
"""
from app.db import run_sql

revision = "0029_teaching_profiles"
down_revision = "0028_memory_controls"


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

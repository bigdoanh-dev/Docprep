"""Fence background memory jobs and retain per-turn validation diagnostics."""
from app.db import run_sql

revision = "0023"
down_revision = "0022_reconcile_memory"


def upgrade():
    run_sql("""
        alter table memory_outbox drop constraint memory_outbox_status_check;
        alter table memory_outbox add check (status in ('pending','running','done','skipped','failed'));
        alter table memory_outbox add column lease_token uuid, add column available_at timestamptz not null default now();
        alter table chat_message add column validation_report jsonb;
    """)


def downgrade():
    raise NotImplementedError("forward-only")

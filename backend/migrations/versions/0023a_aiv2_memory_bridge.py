"""Preserve legacy dialogue snapshots before introducing the AIv2 state contract.

No learner history is promoted into a new consent epoch or medical evidence.
Original messages and old Memory records remain available for explicit review.
"""
from app.db import run_sql

revision = "0023_aiv2_bridge"
down_revision = "0023"


def upgrade():
    run_sql("""
    do $$
    begin
      if to_regclass('public.dialogue_state') is not null and not exists (
        select 1 from information_schema.columns where table_schema='public'
        and table_name='dialogue_state' and column_name='schema_version'
      ) then
        if to_regclass('public.dialogue_state_legacy_v1') is not null then
          raise exception 'legacy_dialogue_archive_already_exists';
        end if;
        alter table dialogue_state rename to dialogue_state_legacy_v1;
      end if;
    end $$;
    """)


def downgrade():
    raise NotImplementedError("forward-only; retain the legacy archive and restore separately")

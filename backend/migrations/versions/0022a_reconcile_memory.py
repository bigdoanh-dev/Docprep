"""Repair the divergent 0022 schemas before Memory's dependent 0023 migration.

Existing BE2 databases have teaching profiles, not legacy Memory tables. Existing
Memory databases already have them. Fresh databases run Memory's original 0022.
Do not stamp revisions or rewrite any existing teaching/memory/user records.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from alembic import op
from app.db import run_sql

revision = '0022_reconcile_memory'
down_revision = '0022'


def upgrade():
    if op.get_bind().exec_driver_sql("select to_regclass('public.memory_outbox')").scalar() is None:
        spec = spec_from_file_location('legacy_memory_schema', Path(__file__).with_name('0022_multiturn_memory.py'))
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        run_sql(module.SQL)


def downgrade():
    raise NotImplementedError('forward-only')

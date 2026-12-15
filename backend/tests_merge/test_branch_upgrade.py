"""Upgrade either published 0022 lineage using a dedicated disposable database."""
import importlib.util
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from alembic import command
from psycopg.types.json import Jsonb
import pytest

from app.db import _alembic_config, connect, head_revision, migrate


@pytest.fixture
def url():
    value = os.environ.get('MERGE_MIGRATION_TEST_DATABASE_URL', '')
    if not value or urlsplit(value).path != '/merge_upgrade_test' or value == os.environ.get('DATABASE_URL'):
        pytest.fail('Set a separate MERGE_MIGRATION_TEST_DATABASE_URL named merge_upgrade_test')
    with connect(value) as conn:
        conn.execute('drop schema if exists public cascade; create schema public')
    return value


def test_upgrade_be2_0022_preserves_attached_profiles_and_messages(url):
    command.upgrade(_alembic_config(url), '0021')
    # Reproduce the additive teaching schema originally shipped as BE2's 0022.
    path = Path(__file__).resolve().parents[1] / 'migrations/versions/0029_teaching_profiles.py'
    spec = importlib.util.spec_from_file_location('teaching_schema', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    statements = []
    module.run_sql = statements.append
    module.upgrade()
    data = {'learningProfile': {'topics': [{'topicId': 'sang-loc', 'estimatedBloomLevel': 'B4'}]},
            'mockExamProfile': {'topics': [{'topicId': 'sang-loc', 'estimatedBloomLevel': 'B2'}]}}
    with connect(url) as conn:
        for sql in statements:
            conn.execute(sql)
        lid = conn.execute("insert into learner(pseudonym_id,exam_date) values('HV-MERGE','2027-03-15') returning id").fetchone()['id']
        sid = conn.execute("insert into chat_session(learner_pid,title) values('HV-MERGE','Before merge') returning id").fetchone()['id']
        conn.execute("insert into learner_teaching_profile values(%s,%s,'imported_demo',now())", (lid, Jsonb(data)))
        mid = conn.execute("insert into chat_message(session_id,role,text,teaching) values(%s,'assistant','Original answer',%s) returning id",
                           (sid, Jsonb({'bloom': 'B2'}))).fetchone()['id']
        assert conn.execute("select to_regclass('public.memory_outbox') t").fetchone()['t'] is None
    command.stamp(_alembic_config(url), '0022')
    migrate(url)
    migrate(url)
    with connect(url) as conn:
        assert conn.execute('select profiles from learner_teaching_profile where learner_id=%s', (lid,)).fetchone()['profiles'] == data
        assert conn.execute('select text,teaching from chat_message where id=%s', (mid,)).fetchone() == {'text': 'Original answer', 'teaching': {'bloom': 'B2'}}
        assert conn.execute("select to_regclass('public.learner_context_memory') t").fetchone()['t']
        assert conn.execute("select to_regclass('public.learner_memory_suppression') t").fetchone()['t']
        assert conn.execute('select version_num from alembic_version').fetchone()['version_num'] == head_revision()


def test_upgrade_memory_head_adds_teaching_without_losing_legacy_memory(url):
    command.upgrade(_alembic_config(url), '0028_memory_controls')
    ident = uuid4()
    with connect(url) as conn:
        assert conn.execute("select to_regclass('public.learner_teaching_profile') t").fetchone()['t'] is None
        lid = conn.execute("insert into learner(pseudonym_id,exam_date) values('HV-MEMORY','2027-03-15') returning id").fetchone()['id']
        conn.execute("""insert into learner_memory(id,learner_id,memory_type,purpose,semantic_key,content,content_unaccented)
            values(%s,%s,'learning_preference','personalization_preference','demo','Original preference','Original preference')""", (ident, lid))
    migrate(url)
    migrate(url)
    with connect(url) as conn:
        assert conn.execute('select content from learner_memory where id=%s', (ident,)).fetchone()['content'] == 'Original preference'
        assert conn.execute("select to_regclass('public.learner_teaching_profile') t").fetchone()['t']
        assert conn.execute("select column_name from information_schema.columns where table_name='chat_message' and column_name='teaching'").fetchone()
        assert conn.execute('select version_num from alembic_version').fetchone()['version_num'] == head_revision()

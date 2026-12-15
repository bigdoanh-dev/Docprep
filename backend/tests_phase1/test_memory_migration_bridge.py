"""Upgrade the published legacy branch in a separately named disposable database."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
import psycopg
import pytest
from alembic import command
from app.db import connect, _alembic_config, head_revision
from app.errors import ApiError
from app.chat import lifecycle
from app.repo import dialogue


@pytest.fixture
def upgraded_legacy():
    url=os.environ.get('MEMORY_MIGRATION_TEST_DATABASE_URL','')
    parsed=urlsplit(url)
    if os.environ.get('APP_ENV')!='test' or parsed.hostname not in ('127.0.0.1','localhost') or parsed.path!='/memory_upgrade_test':
        pytest.skip('Requires explicit isolated local memory_upgrade_test database')
    with connect(url) as c:
        c.execute('drop schema if exists public cascade; create schema public')
    command.upgrade(_alembic_config(url),'0023')
    fixtures=[]
    with connect(url) as c:
        for number in (1,2):
            pid=f'HV-LEGACY-{number}'
            lid=c.execute('insert into learner(pseudonym_id,exam_date) values(%s,%s) returning id',(pid,'2027-03-15')).fetchone()['id']
            sid=c.execute('insert into chat_session(learner_pid,title) values(%s,%s) returning id',(pid,'Legacy synthetic')).fetchone()['id']
            uid=c.execute("insert into chat_message(session_id,role,text) values(%s,'user','Chủ đề thử nghiệm') returning id",(sid,)).fetchone()['id']
            tid=uuid4()
            c.execute("""insert into ai_turn(id,learner_id,session_id,kind,route,idempotency_key,payload_hash,payload,status,queue_deadline,deadline_at)
                values(%s,%s,%s,'chat','legacy:test',%s,'test','{}','completed',now(),now())""",(tid,lid,sid,str(tid)))
            c.execute("insert into chat_message(session_id,role,text,ai_turn_id,state) values(%s,'assistant','Legacy synthetic response',%s,'answered')",(sid,tid))
            c.execute("insert into dialogue_state(session_id,active_topic) values(%s,'Legacy synthetic topic')",(sid,))
            mid=uuid4()
            c.execute("""insert into learner_memory(id,learner_id,memory_type,purpose,semantic_key,content,content_unaccented,source_session_id)
                values(%s,%s,'learning_preference','personalization_preference','test','Tôi thích câu trả lời ngắn','Toi thich cau tra loi ngan',%s)""",(mid,lid,sid))
            c.execute("""insert into session_summary(session_id,version,structured_summary) values(%s,1,'{}')""",(sid,))
            c.execute("""insert into memory_outbox(job_type,learner_id,session_id,idempotency_key,expected_epoch,payload)
                values('remember',%s,%s,%s,1,'{}')""",(lid,sid,str(uuid4())))
            fixtures.append((lid,sid,uid,tid,mid))
    command.upgrade(_alembic_config(url),'head')
    with connect(url) as c:
        c.execute((Path(__file__).resolve().parents[2]/'deploy/grants.sql').read_text())
    return url,fixtures


def test_legacy_upgrade_preserves_originals_and_archives_state(upgraded_legacy):
    url,fixtures=upgraded_legacy
    with connect(url) as c:
        assert c.execute('select version_num from alembic_version').fetchone()['version_num']==head_revision()
        assert c.execute('select count(*) n from dialogue_state_legacy_v1').fetchone()['n']==2
        assert c.execute('select count(*) n from dialogue_state').fetchone()['n']==0
        assert c.execute('select count(*) n from learner_memory').fetchone()['n']==2
        assert c.execute('select count(*) n from learner_context_memory').fetchone()['n']==0
        assert c.execute('select count(*) n from chat_message').fetchone()['n']==4
    command.upgrade(_alembic_config(url),'head')  # repeated migration must remain a no-op


def test_linked_legacy_turn_cannot_invent_authorization(upgraded_legacy):
    url,fixtures=upgraded_legacy;lid,sid,uid,tid,_=fixtures[0]
    with connect(url) as c:
        c.execute('update ai_turn set user_message_id=%s where id=%s',(uid,tid))
        with pytest.raises(ApiError) as error:dialogue.catalogue(c,lid,sid)
        assert error.value.code=='context_legacy_history_unlinked'
        c.execute('set local role phase_business')
        with c.transaction():
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with c.transaction():c.execute('select content from learner_memory')


def test_withdrawal_cleanup_erases_only_owned_legacy_derivatives(upgraded_legacy):
    url,fixtures=upgraded_legacy;lid,sid,*_=fixtures[0];other=fixtures[1][0]
    with connect(url) as c:
        c.execute('set local role phase_chat')
        lifecycle._erase_legacy_memory(c,lid)
        c.execute('reset role')
        assert c.execute('select count(*) n from learner_memory where learner_id=%s',(lid,)).fetchone()['n']==0
        assert c.execute('select count(*) n from learner_memory where learner_id=%s',(other,)).fetchone()['n']==1
        assert c.execute('select count(*) n from dialogue_state_legacy_v1 where session_id=%s',(sid,)).fetchone()['n']==0
        assert c.execute('select count(*) n from chat_message where session_id=%s',(sid,)).fetchone()['n']==2
        assert c.execute("select status from memory_outbox where learner_id=%s",(lid,)).fetchone()['status']=='skipped'

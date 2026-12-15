"""Stage 8: PostgreSQL event log is authoritative; no external model is contacted."""
import threading
import time
from uuid import uuid4
import pytest
from app.db import connect
from app.repo import turns, corpus
from app.content import publication
from psycopg.types.json import Jsonb
from .test_runtime import ask, parse
from .test_recovery import enqueue, stop_claims
from .test_corpus_publication import package


def test_completed_before_subscribe_and_redis_erasure(world):
    _,clients,_,url=world
    response=ask(clients[0]);tid=response.headers['x-turn-id']
    assert parse(response)[-1][1]['turn_status']=='completed'
    clients[0].app.state.admission.purge(tid)
    with connect(url) as conn:
        events=turns.events(conn,tid,0)
        assert [e['event'] for e in events][-2:]==['answer','final']
        assert len({e['seq'] for e in events})==len(events)
        assert all(set(e['data'])<= {'status','turn_id'} for e in events)
    replay=clients[1].get(f'/v1/chat/turns/{tid}/events')
    assert parse(replay)[-2:]==parse(response)[-2:]
    answer_seq=next(e['seq'] for e in events if e['event']=='answer')
    resumed=clients[1].get(f'/v1/chat/turns/{tid}/events',headers={'Last-Event-ID':f'{answer_seq}-0'})
    assert [name for name,_ in parse(resumed)]==['final']
    snapshot=clients[1].get(f'/v1/chat/turns/{tid}').json()
    assert snapshot['result']['answer']==parse(response)[-2][1]
    assert not any(k.startswith('_') for k in snapshot['result'])


def test_rollback_discards_terminal_events_and_duplicate_terminal_is_noop(world):
    stop_claims(world);tid=enqueue(world)['id'];url=world[3]
    with connect(url) as conn:
        with pytest.raises(RuntimeError):
            with conn.transaction():
                turns.failure(conn,tid,'failed','ai_failed','Thử nghiệm rollback')
                raise RuntimeError('rollback')
        assert turns.get(conn,tid)['status']=='queued'
        assert not any(e['event']=='final' for e in turns.events(conn,tid,0))
        turns.failure(conn,tid,'cancelled','ai_cancelled','Đã hủy')
        turns.failure(conn,tid,'failed','ai_failed','Không được ghi đè')
        assert turns.get(conn,tid)['status']=='cancelled'
        assert [e['event'] for e in turns.events(conn,tid,0)].count('final')==1
        assert conn.execute('select count(*) as n from chat_message where ai_turn_id=%s and role=\'assistant\'',(tid,)).fetchone()['n']==0


def test_progress_is_allowlisted_fenced_and_never_after_terminal(world):
    stop_claims(world);t=enqueue(world);url=world[3]
    with connect(url) as conn:
        conn.execute("update ai_turn set status='running',owner='test',fence=5,heartbeat_at=now() where id=%s",(t['id'],))
        turns.progress(conn,t['id'],4,'retrieving')
        turns.progress(conn,t['id'],5,'private prompt and memory')
        turns.progress(conn,t['id'],5,'retrieving')
        turns.failure(conn,t['id'],'cancelled','ai_cancelled','Đã hủy',5)
        turns.progress(conn,t['id'],5,'generating')
        statuses=[e['data']['status'] for e in turns.events(conn,t['id'],0) if e['event']=='status']
        assert statuses==['accepted','retrieving']


def test_direct_release_revoke_serializes_with_precommit_read_lock(world):
    url=world[3];entered=threading.Event();done=threading.Event()
    with connect(url) as conn:
        publication.publish(conn,package(conn,'stage8-race'),'test')
        publication.activate(conn,'stage8-race','test','test')
    def revoke():
        with connect(url) as conn:
            entered.set()
            conn.execute("update corpus_release set status='revoked' where version='stage8-race'")
        done.set()
    with connect(url) as conn:
        corpus.recheck(conn,'stage8-race',lock=True)
        thread=threading.Thread(target=revoke);thread.start()
        assert entered.wait(2)
        assert not done.wait(.15)
    thread.join(3);assert done.is_set()
    with connect(url) as conn:
        with pytest.raises(Exception,match='corpus_revoked'):
            corpus.recheck(conn,'stage8-race',lock=True)


def test_revoked_completed_release_blocks_snapshot_sse_and_history(world):
    _,clients,_,url=world
    with connect(url) as conn:
        publication.publish(conn,package(conn,'stage8-read'),'test')
        publication.activate(conn,'stage8-read','test','test')
    response=ask(clients[0]);tid=response.headers['x-turn-id']
    assert parse(response)[-1][1]['turn_status']=='completed'
    with connect(url) as conn:
        sid=turns.get(conn,tid)['session_id']
        conn.execute("update corpus_release set status='revoked' where version='stage8-read'")
    assert clients[1].get(f'/v1/chat/turns/{tid}').status_code==409
    stream=parse(clients[1].get(f'/v1/chat/turns/{tid}/events'))
    assert not any(e=='answer' for e,_ in stream)
    assert stream[-1][1]['error']['code']=='corpus_revoked'
    history=clients[1].get(f'/v1/chat/sessions/{sid}/messages').json()['items']
    assert next(x for x in history if x['role']=='assistant')['notice']=='result_unavailable'

from .test_turn_orchestration import paused, submit, claim, row
from app.repo import consent
from app.config import settings
from app.chat import pipeline
from app.chat.worker import utcnow


def test_completed_personalized_result_not_republished_after_withdrawal(paused):
    world,learner,sid=paused
    with connect(world[3]) as conn:
        consent.give(conn,learner['id'],'personalization',settings()['consent']['version'],utcnow())
    t=submit(paused,key='withdraw-after');worker,current=claim(paused);worker.run(current)
    assert row(paused,t['id'])['status']=='completed'
    with connect(world[3]) as conn:
        consent.withdraw(conn,learner['id'],'personalization',utcnow())
    c=world[1][0]
    assert c.get(f"/v1/chat/turns/{t['id']}").status_code==409
    events=parse(c.get(f"/v1/chat/turns/{t['id']}/events"))
    assert not any(k=='answer' for k,_ in events)
    assert events[-1][1]['error']['code']=='consent_changed'
    history=c.get(f'/v1/chat/sessions/{sid}/messages').json()['items']
    assert next(m for m in history if m['role']=='assistant')['notice']=='result_unavailable'


@pytest.mark.parametrize('boundary',['lease','state','deadline'])
def test_last_validation_rolls_back_answer_and_state(paused,monkeypatch,boundary):
    world,learner,sid=paused
    t=submit(paused,key='late-'+boundary);worker,current=claim(paused)
    original=worker.check;calls=0
    def check(turn):
        nonlocal calls
        original(turn)
        calls+=1
        # A controlled generator below has no calls; the second check is immediately precommit.
        if calls==2:
            with connect(world[3]) as conn:
                if boundary=='lease':conn.execute("update ai_turn set heartbeat_at=now()-interval '1 minute' where id=%s",(turn['id'],))
                if boundary=='deadline':conn.execute("update ai_turn set deadline_at=now()-interval '1 second' where id=%s",(turn['id'],))
                if boundary=='state':conn.execute('update chat_session set state_version=state_version+1 where id=%s',(sid,))
    monkeypatch.setattr(worker,'check',check)
    monkeypatch.setattr(pipeline,'generate',lambda *a:iter([('done',pipeline.ChatOutcome('answered','Nội dung kiểm thử.',[],[]))]))
    worker.run(current)
    with connect(world[3]) as conn:
        saved=turns.get(conn,t['id']);assert saved['status']=='failed'
        assert saved['error']['code']==('turn_state_changed' if boundary=='state' else 'ai_timeout')
        assert conn.execute("select count(*) n from chat_message where ai_turn_id=%s and role='assistant'",(t['id'],)).fetchone()['n']==0
        assert [e['event'] for e in turns.events(conn,t['id'],0)][-1]=='final'
        assert not any(e['event']=='answer' for e in turns.events(conn,t['id'],0))


def test_chat_role_can_lock_release_but_cannot_publish(world):
    url=world[3]
    with connect(url) as conn:
        publication.publish(conn,package(conn,'stage8-role'),'test')
        publication.activate(conn,'stage8-role','test','test')
    with connect(url) as conn:
        conn.execute('set local role phase_chat')
        corpus.recheck(conn,'stage8-role',lock=True)
        assert not conn.execute("select has_table_privilege(current_user,'corpus_release','UPDATE') as allowed").fetchone()['allowed']
        assert not conn.execute("select has_table_privilege(current_user,'ai_turn_event','DELETE') as allowed").fetchone()['allowed']

from app.chat import memory_jobs


@pytest.mark.parametrize('change',['none','newer_state','withdraw'])
def test_postcommit_style_jobs_are_idempotent_versioned_and_consent_checked(paused,monkeypatch,change):
    world,learner,sid=paused
    with connect(world[3]) as conn:
        consent.give(conn,learner['id'],'personalization',settings()['consent']['version'],utcnow())
    monkeypatch.setattr(pipeline,'generate',lambda *a:iter([('done',pipeline.ChatOutcome('answered','Đã ghi nhận yêu cầu.',[],[]))]))
    t=submit(paused,key='explicit-style',text='Tôi thích câu trả lời ngắn.')
    worker,current=claim(paused);worker.run(current)
    assert row(paused,t['id'])['status']=='completed'
    with connect(world[3]) as conn:
        memory_jobs.enqueue(conn,current)
        assert conn.execute('select count(*) n from ai_memory_job').fetchone()['n']==1
        if change=='newer_state':conn.execute('update chat_session set state_version=state_version+1 where id=%s',(sid,))
        if change=='withdraw':consent.withdraw(conn,learner['id'],'personalization',utcnow())
    assert memory_jobs.once(lambda:connect(world[3]))
    assert not memory_jobs.once(lambda:connect(world[3]))
    with connect(world[3]) as conn:
        job=conn.execute('select * from ai_memory_job').fetchone()
        # Incremental jobs index their own source; a later session state is safe
        # because they never write DialogueState. Revocation still invalidates them.
        assert job['status']==('skipped' if change=='withdraw' else 'done')
        records=conn.execute('select * from learner_context_memory').fetchall()
        assert len(records)==(0 if change=='withdraw' else 1)
        if records:assert records[0]['kind']=='learning_preference'
        assert conn.execute('select count(*) n from mastery').fetchone()['n']==0


def test_memory_retry_budget_exhaustion_no_infinite_pending(paused,monkeypatch):
    world,learner,sid=paused
    with connect(world[3]) as conn:
        consent.give(conn,learner['id'],'personalization',settings()['consent']['version'],utcnow())
    monkeypatch.setattr(pipeline,'generate',lambda *a:iter([('done',pipeline.ChatOutcome('answered','Đã ghi nhận.',[],[]))]))
    t=submit(paused,key='memory-failure',text='Tôi thích giải thích chi tiết.')
    worker,current=claim(paused);worker.run(current)
    def unavailable(*a,**kw):raise RuntimeError('synthetic failure')
    monkeypatch.setattr(memory_jobs.dialogue,'remember_preference',unavailable)
    for _ in range(3):
        with connect(world[3]) as conn:conn.execute('update ai_memory_job set next_attempt_at=now()')
        assert memory_jobs.once(lambda:connect(world[3]))
    assert not memory_jobs.once(lambda:connect(world[3]))
    with connect(world[3]) as conn:
        job=conn.execute('select * from ai_memory_job').fetchone()
        assert job['status']=='failed' and job['attempts']==3 and job['error_code']=='memory_unavailable'


def test_service_permission_rechecked_under_read_mutex_even_for_nonpersonal_result(world):
    response=ask(world[1][0]);tid=response.headers['x-turn-id']
    with connect(world[3]) as conn:
        t=turns.get(conn,tid)
        assert not t['context']['consent']['grants']['personalization']['granted']
        consent.withdraw(conn,t['learner_id'],'service',utcnow())
    with connect(world[3]) as conn:
        # Simulate a request which authenticated before withdrawal but only now reads its result.
        with pytest.raises(Exception,match='consent_required'):
            turns.authorize_result(conn,t)

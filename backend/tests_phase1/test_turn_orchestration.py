"""Phase 1 acceptance: real PostgreSQL transactions and Redis, controlled model I/O."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import redis
from psycopg.types.json import Jsonb
from app.api.turns import _submit
from app.chat.turn_context import TurnContext
from app.chat.worker import utcnow, TurnGateway, TurnStopped
from app.config import settings
from app.db import connect
from app.errors import ApiError
from app.repo import chat, turns, consent, corpus
from app.schemas.chat import NewChatMessage
from app.content import publication
from .test_corpus_publication import package

QUESTION = 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?'


@pytest.fixture
def paused(world, monkeypatch):
    for c in world[1]:
        c.app.state.worker.stop.set()
        c.app.state.worker.thread.join(5)
        # Manual dispatch through the real methods below, without a racing background pump.
        monkeypatch.setattr(c.app.state.worker, 'healthy', lambda: True)
    with connect(world[3]) as conn:
        learner = conn.execute('select * from learner limit 1').fetchone()
        sid = chat.create_session(conn, learner['pseudonym_id'], utcnow(), module_id='g1')
    return world, learner, sid


def submit(paused, *, key=None, cid=None, text=QUESTION, sid=None, mode='auto'):
    world, learner, session_id = paused
    c = world[1][0]
    body = NewChatMessage(text=text, client_message_id=cid, mode=mode).model_dump(mode='json')
    body['session_id'] = sid or session_id
    with connect(world[3]) as conn:
        return _submit(SimpleNamespace(app=c.app), conn, learner, utcnow(), 'chat',
                       f"/chat/sessions/{body['session_id']}/messages", key, body)


def row(paused, tid):
    with connect(paused[0][3]) as conn:
        return turns.get(conn, tid)


def claim(paused):
    worker = paused[0][1][0].app.state.worker
    worker.reconcile()
    return worker, worker.claim_next()


def test_ten_concurrent_retries_one_logical_turn_and_outbox(paused):
    cid = str(uuid4())
    with ThreadPoolExecutor(10) as executor:
        results = list(executor.map(lambda _: submit(paused, key='retry10', cid=cid), range(10)))
    assert len({r['id'] for r in results}) == 1
    with connect(paused[0][3]) as conn:
        assert conn.execute('select count(*) n from ai_turn').fetchone()['n'] == 1
        assert conn.execute('select count(*) n from ai_outbox').fetchone()['n'] == 1
        assert conn.execute("select count(*) n from chat_message where role='user'").fetchone()['n'] == 1
    assert submit(paused, key='different-header', cid=cid)['id'] == results[0]['id']


def test_key_and_client_id_conflicts_and_new_identical_question(paused):
    cid = str(uuid4())
    first = submit(paused, key='one', cid=cid)
    for kwargs in ({'key': 'one', 'cid': cid}, {'key': 'other', 'cid': cid}):
        with pytest.raises(ApiError, match='idempotency_conflict'):
            submit(paused, text='Câu hỏi khác', **kwargs)
    second = submit(paused, key='two', cid=str(uuid4()))
    assert second['id'] != first['id'] and second['depends_on_turn'] == first['id']


def test_commit_with_redis_unavailable_and_recover_duplicate_delivery(paused, monkeypatch):
    worker = paused[0][1][0].app.state.worker
    with monkeypatch.context() as m:
        m.setattr(worker.coord, 'epoch', lambda: (_ for _ in ()).throw(redis.ConnectionError()))
        first = submit(paused, key='offline')
        worker.reconcile()
        assert row(paused, first['id'])['status'] == 'queued'
        with connect(paused[0][3]) as conn:
            box = conn.execute('select * from ai_outbox where turn_id=%s', (first['id'],)).fetchone()
            assert box['attempts'] == 1 and box['last_error'] == 'redis_unavailable'
        assert submit(paused, key='offline')['id'] == first['id']
    with connect(paused[0][3]) as conn:
        conn.execute('update ai_outbox set next_attempt_at=now() where turn_id=%s', (first['id'],))
    worker.reconcile()
    for _ in range(10): worker.coord.enqueue(first)
    claimed = worker.claim_next()
    assert claimed['id'] == first['id'] and worker.claim_next() is None
    worker.run(claimed)
    # A duplicate old delivery is fenced by the durable terminal state.
    worker.run(claimed)
    assert row(paused, first['id'])['status'] == 'completed'
    assert len(paused[0][2].calls) == 1
    with connect(paused[0][3]) as conn:
        assert conn.execute('select count(*) n from chat_message where ai_turn_id=%s', (first['id'],)).fetchone()['n'] == 1


def test_three_dependent_questions_commit_in_order(paused):
    submitted = [submit(paused, key=f'ordered-{i}', text=QUESTION + ' ' * i) for i in range(3)]
    with pytest.raises(ApiError, match='ai_session_queue_full'): submit(paused, key='four')
    worker = paused[0][1][0].app.state.worker
    for i, expected in enumerate(submitted):
        worker.reconcile()
        actual = worker.claim_next()
        assert actual['id'] == expected['id']
        assert worker.claim_next() is None
        ctx = TurnContext.from_turn(actual)
        assert ctx.state_version == i and ctx.attempt == 1 and ctx.trace_id
        worker.run(actual)
        assert row(paused, actual['id'])['status'] == 'completed'
    with connect(paused[0][3]) as conn:
        assert conn.execute('select state_version from chat_session where id=%s', (paused[2],)).fetchone()['state_version'] == 3


def test_expired_worker_before_model_retry_and_old_fence_cannot_commit(paused):
    t = submit(paused, key='crash')
    worker, old = claim(paused)
    with connect(paused[0][3]) as conn:
        conn.execute("update ai_turn set heartbeat_at=now()-interval '1 minute' where id=%s", (t['id'],))
    worker.reconcile()
    retried = row(paused, t['id'])
    assert retried['status'] == 'queued' and retried['fence'] > old['fence']
    assert retried['available_at'] > utcnow()
    worker.run(old)
    assert row(paused, t['id'])['status'] == 'queued' and not paused[0][2].calls
    with connect(paused[0][3]) as conn:
        conn.execute('update ai_turn set available_at=now() where id=%s', (t['id'],))
    worker.reconcile()
    current = worker.claim_next()
    assert current['attempt'] == 2
    worker.run(current)
    assert row(paused, t['id'])['status'] == 'completed'


def test_consent_read_failure_rolls_back_without_mutating_choices(paused, monkeypatch):
    with connect(paused[0][3]) as conn:
        before = conn.execute('select * from consent_record order by id').fetchall()
    with monkeypatch.context() as m:
        m.setattr(consent, 'active', lambda *a: (_ for _ in ()).throw(RuntimeError('injected read failure')))
        with pytest.raises(RuntimeError, match='injected read failure'): submit(paused, key='read-failure')
    with connect(paused[0][3]) as conn:
        assert conn.execute('select * from consent_record order by id').fetchall() == before
        assert conn.execute('select count(*) n from ai_turn').fetchone()['n'] == 0
        assert conn.execute('select count(*) n from chat_message').fetchone()['n'] == 0


def test_personalization_revocation_before_call_and_commit(paused, monkeypatch):
    world, learner, _ = paused
    with connect(world[3]) as conn:
        consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], utcnow())
    t = submit(paused, key='personal')
    worker, claimed = claim(paused)
    with connect(world[3]) as conn:
        consent.withdraw(conn, learner['id'], 'personalization', utcnow())
    worker.run(claimed)
    assert row(paused, t['id'])['error']['code'] == 'consent_changed'
    assert not world[2].calls
    # A fresh grant permits preparation, but revocation during generation blocks commit.
    with connect(world[3]) as conn:
        consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], utcnow())
    t2 = submit(paused, key='personal-during-call')
    worker, claimed = claim(paused)
    def revoke(task, messages):
        with connect(world[3]) as conn:
            consent.withdraw(conn, learner['id'], 'personalization', utcnow())
        return '{"insufficient":true}'
    world[2].responses = revoke
    worker.run(claimed)
    assert row(paused, t2['id'])['error']['code'] == 'consent_changed'
    with connect(world[3]) as conn:
        assert conn.execute('select count(*) n from chat_message where ai_turn_id=%s', (t2['id'],)).fetchone()['n'] == 0


def test_service_only_preserves_owned_session_history_no_personal_policy(paused, monkeypatch):
    from app.chat import pipeline
    captured = []
    original = pipeline.prepare_answer
    def prepare(*args, **kwargs):
        captured.append(kwargs.get('learner_id'))
        return original(*args, **kwargs)
    monkeypatch.setattr(pipeline, 'prepare_answer', prepare)
    t = submit(paused, key='service-only')
    worker, current = claim(paused)
    worker.run(current)
    assert row(paused, t['id'])['status'] == 'completed' and captured == [None]
    c = paused[0][1][0]
    response = c.get(f'/v1/chat/sessions/{paused[2]}/messages')
    assert response.status_code == 200 and len(response.json()['items']) == 2


def test_service_only_answer_does_not_read_personal_recommendations(paused, monkeypatch):
    from app.chat import pipeline
    from app.services import suggestions
    def answer(gateway, prepared):
        yield 'done', pipeline.ChatOutcome('answered', 'Nguồn kiểm thử.', [], [], cited_competencies=['FND'])
    monkeypatch.setattr(pipeline, 'generate', answer)
    monkeypatch.setattr(suggestions, 'after_answer', lambda *a: pytest.fail('personal history must not be read'))
    t = submit(paused, key='no-personal-suggestions')
    worker, current = claim(paused)
    worker.run(current)
    assert row(paused, t['id'])['status'] == 'completed'


def test_foreign_session_and_turn_are_not_accessible(paused):
    from app.repo.learners import create
    with connect(paused[0][3]) as conn:
        lid = create(conn, 'HV-NOT-OWNER', None, 'student', '2027-03-15', .9, 'Other')
        learner = conn.execute('select * from learner where id=%s', (lid,)).fetchone()
        consent.give(conn, lid, 'service', settings()['consent']['version'], utcnow())
        foreign = chat.create_session(conn, learner['pseudonym_id'], utcnow())
    with pytest.raises(ApiError, match='session_not_found'): submit(paused, key='intrude', sid=foreign)
    t = submit(paused, key='owned')
    with connect(paused[0][3]) as conn:
        with pytest.raises(ApiError, match='turn_not_found'): turns.own(conn, lid, t['id'])


def test_pin_new_release_between_turns_and_revoke_in_flight(paused):
    with connect(paused[0][3]) as conn:
        publication.publish(conn, package(conn, 'pin-a'), 'test')
        publication.activate(conn, 'pin-a', 'test', 'first')
    t = submit(paused, key='pin-first')
    worker, claimed = claim(paused)
    with connect(paused[0][3]) as conn:
        publication.publish(conn, package(conn, 'pin-b'), 'test')
        publication.activate(conn, 'pin-b', 'test', 'second')
    worker.check(claimed)  # Activation B does not rewrite turn A.
    assert claimed['context']['corpus']['version'] == 'pin-a'
    with connect(paused[0][3]) as conn:
        publication.activate(conn, 'pin-a', 'test', 'withdraw', revoke=True)
    worker.run(claimed)
    assert row(paused, t['id'])['error']['code'] == 'corpus_revoked'
    next_turn = submit(paused, key='pin-next')
    assert next_turn['context']['corpus']['version'] == 'pin-b'
    with connect(paused[0][3]) as conn, corpus.pinned('pin-b'):
        old_pid = conn.execute("select passage_id from corpus_release_member where release_id=%s", (t['context']['corpus']['release_id'],)).fetchone()['passage_id']
        with pytest.raises(ApiError, match='citation_scope_changed'): corpus.source_references(conn, [old_pid])


def test_deadline_dispatch_retry_limit_and_rate_limit(paused, monkeypatch):
    worker = paused[0][1][0].app.state.worker
    t = submit(paused, key='deadline')
    with connect(paused[0][3]) as conn:
        conn.execute("update ai_turn set queue_deadline=now()-interval '1 second' where id=%s", (t['id'],))
    with monkeypatch.context() as m:
        m.setattr(worker.coord, 'epoch', lambda: (_ for _ in ()).throw(redis.ConnectionError()))
        worker.reconcile()
    assert row(paused, t['id'])['error']['code'] == 'ai_timeout'
    t = submit(paused, key='retry-limit')
    worker.cfg = replace(worker.cfg, dispatch_attempts=2)
    with monkeypatch.context() as m:
        m.setattr(worker.coord, 'epoch', lambda: (_ for _ in ()).throw(redis.ConnectionError()))
        worker.reconcile()
        with connect(paused[0][3]) as conn:
            conn.execute('update ai_outbox set next_attempt_at=now() where turn_id=%s', (t['id'],))
        worker.reconcile()
    assert row(paused, t['id'])['error']['code'] == 'ai_dispatch_failed'
    c = paused[0][1][0]
    c.app.state.phase_config = replace(c.app.state.phase_config, requests_per_minute=2)
    with pytest.raises(ApiError, match='ai_rate_limited'): submit(paused, key='rate-limit')
    assert submit(paused, key='deadline')['id'] != t['id']  # Retries bypass rate limit.


def test_invalid_message_and_missing_identity_rejected(paused):
    from pydantic import ValidationError
    for text in ('', '  ', 'x' * 8001):
        with pytest.raises(ValidationError): NewChatMessage(text=text)
    with pytest.raises(ApiError, match='request_identity_required'): submit(paused)


def test_database_consent_error_is_503_and_never_records_opt_out(paused, monkeypatch):
    import psycopg
    with monkeypatch.context() as m:
        m.setattr(consent, 'active', lambda *a: (_ for _ in ()).throw(psycopg.OperationalError('read failed')))
        with pytest.raises(ApiError, match='consent_unavailable') as error:
            submit(paused, key='consent-db-down')
        assert error.value.status == 503
    with connect(paused[0][3]) as conn:
        assert consent.snapshot(conn, paused[1]['id'])['grants']['service']['granted']
        assert conn.execute('select count(*) n from ai_turn').fetchone()['n'] == 0


def test_failure_to_insert_outbox_rolls_back_user_message_and_turn(paused):
    import psycopg
    with connect(paused[0][3]) as conn:
        conn.execute("""create function phase1_test_reject_outbox() returns trigger language plpgsql as $$
            begin raise exception 'injected outbox insert failure'; end $$;
            create trigger reject_outbox before insert on ai_outbox
            for each row execute function phase1_test_reject_outbox();""")
    try:
        with pytest.raises(psycopg.Error): submit(paused, key='atomic-rollback')
        with connect(paused[0][3]) as conn:
            assert conn.execute('select count(*) n from ai_turn').fetchone()['n'] == 0
            assert conn.execute('select count(*) n from ai_outbox').fetchone()['n'] == 0
            assert conn.execute('select count(*) n from chat_message').fetchone()['n'] == 0
    finally:
        with connect(paused[0][3]) as conn:
            conn.execute('drop trigger reject_outbox on ai_outbox; drop function phase1_test_reject_outbox()')


def test_failed_predecessor_blocks_dependents_and_worker_attempts_are_bounded(paused):
    first = submit(paused, key='first-fails')
    second = submit(paused, key='dependent')
    worker, claimed = claim(paused)
    with connect(paused[0][3]) as conn:
        conn.execute("update ai_turn set attempt=%s,heartbeat_at=now()-interval '1 minute' where id=%s",
                     (worker.cfg.worker_attempts, first['id']))
    worker.reconcile()
    assert row(paused, first['id'])['status'] == 'failed'
    assert row(paused, second['id'])['error']['code'] == 'ai_dependency_failed'
    assert worker.claim_next() is None and not paused[0][2].calls


def test_regrant_and_configuration_change_cannot_revive_prepared_context(paused):
    t = submit(paused, key='old-consent')
    worker, claimed = claim(paused)
    with connect(paused[0][3]) as conn:
        consent.withdraw(conn, paused[1]['id'], 'service', utcnow())
        consent.give(conn, paused[1]['id'], 'service', settings()['consent']['version'], utcnow())
    worker.run(claimed)
    assert row(paused, t['id'])['status'] == 'cancelled'
    t = submit(paused, key='config-version')
    worker, claimed = claim(paused)
    worker.cfg = replace(worker.cfg, model_limit=worker.cfg.model_limit+1)
    worker.run(claimed)
    assert row(paused, t['id'])['error']['code'] == 'turn_configuration_changed'
    assert not paused[0][2].calls


def test_post_consent_choice_serializes_with_terminal_commit(paused, monkeypatch):
    import threading
    from app.services.account import give_consent
    world, learner, _ = paused
    version = settings()['consent']['version']
    with connect(world[3]) as conn:
        consent.give(conn, learner['id'], 'personalization', version, utcnow())
    t = submit(paused, key='linear-consent')
    worker, claimed = claim(paused)
    entered, release, withdrawing = threading.Event(), threading.Event(), threading.Event()
    add_message = chat.add_message
    def commit_boundary(*args, **kwargs):
        if args[2] == 'assistant':
            entered.set()
            assert release.wait(5)
        return add_message(*args, **kwargs)
    monkeypatch.setattr(chat, 'add_message', commit_boundary)
    def withdraw_post():
        with connect(world[3]) as conn:
            withdrawing.set()
            return give_consent(conn, learner['id'], version, True, False, utcnow(), False)
    with ThreadPoolExecutor(2) as executor:
        running = executor.submit(worker.run, claimed)
        assert entered.wait(5)
        changed = executor.submit(withdraw_post)
        try:
            assert withdrawing.wait(5)
            # Probe the actual advisory mutex instead of relying on sleep timing.
            with connect(world[3]) as conn:
                assert not conn.execute('select pg_try_advisory_xact_lock(71103,%s) ok', (learner['id'],)).fetchone()['ok']
            assert not changed.done()
        finally:
            release.set()
        running.result(5)
        changed.result(5)
    assert row(paused, t['id'])['status'] == 'completed'
    with connect(world[3]) as conn:
        assert not consent.snapshot(conn, learner['id'])['grants']['personalization']['granted']


def test_dead_dispatcher_rejected_and_snapshot_expires_without_redis(paused, monkeypatch):
    worker = paused[0][1][0].app.state.worker
    with monkeypatch.context() as m:
        m.setattr(worker, 'healthy', lambda: False)
        with pytest.raises(ApiError, match='ai_unavailable'): submit(paused, key='dead-worker')
    t = submit(paused, key='read-deadline')
    with connect(paused[0][3]) as conn:
        conn.execute("update ai_turn set queue_deadline=now()-interval '1 second' where id=%s", (t['id'],))
    c = paused[0][1][0]
    response = c.get(f"/v1/chat/turns/{t['id']}")
    assert response.status_code == 200 and response.json()['turn_status'] == 'failed'
    assert response.json()['error']['code'] == 'ai_timeout'
    assert c.get('/v1/chat/turns/active').json()['item'] is None
    assert not paused[0][2].calls


def test_configuration_versions_effective_models_without_exporting_endpoint():
    import json
    from app.chat.turn_context import configuration
    from app.phase_config import PhaseConfig
    from app.ollama_gateway import OllamaConfig
    cfg = PhaseConfig.load()
    gateway = SimpleNamespace(cfg=OllamaConfig('http://private-endpoint:11434', 'qwen2.5:3b', 'bge-m3:latest', 4096, 60))
    before = configuration(cfg, gateway)
    assert before['effective_models']['cfg']['generator'] == 'qwen2.5:3b'
    assert before['effective_models']['cfg']['context'] == 4096
    assert 'private-endpoint' not in json.dumps(before)
    gateway.cfg = replace(gateway.cfg, generator='another-model')
    assert configuration(cfg, gateway)['version'] != before['version']

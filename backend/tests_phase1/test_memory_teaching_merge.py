"""Merged worker resolves conversational subjects before choosing the topic's Bloom."""
import json
from uuid import uuid4

from app.chat import router, teaching
from app.chat.route_plan import Entity, RoutePlan
from app.config import settings
from app.db import connect
from app.repo import chat, consent, memory_control, teaching_profiles
from app.chat.worker import utcnow
from tests.conftest import birth_dose_json
from .test_turn_orchestration import paused, submit, claim, row


def test_router_resolved_followup_uses_attached_topic_profile_and_commits_memory(paused, monkeypatch):
    monkeypatch.setenv('PHASE_ROUTER_ENABLED', '1')
    world, learner, _ = paused
    with connect(world[3]) as conn:
        sid = chat.create_session(conn, learner['pseudonym_id'], utcnow())
        consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], utcnow())
        teaching_profiles.put(conn, learner['id'], {
            'learningProfile': {'topics': [{'topicId': 'tiem-chung', 'topicLabel': 'Tiêm chủng', 'estimatedBloomLevel': 'B4', 'status': 'estimated_demo'}]},
            'mockExamProfile': {'topics': [{'topicId': 'tiem-chung', 'topicLabel': 'Tiêm chủng', 'estimatedBloomLevel': 'B2', 'status': 'estimated_demo'}]},
        }, utcnow(), source='imported_demo')
        answer = birth_dose_json(conn)
    resolved = 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?'
    seen = []
    def route(question, pack, tok, gateway):
        seen.append(pack)
        refs = list(pack.source_turn_ids[-1:])
        plan = RoutePlan(original_question=question, resolved_question=resolved,
            intent='follow_up' if refs else 'knowledge', topic_action='continue' if refs else 'switch',
            referenced_turn_ids=refs, resolved_entities=[Entity(name='Vắc xin viêm gan B', turn_ids=refs)],
            retrieval_required=True, needs_clarification=False, proposed_path='standard', risk='low')
        return router.Decision(plan, None, None, {})
    monkeypatch.setattr(router, 'route', route)
    # Rendering may fail closed; this test checks cross-feature selection and provenance.
    world[2].responses = lambda task, messages: answer if task == 'answer' else json.dumps({'verdicts': [{'i': 0, 'verdict': 'yes'}]})
    first = submit(paused, key=str(uuid4()), text=resolved, sid=sid)
    worker, current = claim(paused)
    worker.run(current)
    assert row(paused, first['id'])['status'] == 'completed'
    second = submit(paused, key=str(uuid4()), text='Mũi này tiêm khi nào?', sid=sid)
    worker, current = claim(paused)
    worker.run(current)
    saved = row(paused, second['id'])
    assert saved['status'] == 'completed', saved.get('error')
    assert str(first['id']) in seen[-1].source_turn_ids
    with connect(world[3]) as conn:
        stored = conn.execute("select teaching from chat_message where ai_turn_id=%s and role='assistant'", (second['id'],)).fetchone()['teaching']
        assert stored['bloom'] == 'B2' and stored['profile_kind'] == 'mock_exam'
        assert stored['routing']['id'] == 'tiem-chung'
        assert conn.execute('select 1 from dialogue_state where session_id=%s', (sid,)).fetchone()
        assert conn.execute('select 1 from ai_memory_job where source_turn_id=%s', (second['id'],)).fetchone()
        memory_control.forget(conn, learner['id'], str(uuid4()), all_memories=True)
        routing, policy, search = teaching.for_turn(conn, learner['id'], 'Giải thích thêm', session_id=sid)
        assert routing['state'] == 'needs_clarification'
        assert policy.bloom is None and search == 'Giải thích thêm'

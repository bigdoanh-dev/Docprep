"""Merged worker resolves conversational subjects before choosing the topic's Bloom."""
import json
import re
import pytest
from uuid import uuid4

from app.chat import router, teaching
from app.chat.route_plan import Entity, RoutePlan
from app.config import settings
from app.db import connect
from app.repo import chat, consent, memory_control, teaching_profiles
from app.chat.worker import utcnow
from tests.conftest import birth_dose_json
from .test_turn_orchestration import paused, submit, claim, row
from .test_router import plan_for


def test_real_router_and_explicit_memory_reach_bloom_renderer(paused, monkeypatch):
    monkeypatch.setenv('PHASE_ROUTER_ENABLED', '1')
    world, learner, sid = paused
    with connect(world[3]) as conn:
        consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], utcnow())
        teaching_profiles.put(conn, learner['id'], {
            'learningProfile': {'topics': [{'topicId': 'tiem-chung', 'topicLabel': 'Tiêm chủng', 'estimatedBloomLevel': 'B4', 'status': 'estimated_demo'}]},
            'mockExamProfile': {'topics': [{'topicId': 'tiem-chung', 'topicLabel': 'Tiêm chủng', 'estimatedBloomLevel': 'B2', 'status': 'estimated_demo'}]},
        }, utcnow(), source='imported_demo')
        answer = birth_dose_json(conn)
    client = world[1][0]
    remembered = client.post('/v1/chat/memory', json={'content': 'Tôi thích ví dụ minh họa.'},
        headers={'Idempotency-Key': str(uuid4())})
    assert remembered.status_code == 200, remembered.text
    note_id = remembered.json()['memory_id']
    calls = []
    subject = 'Vắc xin viêm gan B mũi sơ sinh'
    question = subject + ' tiêm khi nào?'
    def responses(task, messages):
        payload = json.loads(messages[-1]['content']) if task == 'router' else None
        calls.append((task, messages))
        if task == 'router':
            q = payload['current_question']
            visible = payload['relevant_historical_turns'] + payload['recent_messages']
            refs = [v['turn'] for v in visible[-1:]] if q != question else []
            return json.dumps(plan_for(q, (subject,), refs, 'follow_up' if refs else 'knowledge', question), ensure_ascii=False)
        if task == 'answer':
            return answer
        return json.dumps({'verdicts': [{'i': 0, 'verdict': 'yes'}]})
    world[2].responses = responses
    for q in (question, 'Mũi này tiêm khi nào?'):
        turn = submit(paused, key=str(uuid4()), cid=str(uuid4()), text=q, sid=sid)
        worker, current = claim(paused)
        worker.run(current)
        saved = row(paused, turn['id'])
        assert saved['status'] == 'completed', (q, saved.get('error'),
            [call['system'].split('REPAIR:')[-1][:100] for call in world[2].calls if call['task'] == 'router' and 'REPAIR:' in call['system']])
        assert saved['result']['_route_plan']['resolved_entities'][0]['name'] == subject
        with connect(world[3]) as conn:
            meta = conn.execute("select teaching from chat_message where ai_turn_id=%s and role='assistant'", (turn['id'],)).fetchone()['teaching']
            assert meta['bloom'] == 'B2' and meta['profile_kind'] == 'mock_exam'
            assert meta['memory_preferences'] == ['examples']
        assert note_id in saved['result'].get('_memory_note_ids', [])
    render_prompts = [call['system'] for call in world[2].calls if call['task'] == 'render']
    assert render_prompts and all('Ưu tiên làm rõ bằng ví dụ có sẵn trong nguồn' in s for s in render_prompts)
    assert any(task == 'router' for task, _ in calls)
    forgotten = client.post('/v1/chat/memory/forget', json={'memory_id': note_id},
        headers={'Idempotency-Key': str(uuid4())})
    assert forgotten.status_code == 200
    turn = submit(paused, key=str(uuid4()), cid=str(uuid4()), text=question, sid=sid)
    worker, current = claim(paused)
    worker.run(current)
    saved = row(paused, turn['id'])
    assert saved['status'] == 'completed', saved.get('error')
    with connect(world[3]) as conn:
        meta = conn.execute("select teaching from chat_message where ai_turn_id=%s and role='assistant'", (turn['id'],)).fetchone()['teaching']
        assert meta['memory_preferences'] == [] and meta['bloom'] == 'B2'
    assert note_id not in saved['result']['_memory_note_ids']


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
            referenced_turn_ids=refs, resolved_entities=[Entity(name='Vắc xin viêm gan B mũi sơ sinh', turn_ids=refs)],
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
        assert routing['state'] == 'deferred' and routing.get('id') is None
        assert policy.bloom is None and search == 'Giải thích thêm'


@pytest.mark.parametrize('mode,preference', [('don_gian', 'basic'), ('ngan_gon', 'concise')])
def test_explicit_feedback_after_router_keeps_measured_bloom_but_changes_teaching(paused, monkeypatch, mode, preference):
    monkeypatch.setenv('PHASE_ROUTER_ENABLED', '1')
    world, learner, sid = paused
    question = 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?'
    with connect(world[3]) as conn:
        consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], utcnow())
        profiles = {name: {'topics': [{'topicId': 'tiem-chung', 'topicLabel': 'Tiêm chủng',
                    'estimatedBloomLevel': 'B4', 'status': 'estimated_demo'}]}
                    for name in ('learningProfile', 'mockExamProfile')}
        teaching_profiles.put(conn, learner['id'], profiles, utcnow(), source='imported_demo')
        base = birth_dose_json(conn)
    contracts = []
    def responses(task, messages):
        text = messages[-1]['content']
        if task == 'router':
            payload = json.loads(text)
            q = payload['current_question']
            visible = payload['relevant_historical_turns'] + payload['recent_messages']
            refs = [visible[-1]['turn']] if q != question else []
            return json.dumps(plan_for(q, ('Vắc xin viêm gan B mũi sơ sinh',), refs,
                'follow_up' if refs else 'knowledge', question), ensure_ascii=False)
        if task == 'answer': return base
        if task == 'render':
            payload = json.loads(text)
            spec = payload['teaching_contract']
            contracts.append(spec)
            ref = next(k for k, v in payload['references'].items() if '24' in v['quote'])
            unit = lambda text: {'text': text, 'evidence': [{'reference': ref}]}
            result = {'answer': [unit('Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh.')],
                      'explain': [unit('Mũi sơ sinh là mũi tiêm dành cho trẻ vừa mới chào đời.')],}
            if spec['foundation']:
                result['explain'].append(unit('Thời gian tiêm được tính từ lúc trẻ sinh ra, không phải từ lần khám sau đó.'))
                result.update(example=[], takeaway=[unit('Cần đọc đúng thời điểm sau sinh của mũi tiêm sơ sinh.')])
            return json.dumps({'lesson' if spec['foundation'] else 'sentences': result}, ensure_ascii=False)
        return json.dumps({'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', text, re.M)]})
    world[2].responses = responses
    first = submit(paused, key=str(uuid4()), text=question)
    worker, current = claim(paused)
    worker.run(current)
    assert row(paused, first['id'])['status'] == 'completed'
    feedback = 'Mình chưa hiểu, giải thích đơn giản hơn giúp mình' if mode == 'don_gian' else 'Viết ngắn gọn hơn giúp mình'
    second = submit(paused, key=str(uuid4()), text=feedback, mode=mode)
    worker, current = claim(paused)
    worker.run(current)
    saved = row(paused, second['id'])
    assert saved['status'] == 'completed', saved.get('error')
    with connect(world[3]) as conn:
        meta = conn.execute("select teaching from chat_message where ai_turn_id=%s and role='assistant'", (second['id'],)).fetchone()['teaching']
        assert meta['bloom'] == 'B4' and meta['preference'] == preference
        assert meta['adapted'] is True, meta
        assert meta['routing']['id'] == 'tiem-chung'
        assert conn.execute('select count(*) n from item_response').fetchone()['n'] == 0
    assert contracts[-1]['foundation'] is (mode == 'don_gian')
    assert contracts[-1]['beginner'] is (mode == 'don_gian')

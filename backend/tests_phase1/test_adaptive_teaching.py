"""Real queue/worker, Business writes, Chat reads and stores the teaching decision."""
import json
import re
from uuid import uuid4
from pathlib import Path

import psycopg
import pytest

from app.chat.worker import utcnow
from app.db import connect
from app.repo import consent, teaching_profiles
from app.config import settings
from tests.conftest import birth_dose_json
from tests_phase1.test_runtime import parse

ROOT = Path(__file__).resolve().parents[2]


def test_import_is_business_owned_and_chat_role_cannot_change_profiles(world):
    business, (chat, _), _, url = world
    raw = json.loads((ROOT / 'demo/adaptive-chat/mock-profiles/advanced.json').read_text())
    response = business.put('/v1/me/teaching-profile', json={'profiles': raw})
    assert response.status_code == 200, response.text
    assert chat.put('/v1/me/teaching-profile', json={'profiles': raw}).status_code == 404
    with connect(url) as conn:
        conn.execute('set role phase_chat')
        assert conn.execute('select source from learner_teaching_profile').fetchone()['source'] == 'imported_demo'
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute('delete from learner_teaching_profile')


def test_worker_uses_lower_B2_and_retains_decision_in_history_and_durable_snapshot(world):
    business, (chat, _), fake, url = world
    raw = json.loads((ROOT / 'demo/adaptive-chat/mock-profiles/advanced.json').read_text())
    assert business.put('/v1/me/teaching-profile', json={'profiles': raw}).status_code == 200
    with connect(url) as conn:
        lid = conn.execute("select id from learner where pseudonym_id='HV-DEMO-001'").fetchone()['id']
        consent.give(conn, lid, 'personalization', settings()['consent']['version'], utcnow())
        answer = birth_dose_json(conn)
    def reply(task, messages):
        text = messages[0]['content']
        if task == 'answer': return answer
        if task == 'render':
            payload = json.loads(text)
            ref = next(key for key, value in payload['references'].items() if 'sơ sinh' in value['quote'] and '24' in value['quote'])
            unit = lambda text: {'text': text, 'evidence': [{'reference': ref}]}
            return json.dumps({'lesson': {
                'answer': [unit('Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh.')],
                'explain': [unit('Đây là mũi tiêm dành cho trẻ sơ sinh, thời điểm tiêm được tính từ lúc trẻ chào đời.')],
                'example': [], 'takeaway': [unit('Cần chú ý thời điểm sau sinh khi đọc lịch tiêm của mũi sơ sinh.')] }}, ensure_ascii=False)
        return json.dumps({'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', text, re.M)]})
    fake.responses = reply
    sid = chat.post('/v1/chat/sessions', json={}).json()['id']
    response = chat.post(f'/v1/chat/sessions/{sid}/messages', json={'text': 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?', 'client_message_id': str(uuid4())})
    events = parse(response)
    final = events[-1][1]
    assert final['state'] == 'answered', events
    answer_view = next(v for k, v in events if k == 'answer')
    assert 'Test B2' in answer_view['notice'] and 'Ý chính' in answer_view['text']
    with connect(url) as conn:
        stored = conn.execute('select teaching from chat_message where id=%s', (final['message_id'],)).fetchone()['teaching']
        assert stored['bloom'] == 'B2' and stored['profile_kind'] == 'mock_exam' and stored['adapted'] is True
        assert conn.execute('select count(*) n from item_response').fetchone()['n'] == 0
    history = chat.get(f'/v1/chat/sessions/{sid}/messages').json()['items'][-1]
    assert 'Test B2' in history['notice'] and history['text'] == answer_view['text']
    durable = chat.get(f"/v1/chat/turns/{final['turn_id']}").json()
    assert durable['result']['answer']['notice'] == answer_view['notice']


def test_worker_clarifies_multiple_topics_before_any_model_call(world):
    business, (chat, _), fake, url = world
    raw = json.loads((ROOT / 'demo/adaptive-chat/mock-profiles/mixed.json').read_text())
    business.put('/v1/me/teaching-profile', json={'profiles': raw})
    with connect(url) as conn:
        lid = conn.execute("select id from learner where pseudonym_id='HV-DEMO-001'").fetchone()['id']
        consent.give(conn, lid, 'personalization', settings()['consent']['version'], utcnow())
    sid = chat.post('/v1/chat/sessions', json={}).json()['id']
    response = chat.post(f'/v1/chat/sessions/{sid}/messages', json={'text': 'Độ nhạy và lịch tiêm?', 'client_message_id': str(uuid4())})
    final = parse(response)[-1][1]
    assert final['state'] == 'needs_clarification' and not fake.calls
    assert {c['topic_id'] for c in final['clarify_options']} == {'sang-loc', 'tiem-chung'}

import json
from pathlib import Path

import pytest

from app.auth.passwords import verify_password
from app.chat.teaching import for_turn
from app.config import settings
from app.repo import consent, credentials, learners, teaching_profiles
from app.services.auth import reset_learner_password, set_learner_credentials
from seed.teaching_demo import PASSWORD, PROFILE_FILE, PSEUDONYM, USERNAME, run
from seed.export_teaching_demo import build_profiles


def test_demo_fixture_is_the_actual_DGNL_output(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root))
    assert json.loads(PROFILE_FILE.read_text(encoding='utf-8')) == build_profiles()


def test_seed_attaches_profiles_to_only_the_synthetic_account(conn, learner, clock):
    result = run(conn, clock())
    demo = learners.find_by_pseudonym(conn, PSEUDONYM)
    assert result['created'] and demo['is_synthetic']
    assert verify_password(PASSWORD, credentials.by_username(conn, USERNAME)['password_hash'])
    assert teaching_profiles.get(conn, learner['id']) is None
    assert teaching_profiles.get(conn, demo['id'])['source'] == 'imported_demo'
    assert consent.active(conn, demo['id'], 'research') is None
    assert consent.active(conn, demo['id'], 'service')['version'] == settings()['consent']['version']
    route, policy, _ = for_turn(conn, demo['id'], 'Độ nhạy và độ đặc hiệu khác nhau thế nào?')
    assert route['id'] == 'sang-loc' and policy.bloom == 'B2' and policy.profile_kind == 'mock_exam'
    assert for_turn(conn, demo['id'], 'Hiện mắc là gì?')[1].bloom == 'B1'
    cases = [('Lịch tiêm vắc xin?', 'tiem-chung', 'B2'),
             ('Sốt xuất huyết dengue?', 'sot-xuat-huyet', 'B1'),
             ('Ngộ độc cấp?', 'ngo-doc', 'B3'),
             ('Tăng huyết áp?', 'tang-huyet-ap', 'B2'),
             ('Đái tháo đường?', 'dai-thao-duong', 'B3'),
             ('Ô nhiễm không khí?', 'moi-truong', 'B3')]
    for question, tid, bloom in cases:
        route, policy, _ = for_turn(conn, demo['id'], question)
        assert route['id'] == tid and policy.bloom == bloom
    assert all(len(p['topics']) == 8 for k, p in teaching_profiles.get(conn, demo['id'])['profiles'].items()
               if k.endswith('Profile'))


def test_extend_existing_demo_adds_only_missing_topics_and_preserves_consent(conn, learner, clock):
    run(conn, clock())
    lid = learners.find_by_pseudonym(conn, PSEUDONYM)['id']
    profiles = teaching_profiles.get(conn, lid)['profiles']
    for key in ('learningProfile', 'mockExamProfile'):
        profiles[key]['topics'] = profiles[key]['topics'][:3]
        profiles[key]['topics'][0]['estimatedBloomLevel'] = 'B5'
    teaching_profiles.put(conn, lid, profiles, clock(), source='imported_demo')
    consent.withdraw(conn, lid, 'personalization', clock())
    # The default seed still never upgrades an existing profile implicitly.
    assert run(conn, clock())['added_topic_entries'] == 0
    assert teaching_profiles.get(conn, lid)['profiles'] == profiles
    result = run(conn, clock(), add_missing_topics=True)
    assert result['added_topic_entries'] == 10
    updated = teaching_profiles.get(conn, lid)
    for key in ('learningProfile', 'mockExamProfile'):
        assert updated['profiles'][key]['topics'][:3] == profiles[key]['topics']
        assert updated['profiles'][key]['profileVersion'] != profiles[key]['profileVersion']
    assert consent.active(conn, lid, 'personalization') is None
    assert run(conn, clock(), add_missing_topics=True)['added_topic_entries'] == 0
    assert teaching_profiles.get(conn, lid) == updated


def test_extend_demo_refuses_business_profile(conn, learner, clock):
    run(conn, clock())
    lid = learners.find_by_pseudonym(conn, PSEUDONYM)['id']
    row = teaching_profiles.get(conn, lid)
    teaching_profiles.put(conn, lid, row['profiles'], clock(), source='business')
    with pytest.raises(ValueError, match='Business-owned'):
        run(conn, clock(), add_missing_topics=True)
    assert teaching_profiles.get(conn, lid)['source'] == 'business'


def test_extend_demo_restores_a_missing_profile_without_replacing_the_other(conn, learner, clock):
    run(conn, clock())
    lid = learners.find_by_pseudonym(conn, PSEUDONYM)['id']
    profiles = teaching_profiles.get(conn, lid)['profiles']
    del profiles['mockExamProfile']
    teaching_profiles.put(conn, lid, profiles, clock(), source='imported_demo')
    result = run(conn, clock(), add_missing_topics=True)
    assert result['added_topic_entries'] == 8
    updated = teaching_profiles.get(conn, lid)['profiles']
    assert updated['learningProfile'] == profiles['learningProfile']
    assert len(updated['mockExamProfile']['topics']) == 8


def test_seed_keeps_changed_password_withdrawn_consent_and_existing_profile(conn, learner, clock):
    run(conn, clock())
    demo = learners.find_by_pseudonym(conn, PSEUDONYM)
    reset_learner_password(conn, USERNAME, 'ChangedDemo2026!', clock())
    consent.withdraw(conn, demo['id'], 'personalization', clock())
    before = teaching_profiles.get(conn, demo['id'])
    result = run(conn, clock())
    assert not result['created']
    assert verify_password('ChangedDemo2026!', credentials.by_username(conn, USERNAME)['password_hash'])
    assert consent.active(conn, demo['id'], 'personalization') is None
    assert teaching_profiles.get(conn, demo['id']) == before
    assert conn.execute('select count(*) n from learner').fetchone()['n'] == 2


def test_demo_seed_refuses_username_collision_and_production(conn, learner, clock, monkeypatch):
    set_learner_credentials(conn, learner['id'], USERNAME, 'ExistingUser2026!')
    with pytest.raises(ValueError, match='another learner'):
        run(conn, clock())
    assert learners.find_by_pseudonym(conn, PSEUDONYM) is None
    monkeypatch.setenv('APP_ENV', 'production')
    with pytest.raises(RuntimeError, match='production'):
        run(conn, clock())


def test_demo_login_profile_API_and_other_account_isolation(api, conn, clock):
    run(conn, clock()); conn.commit()
    login = api.post('/v1/auth/login', json={'username': USERNAME, 'password': PASSWORD})
    assert login.status_code == 200 and login.json()['consent_required'] is False
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    assert api.get('/v1/me', headers=headers).json()['pseudonym_id'] == PSEUDONYM
    view = api.get('/v1/me/teaching-profile', headers=headers).json()
    assert view['personalization_enabled'] and view['source'] == 'imported_demo'
    assert view['profiles']['learningProfile']['topics'][0]['estimatedBloomLevel'] == 'B4'
    assert view['profiles']['mockExamProfile']['topics'][0]['estimatedBloomLevel'] == 'B2'
    assert api.get('/v1/me/teaching-profile').status_code == 401

import json
from pathlib import Path

import pytest

from app.auth.passwords import verify_password
from app.chat.teaching import for_turn, normalize_profiles
from app.config import settings
from app.repo import consent, credentials, learners, teaching_profiles
from app.services.auth import reset_learner_password, set_learner_credentials
from seed.teaching_demo import PASSWORD, PROFILE_FILE, PSEUDONYM, USERNAME, run


def test_demo_fixture_is_the_actual_DGNL_output(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root))
    from dgnl import assess_profiles
    raw = json.loads((root / 'dgnl/mock/hai-ho-so-bloom-ro-rang.json').read_text(encoding='utf-8'))
    assert json.loads(PROFILE_FILE.read_text(encoding='utf-8')) == normalize_profiles(assess_profiles(raw))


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

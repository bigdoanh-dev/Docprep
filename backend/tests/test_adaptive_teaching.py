"""New teaching path: imported snapshots, routing, source alignment and fail-closed rendering."""
import dataclasses
import json
import re
from pathlib import Path

import pytest

from app.chat import teaching, teaching_render
from app.chat.pipeline import Prepared, generate, prepare_answer
from app.chat.postcheck import Claim
from app.chat.retrieval import Passage
from app.config import settings
from app.gateway import FakeGateway
from app.repo import consent, teaching_profiles
from tests.conftest import birth_dose_json, sse_events

ROOT = Path(__file__).resolve().parents[2]


def snapshot(name='advanced'):
    return json.loads((ROOT / f'demo/adaptive-chat/mock-profiles/{name}.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('name', ['foundation', 'application', 'advanced', 'conflict', 'mixed', 'insufficient'])
def test_existing_demo_profiles_import_without_identifiers_or_legacy_bloom_conversion(name):
    raw = snapshot(name)
    profiles = teaching.normalize_profiles(raw)
    assert len(profiles['learningProfile']['topics']) == 3
    assert len(profiles['mockExamProfile']['topics']) == 3
    assert raw['learnerId'] not in json.dumps(profiles)
    again = teaching.normalize_profiles({'profiles': profiles})
    assert again == profiles
    raw['learningProfile']['topics'][0]['bloomEstimate']['estimatedBloomLevel'] = 'B6'
    with pytest.raises(ValueError, match='B1–B5'):
        teaching.normalize_profiles(raw)


def test_lower_selection_is_topic_specific_explicit_choices_stay_separate_and_stale_is_not_low():
    profiles = teaching.normalize_profiles(snapshot('mixed'))
    original = json.dumps(profiles)
    assert teaching.select_policy(profiles, 'sang-loc').bloom == 'B2'
    assert teaching.select_policy(profiles, 'sang-loc', kind='learning').bloom == 'B4'
    assert teaching.select_policy(profiles, 'dich-te').bloom == 'B1'
    one = teaching.select_policy(profiles, 'tiem-chung')
    assert one.bloom == 'B3' and 'chưa đủ căn cứ so sánh' in one.reason
    assert teaching.select_policy(profiles, 'tiem-chung', kind='mock_exam').bloom is None
    assert teaching.select_policy(profiles, 'unknown').bloom is None
    assert json.dumps(profiles) == original
    for profile in profiles.values():
        if isinstance(profile, dict):
            for topic in profile['topics']:
                topic['currentValidity'] = 'stale'
    assert teaching.select_policy(profiles, 'sang-loc').bloom is None


@pytest.mark.parametrize('question,topic', [
    ('Độ đặc hiệu khác độ nhạy thế nào?', 'sang-loc'), ('do nhay', 'sang-loc'), ('Se và Sp', 'sang-loc'),
    ('Hiện mắc và mới mắc', 'dich-te'), ('Lịch tiêm vắc-xin?', 'tiem-chung'), ('Dengue', 'sot-xuat-huyet'),
    ('Ngộ độc', 'ngo-doc'), ('Hypertension', 'tang-huyet-ap'), ('HbA1c', 'dai-thao-duong'),
])
def test_keyword_routing(question, topic):
    assert teaching.route(question)['id'] == topic


def test_ambiguous_or_generic_terms_do_not_assign_a_subject_and_followups_do_not_pin_a_new_subject():
    for question in ['Tôi sẽ học gì?', 'toi se hoc gi', 'SpO2', 'Test là gì?', 'Tỷ lệ là gì?',
                     'Sức khỏe môi trường là gì?', 'Ô nhiễm không khí?']:
        assert teaching.route(question)['state'] == 'needs_clarification'
    both = teaching.route('Độ nhạy và lịch tiêm chủng?')
    assert [t['id'] for t in both['candidates']] == ['sang-loc', 'tiem-chung']
    previous = teaching.route('Độ nhạy?')
    assert teaching.route('Giải thích thêm', previous=previous)['method'] == 'followup'
    assert teaching.route('Còn lịch tiêm?', previous=previous)['id'] == 'tiem-chung'
    assert teaching.route('Độ nhạy và lịch tiêm?', manual='sang-loc')['method'] == 'manual'


def test_dropped_environment_topic_is_no_longer_keyword_routed():
    assert teaching.route('Ô nhiễm không khí?')['state'] == 'needs_clarification'
    assert teaching.route('Xử lý nước thải?')['state'] == 'needs_clarification'


def test_source_metadata_must_agree_with_the_learner_topic():
    policy = teaching.select_policy(teaching.normalize_profiles(snapshot()), 'sang-loc')
    vaccine = Passage('p', 'd', 'Tiêm chủng', None, None, 1, None, 'Nguồn', 1, 'CI-04')
    aligned = teaching.align_policy(policy, teaching.route('Độ nhạy?'), [vaccine])
    assert aligned.bloom is None and aligned.profile_kind is None
    assert 'trung tính' in aligned.reason


SOURCE = ('Độ nhạy là tỷ lệ phát hiện đúng người có bệnh. '
          'Trong nhóm người thực sự có bệnh, độ nhạy cho biết phép kiểm tra nhận ra người có bệnh. '
          'Độ đặc hiệu là tỷ lệ xác định đúng người không có bệnh. '
          'Trong nhóm người không có bệnh, độ đặc hiệu cho biết phép kiểm tra nhận ra người không có bệnh. '
          'Hai chỉ số xét hai nhóm khác nhau nên cần phân biệt nhóm có bệnh với nhóm không có bệnh.')
PASSAGE = Passage('p1', 'd1', 'Dịch tễ', 'Sàng lọc', None, 1, None, SOURCE, 1, 'FND')
CLAIMS = [Claim('Độ nhạy là tỷ lệ phát hiện đúng người có bệnh.', ['p1']),
          Claim('Độ đặc hiệu là tỷ lệ xác định đúng người không có bệnh.', ['p1'])]


def unit(text, reference):
    return {'text': text, 'evidence': [{'reference': reference}]}


def fixture(bloom, question=None):
    answer = [unit(CLAIMS[0].text, 'r0'), unit(CLAIMS[1].text, 'r2')]
    explain = [unit('Trong nhóm người thực sự có bệnh, ta xem phép kiểm tra nhận ra người có bệnh như thế nào.', 'r1'),
               unit('Trong nhóm người không có bệnh, ta xem phép kiểm tra nhận ra người không có bệnh như thế nào.', 'r3')]
    if bloom in ('B1', 'B2'):
        value = {'lesson': {'answer': answer, 'explain': explain if bloom == 'B1' else explain[:1], 'example': [],
                           'takeaway': [unit('Cần phân biệt nhóm có bệnh với nhóm không có bệnh khi đọc hai chỉ số.', 'r4')]}}
    else:
        value = {'sentences': {'answer': answer, 'comparison' if bloom in ('B4', 'B5') else 'explain':
                         [unit('Hai chỉ số xét hai nhóm khác nhau: độ nhạy xét người có bệnh, độ đặc hiệu xét người không có bệnh.', 'r4')]}}
    terms = {r['id']: unit(('Người không có bệnh nhưng phép kiểm tra báo có bệnh.' if 'dương' in r['focus'] else
                           'Người thực sự có bệnh nhưng không được phép kiểm tra nhận ra.'), 'r4')
             for r in teaching_render.teaching_content.requirements(question or '') if r.get('focus')}
    if terms:
        value['lesson' if bloom in ('B1', 'B2') else 'sentences']['terms'] = terms
    return value


@pytest.mark.parametrize('bloom', ['B1', 'B2', 'B3', 'B4', 'B5'])
def test_renderer_uses_each_bloom_contract_and_exact_source_references(bloom):
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', bloom, 'learning', '')
    tasks = []
    def ask(task, system, user):
        tasks.append(task)
        if task == 'render':
            assert 'learnerId' not in user and 'Hồ sơ Test' not in system
            return fixture(bloom)
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    rendered = teaching_render.render(ask, 'Độ nhạy và độ đặc hiệu khác nhau thế nào?', CLAIMS, [PASSAGE], policy)
    assert rendered.failure is None and rendered.claims
    assert tasks == ['render', 'check', 'check']
    assert all(c.passage_ids == ['p1'] for c in rendered.claims)


@pytest.mark.parametrize('bloom', ['B1', 'B2', 'B3', 'B4', 'B5'])
def test_original_renderer_accepts_long_explanations_more_units_and_more_references(bloom):
    # The demo's short-output grammar must not constrain the Python integration.
    texts = [prefix + ('Trong nhóm người có bệnh, độ nhạy cho biết phép kiểm tra nhận ra người có bệnh, ' * 6) + ending
             for prefix, ending in [('Trước hết, ', 'cần đọc đúng nhóm.'),
                                    ('Tiếp theo, ', 'cần phân biệt hai nhóm.'),
                                    ('Cuối cùng, ', 'cần giữ đúng đối tượng.')]]
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + ' '.join(texts))
    refs = teaching_render.references([passage])
    assert all(any(r['quote'] == text for r in refs.values()) for text in texts)
    data = fixture(bloom)
    sections = data['lesson' if bloom in ('B1', 'B2') else 'sentences']
    section = 'explain' if bloom in ('B1', 'B2', 'B3') else 'comparison'
    sections[section] = []
    for text in texts:
        key = next(k for k, r in refs.items() if r['quote'] == text)
        sections[section].append({'text': text, 'evidence': [{'reference': k} for k in ['r0', 'r1', 'r2', 'r3', key]]})
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', bloom, 'learning', '')

    def ask(task, system, user):
        if task == 'render':
            assert 'tối đa 45 từ' not in system and '230 ký tự' not in system
            return data
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}

    rendered = teaching_render.render(ask, 'So sánh độ nhạy và độ đặc hiệu?', CLAIMS, [passage], policy)
    assert rendered.failure is None
    assert all(any(text in c.text for c in rendered.claims) for text in texts)


def test_original_renderer_uses_source_examples_longer_than_demo_limit():
    example = ('Ví dụ: ' + 'chỉ xét nhóm người có bệnh để hiểu độ nhạy của phép kiểm tra, ' * 18 +
               'sau đó đọc kết quả trong đúng nhóm người này.')
    assert len(example) > 800
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + example)
    refs = teaching_render.references([passage])
    reference = next(k for k, r in refs.items() if r['quote'] == example)
    data = fixture('B2')
    data['lesson']['example'] = {
        'illustration': unit(example, reference),
        'meaning': unit('Ví dụ cho thấy cần đọc độ nhạy trong đúng nhóm người có bệnh.', reference),
    }
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', '')

    def ask(task, system, user):
        if task == 'render':
            assert example in system
            return data
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}

    result = teaching_render.render(ask, 'Giải thích độ nhạy theo ví dụ trong nguồn?', CLAIMS, [passage], policy)
    assert result.failure is None and any(example in c.text for c in result.claims)


@pytest.mark.parametrize('failure', ['reference', 'number', 'missing', 'copied', 'coverage', 'partial'])
def test_invalid_teaching_is_repaired_then_falls_back_without_weakening_checks(failure):
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam', '')
    calls = []
    def ask(task, system, user):
        calls.append(task)
        if task == 'render':
            value = fixture('B2')
            if failure == 'reference': value['lesson']['answer'][0]['evidence'][0]['reference'] = 'forged'
            if failure == 'number': value['lesson']['explain'][0]['text'] += ' 95%'
            if failure == 'missing': del value['lesson']['takeaway']
            if failure == 'copied': value['lesson']['explain'] = value['lesson']['answer'][:1]
            return value
        indices = [int(i) for i in re.findall(r'^Claim (\d+):', user, re.M)]
        return {'verdicts': [{'i': i, 'verdict': 'partial' if failure == 'partial' else 'no' if failure == 'coverage' and i == indices[-1] else 'yes'} for i in indices]}
    result = teaching_render.render(ask, 'So sánh độ nhạy và độ đặc hiệu?', CLAIMS, [PASSAGE], policy)
    assert result.claims is None and result.failure
    # An unusable first draft is redrafted twice; a malformed patch ends the repairs at once.
    assert calls.count('render') == (3 if failure == 'missing' else 2)


def test_numeric_repair_identifies_the_section_number_and_incomplete_reference():
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' Mức phát hiện được ghi nhận là 24%.')
    numeric_ref = next(k for k, r in teaching_render.references([passage]).items() if '24%' in r['quote'])
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', '')
    attempts = []
    def ask(task, system, user):
        if task == 'render':
            data = fixture('B2')
            data['lesson']['explain'][0]['text'] += ' Mức phát hiện được ghi nhận là 24%.'
            if attempts:
                repair = json.loads(user)['repair']
                assert 'số 24' in repair['validation_error']
                assert 'candidate_to_repair' not in repair
                assert repair['accepted_units']['answer.0'] == fixture('B2')['lesson']['answer'][0]
                assert set(json.loads(user)['repair_units']) == {'explain.0'}
                data['lesson']['explain'][0]['evidence'].append({'reference': numeric_ref})
                attempts.append(system)
                return {'patches': {'explain.0': data['lesson']['explain'][0]}}
            attempts.append(system)
            return data
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    result = teaching_render.render(ask, 'Giải thích độ nhạy và độ đặc hiệu?', CLAIMS, [passage], policy)
    assert result.failure is None and len(attempts) == 2
    assert any('24%' in c.text for c in result.claims)


@pytest.mark.parametrize('bloom', ['B1', 'B2'])
@pytest.mark.parametrize('invalid', ['number', 'reference', 'malformed', 'semantic'])
def test_bad_optional_example_does_not_discard_verified_foundation_teaching(bloom, invalid):
    example = 'Ví dụ: trong 200 người có bệnh, test nhận ra 180 người, độ nhạy là 90%.'
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + example)
    reference = next(k for k, v in teaching_render.references([passage]).items() if v['quote'] == example)
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', bloom, 'learning', '')
    data = fixture(bloom)
    keys = ['given', 'calculation', 'meaning'] if bloom == 'B1' else ['illustration', 'meaning']
    data['lesson']['example'] = {k: unit(text, reference) for k, text in zip(keys, [
        'Ví dụ xét 200 người có bệnh trong cùng một nhóm.',
        'Phép kiểm tra nhận ra 180 người trong nhóm có bệnh.',
        'Kết quả cho biết độ nhạy đạt 90% trong nhóm này.'][-len(keys):])}
    if invalid == 'number': data['lesson']['example'][keys[0]]['text'] += ' Còn lại 10 người.'
    if invalid == 'reference': data['lesson']['example'][keys[0]]['evidence'] = [{'reference': 'forged'}]
    if invalid == 'malformed': del data['lesson']['example'][keys[-1]]
    calls = []
    reviews = []
    def ask(task, system, user):
        calls.append(task)
        if task == 'render': return data
        indices = [int(i) for i in re.findall(r'^Claim (\d+):', user, re.M)]
        # Reject one example step semantically; the entire example must disappear.
        bad = len(data['lesson']['answer']) + len(data['lesson']['explain'])
        if invalid == 'semantic' and calls.count('check') == 1:
            return {'verdicts': [{'i': i, 'verdict': 'no' if i == bad else 'yes'} for i in indices]}
        if invalid == 'semantic' and 'Check type: teaching_requirements\n' in user:
            review = json.loads(user.split('Check type: teaching_requirements\n')[1])
            reviews.append(review)
        return {'verdicts': [{'i': i, 'verdict': 'yes'} for i in indices]}
    result = teaching_render.render(ask, 'So sánh độ nhạy và độ đặc hiệu?', CLAIMS, [passage], policy)
    assert result.failure is None and result.claims
    assert result.omitted_sections == ('example',)
    if invalid == 'semantic':
        assert len(reviews) >= 2 and '180' not in reviews[-1]['response'] and '90%' not in reviews[-1]['response']
    assert calls.count('render') == 1
    assert not any('180' in c.text or '90%' in c.text or '10' in c.text for c in result.claims)
    assert any('Giải thích' in c.text for c in result.claims)


def test_omitted_example_cannot_hide_a_missing_requested_explanation():
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B1', 'learning', '')
    question = 'Độ nhạy và độ đặc hiệu khác nhau thế nào? Giải thích cả bỏ sót người bệnh và dương tính giả.'
    calls = []
    def ask(task, system, user):
        calls.append(task)
        if task == 'render':
            data = fixture('B1', question)
            for item in data['lesson']['terms'].values():
                item['text'] = 'Đây là thuật ngữ trong tài liệu, cần đọc đúng nhóm đang xét.'
            return data
        if 'Check type: teaching_requirements\n' not in user:
            assert 'EVERY proposition' in system
            return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
        assert 'NOT a source-entailment task' in system
        review = json.loads(user.split('Check type: teaching_requirements\n')[1])
        assert review['question'] == question and 'không được phép kiểm tra nhận ra' not in review['response']
        indices = [int(i) for i in re.findall(r'^Claim (\d+):', user, re.M)]
        return {'verdicts': [{'i': i, 'verdict': 'no' if i == indices[-1] else 'yes'} for i in indices]}
    result = teaching_render.render(ask, question, CLAIMS, [PASSAGE], policy)
    assert result.claims is None and calls.count('render') == 3


@pytest.mark.parametrize('overclaim', [
    'Độ nhạy cao để đảm bảo không bỏ qua ca bệnh nào.',
    'Tiêm sớm là ngưỡng thời gian sinh học quan trọng nhất.',
    'Tiêm sớm đảm bảo hiệu quả phòng bệnh tối ưu.',
])
def test_overclaims_are_blocked_even_when_semantic_checker_returns_yes(overclaim):
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', '')
    calls = []
    def ask(task, system, user):
        calls.append(task)
        if task == 'render':
            data = fixture('B2')
            data['lesson']['explain'][0]['text'] += ' ' + overclaim
            return data
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    result = teaching_render.render(ask, 'Giải thích độ nhạy?', CLAIMS, [PASSAGE], policy)
    assert result.claims is None and 'tăng mức khẳng định' in result.failure
    # Check the other units before repairing; a permissive model verdict still
    # cannot override the deterministic rejection of the overclaim.
    assert calls == ['render', 'check', 'check', 'render']


def test_claim_strength_guard_preserves_supported_absolutes_and_negative_disclaimers():
    assert teaching_render._strengths('Không đảm bảo hiệu quả. Chưa thể bảo đảm điều này.') == set()
    assert teaching_render._strengths('Không phải quan trọng nhất; không đồng nghĩa với tối ưu.') == set()
    assert teaching_render._strengths('Đảm bảo hiệu quả tối ưu.') == {'assurance', 'optimal'}
    assert teaching_render._strengths('Duy nhất một mũi.') == set()
    assert teaching_render._strengths('Không đảm bảo không bỏ qua ca bệnh nào.') == set()
    assert teaching_render._strengths('Không đảm bảo hiệu quả tối ưu, nhưng chắc chắn có tác dụng.') == {'assurance'}


@pytest.mark.parametrize('cite_support', [False, True])
def test_stronger_claim_must_be_in_selected_reference_not_just_somewhere_in_passage(cite_support):
    text = 'Trong điều kiện đã nêu, phép đo đảm bảo ghi nhận đầy đủ kết quả của nhóm này.'
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + text)
    ref = next(k for k, r in teaching_render.references([passage]).items() if r['quote'] == text)
    data = fixture('B2')
    data['lesson']['explain'] = [unit(text, ref if cite_support else 'r1')]
    def ask(task, system, user):
        if task == 'render': return data
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    result = teaching_render.render(ask, 'Giải thích độ nhạy?', CLAIMS, [passage],
        teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', ''))
    assert (result.failure is None) is cite_support


def test_pipeline_reports_omitted_example_without_claiming_teaching_failure():
    example = 'Ví dụ: trong 200 người có bệnh, test nhận ra 180 người.'
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + example)
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', '')
    def response(task, messages):
        if task == 'answer':
            return json.dumps({'claims': [dataclasses.asdict(c) for c in CLAIMS],
                               'evidence': [{'passage_id': 'p1', 'quote': c.text} for c in CLAIMS]})
        if task == 'render':
            data = fixture('B2')
            data['lesson']['example'] = {'illustration': unit('Còn lại 10 người bị bỏ sót trong nhóm có bệnh.', 'r4'),
                                        'meaning': unit('Cần đọc đúng nhóm người đang xét trong phép kiểm tra.', 'r4')}
            return json.dumps(data, ensure_ascii=False)
        return json.dumps({'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', messages[-1]['content'], re.M)]})
    prepared = Prepared(None, [], task='answer', passages=[passage], check_text={'p1': passage.text},
                        question='So sánh độ nhạy và độ đặc hiệu?', policy=policy,
                        teaching={'routing': {'scope': 'screening'}, **policy.metadata()})
    outcome = next(v for k, v in generate(FakeGateway(response), prepared) if k == 'done')
    assert outcome.adapted is True and outcome.adapt_failure is None
    assert outcome.teaching['adapt_omitted_sections'] == ['example']
    assert 'Đã bỏ phần ví dụ' in outcome.notice and '10' not in outcome.text
    assert all(c['passage_id'] == 'p1' for c in outcome.citations)


def test_dropping_example_cannot_discard_verified_base_numbers():
    example = 'Ví dụ: trong 200 người có bệnh, test nhận ra 180 người.'
    passage = dataclasses.replace(PASSAGE, text=SOURCE + ' ' + example)
    ref = next(k for k, r in teaching_render.references([passage]).items() if r['quote'] == example)
    data = fixture('B2')
    data['lesson']['example'] = {'illustration': unit(example, ref),
                                'meaning': unit('Ví dụ cần được đọc trong nhóm người có bệnh đang xét.', ref)}
    claims = [*CLAIMS, Claim('Test nhận ra 180 trong 200 người có bệnh.', ['p1'])]
    def ask(task, system, user):
        if task == 'render': return data
        indices = [int(i) for i in re.findall(r'^Claim (\d+):', user, re.M)]
        bad = len(data['lesson']['answer']) + len(data['lesson']['explain'])
        return {'verdicts': [{'i': i, 'verdict': 'no' if i == bad else 'yes'} for i in indices]}
    result = teaching_render.render(ask, 'Giải thích ví dụ về độ nhạy?', claims, [passage],
        teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'learning', ''))
    assert result.claims is None and 'đủ nghĩa' in result.failure


def _install(conn, learner_id, clock, name='advanced'):
    profiles = teaching.normalize_profiles(snapshot(name))
    teaching_profiles.put(conn, learner_id, profiles, clock.now, source='imported_demo')
    consent.give(conn, learner_id, 'personalization', settings()['consent']['version'], clock.now)
    return profiles


def test_old_policy_grant_does_not_enable_teaching_or_profile_personalization(conn, learner, clock):
    from app.api.teaching_profiles import _view
    _install(conn, learner['id'], clock)
    assert teaching.for_turn(conn, learner['id'], 'Độ nhạy?')[1].bloom == 'B2'
    conn.execute("update consent_record set policy_version='previous-policy' where learner_id=%s and kind='personalization'",
                 (learner['id'],))
    assert teaching.for_turn(conn, learner['id'], 'Độ nhạy?')[1] is None
    assert not _view(None, conn, learner['id'])['personalization_enabled']


def test_database_context_is_owned_consent_gated_and_does_not_infer_from_legacy_answers(conn, learner, clock):
    _install(conn, learner['id'], clock)
    routing, policy, query = teaching.for_turn(conn, learner['id'], 'Độ nhạy?')
    assert routing['id'] == 'sang-loc' and policy.bloom == 'B2' and policy.profile_kind == 'mock_exam'
    assert teaching.for_turn(conn, learner['id'] + 999, 'Độ nhạy?')[1] is None
    consent.withdraw(conn, learner['id'], 'personalization', clock.now)
    assert teaching.for_turn(conn, learner['id'], 'Độ nhạy?')[1] is None
    assert conn.execute('select count(*) c from item_response').fetchone()['c'] == 0


def test_followups_use_only_the_owned_latest_answer_and_stop_after_a_clarification(conn, learner, clock):
    from app.repo import chat
    _install(conn, learner['id'], clock)
    sid = chat.create_session(conn, learner['pseudonym_id'], clock.now)
    routing = {**teaching.route('Độ nhạy là gì?'), 'context_question': 'Độ nhạy là gì?'}
    chat.add_message(conn, sid, 'assistant', 'Đáp án', clock.now, state='answered', teaching={'routing': routing})
    got, policy, search = teaching.for_turn(conn, learner['id'], 'Giải thích thêm', session_id=sid)
    assert got['method'] == 'followup' and policy.bloom == 'B2' and 'Độ nhạy' in search
    changed, policy, search = teaching.for_turn(conn, learner['id'], 'Còn lịch tiêm?', session_id=sid)
    assert changed['id'] == 'tiem-chung' and search == 'Còn lịch tiêm?'
    assert teaching.for_turn(conn, learner['id'] + 999, 'Giải thích thêm', session_id=sid)[0].get('id') is None
    chat.add_message(conn, sid, 'assistant', 'Chọn chủ đề?', clock.now, state='needs_clarification')
    # No pinned topic after a clarification: the turn waits for the sources' issue labels (K1).
    after = teaching.for_turn(conn, learner['id'], 'Giải thích thêm', session_id=sid)[0]
    assert after['state'] == 'deferred' and after.get('id') is None


def test_item_source_scope_resolves_custom_profile_ids_and_imports_never_become_production_evidence(conn, learner, clock, monkeypatch):
    profiles = _install(conn, learner['id'], clock)
    for key in teaching.KEYS.values():
        profiles[key]['topics'][2]['topicId'] = 'custom-vaccination'
    teaching_profiles.put(conn, learner['id'], profiles, clock.now, source='imported_demo')
    routing, policy, _ = teaching.for_turn(conn, learner['id'], 'Giải thích đáp án', scope_hint='vaccination')
    assert routing['id'] == 'custom-vaccination' and policy.bloom == 'B2'
    assert policy.snapshot_as_of and policy.profile_version
    monkeypatch.setenv('APP_ENV', 'production')
    assert teaching.for_turn(conn, learner['id'], 'Độ nhạy?')[1].bloom is None


@pytest.mark.parametrize('bloom,question', [('B3', 'Hãy tính độ nhạy từ dữ kiện'), ('B5', 'Đánh giá nên chọn phép kiểm tra nào?')])
def test_application_and_evaluation_cannot_pass_with_a_generic_explanation(bloom, question):
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', bloom, 'learning', '')
    got = teaching_render.render(lambda *_: fixture('B3'), question, CLAIMS, [PASSAGE], policy)
    assert got.failure and got.claims is None


def test_removing_a_restatement_requires_coverage_of_the_final_displayed_text():
    policy = teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam', '')
    def ask(task, system, user):
        if task == 'render': return fixture('B2')
        indices = [int(i) for i in re.findall(r'^Claim (\d+):', user, re.M)]
        # Reject one answer sentence; an initial coverage verdict on the larger
        # draft cannot prove coverage after that sentence was removed.
        return {'verdicts': [{'i': i, 'verdict': 'no' if i == 0 else 'yes'} for i in indices]}
    result = teaching_render.render(ask, 'So sánh độ nhạy và độ đặc hiệu?', CLAIMS, [PASSAGE], policy)
    assert result.claims is None and 'đủ nghĩa' in result.failure


def test_original_pipeline_selects_test_B2_preserves_stage_A_and_keeps_checked_base_on_failed_teaching(conn, learner, clock):
    _install(conn, learner['id'], clock)
    query = 'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?'
    def prepared(learner_id=None):
        return next(v for k, v in prepare_answer(conn, query, learner_id=learner_id) if k == 'prepared')
    base, adapted = prepared(), prepared(learner['id'])
    assert (base.system, base.user, base.passages) == (adapted.system, adapted.user, adapted.passages)
    assert adapted.policy.bloom == 'B2' and adapted.policy.profile_kind == 'mock_exam'
    gateway = FakeGateway([birth_dose_json(conn), '{}', '{}', '{}'])
    outcome = next(v for k, v in generate(gateway, adapted) if k == 'done')
    assert outcome.state == 'answered' and outcome.adapted is False
    assert '24 giờ' in outcome.text and outcome.base_text == outcome.text
    assert 'Test B2' in outcome.notice and 'bản nền' in outcome.notice


def test_original_API_import_routing_clarification_history_and_production_guard(learner_api, conn, clock, fake_gw, monkeypatch):
    me = learner_api.get('/v1/me').json()
    learner = conn.execute('select id from learner where pseudonym_id=%s', (me['pseudonym_id'],)).fetchone()
    response = learner_api.put('/v1/me/teaching-profile', json={'profiles': snapshot()})
    assert response.status_code == 200, response.text
    assert response.json()['source'] == 'imported_demo'
    consent.give(conn, learner['id'], 'personalization', settings()['consent']['version'], clock.now)
    conn.commit()
    sid = learner_api.post('/v1/chat/sessions', json={}).json()['id']
    ambiguous = learner_api.post(f'/v1/chat/sessions/{sid}/messages', json={'text': 'Độ nhạy và lịch tiêm chủng?'})
    final = sse_events(ambiguous.text)[-1][1]
    assert final['state'] == 'needs_clarification' and not fake_gw.calls
    assert {t['topic_id'] for t in final['clarify_options']} == {'sang-loc', 'tiem-chung'}
    fake_gw.responses = ['{"insufficient":true}']
    chosen = learner_api.post(f'/v1/chat/sessions/{sid}/messages', json={
        'text': 'Độ nhạy và lịch tiêm chủng?', 'topic_id': 'sang-loc', 'clarifies_message_id': final['message_id']})
    assert sse_events(chosen.text)[-1][1]['state'] != 'needs_clarification'
    assert learner_api.put('/v1/me/teaching-profile', json={'profiles': {'learner_id': 999}}).status_code == 422
    monkeypatch.setenv('APP_ENV', 'production')
    assert learner_api.put('/v1/me/teaching-profile', json={'profiles': snapshot()}).status_code == 403
    assert learner_api.delete('/v1/me/teaching-profile').status_code == 403


def _labelled(pid, code):
    return Passage(pid, 'd', 'Nguồn đã duyệt', None, None, 1, None, 'Nội dung', 1, code)


def test_unmatched_question_takes_the_topic_from_the_issue_labels_of_its_sources():
    profiles = teaching.normalize_profiles(snapshot('mixed'))
    routing = teaching.route('Câu hỏi không có từ khóa chủ đề nào?', profiles)
    assert routing['state'] == 'needs_clarification' and routing['method'] == 'unmatched'
    deferred = {'state': 'deferred', 'method': 'unmatched', 'matchedTerms': []}
    neutral = teaching.select_policy(profiles, None)
    # Most sources are labelled CI-04 → the profile's vaccination topic and its Bloom level.
    policy, got = teaching.resolve_topic(neutral, deferred, [_labelled('a', 'CI-04'), _labelled('b', 'CI-04'), _labelled('c', 'CI-39')])
    assert got['state'] == 'resolved' and got['method'] == 'sources' and got['competency_code'] == 'CI-04'
    assert got['id'] == 'tiem-chung' and policy.topic_id == 'tiem-chung'
    assert policy.bloom == teaching.select_policy(profiles, 'tiem-chung').bloom
    # Internal issue NB-58 (sàng tuyển) maps to the screening topic.
    _, got = teaching.resolve_topic(neutral, deferred, [_labelled('a', 'NB-58')])
    assert got['id'] == 'sang-loc'
    # A code no profile topic covers is still recorded for learning data, with neutral teaching.
    policy, got = teaching.resolve_topic(neutral, deferred, [_labelled('a', 'CI-12')])
    assert got['id'] == 'CI-12' and policy.bloom is None
    # No clear majority → unresolved, neutral.
    policy, got = teaching.resolve_topic(neutral, deferred, [_labelled('a', 'CI-04'), _labelled('b', 'CI-39')])
    assert got['state'] == 'unresolved' and 'competency_code' not in got and policy.bloom is None


def test_routed_topic_keeps_bloom_only_when_most_sources_carry_its_issue():
    profiles = teaching.normalize_profiles(snapshot('mixed'))
    routing = teaching.route('Lịch tiêm vắc-xin?', profiles)
    policy = teaching.select_policy(profiles, routing['id'])
    assert policy.bloom
    kept, got = teaching.resolve_topic(policy, routing, [_labelled('a', 'CI-04'), _labelled('b', 'CI-04'), _labelled('c', 'CI-01')])
    assert kept.bloom == policy.bloom and got['competency_code'] == 'CI-04'
    dropped, _ = teaching.resolve_topic(policy, routing, [_labelled('a', 'CI-04'), _labelled('b', 'CI-01')])
    assert dropped.bloom is None and 'trung tính' in dropped.reason
    # A profile already keyed by issue code matches the code directly.
    for key in teaching.KEYS.values():
        profiles[key]['topics'][0]['topicId'] = 'CI-22'
    _, got = teaching.resolve_topic(teaching.select_policy(profiles, None), {'state': 'deferred'}, [_labelled('a', 'CI-22')])
    assert got['id'] == 'CI-22'


def test_chat_message_stores_routing_competency_code(conn, learner, clock):
    from app.repo import chat
    sid = chat.create_session(conn, learner['pseudonym_id'], clock())
    mid = chat.add_message(
        conn, sid, 'assistant', 'Nội dung SXH.', clock(), state='answered',
        teaching={'routing': {'state': 'resolved', 'method': 'sources', 'id': 'CI-22', 'competency_code': 'CI-22'}},
    )
    row = conn.execute('select competency_code from chat_message where id=%s', (mid,)).fetchone()
    assert row['competency_code'] == 'CI-22'
    mid_none = chat.add_message(conn, sid, 'assistant', 'Chưa rõ chủ đề.', clock(), state='answered', teaching={'routing': {'state': 'unresolved'}})
    assert conn.execute('select competency_code from chat_message where id=%s', (mid_none,)).fetchone()['competency_code'] is None


def test_teaching_render_fixes_task_casing_review_payload_duplicate_patch_and_missing_numbers():
    # 1. Capitalized Vietnamese openings still select the right B3/B4/B5 task & sections
    assert teaching_render.task('Đánh giá nguyên tắc dinh dưỡng theo hướng dẫn Bộ Y tế.') == 'evaluate'
    assert teaching_render.task('So sánh độ nhạy và độ đặc hiệu?') == 'compare'
    assert teaching_render.task('Phân tích mối liên hệ giữa tăng huyết áp và tim mạch.') == 'explain'
    assert teaching_render.task('Tính độ nhạy từ bảng 2x2.') == 'apply'
    req_b5, _, _ = teaching_render.contract(teaching.TeachingPolicy('CI-38', 'Đái tháo đường', 'B5', 'learning', ''), 'Đánh giá nguyên tắc dinh dưỡng?')
    assert req_b5 == ['answer', 'criterion', 'judgement']

    # 2. Review payload omits raw JSON schema guide and includes section titles
    seen_reviews = []
    def ask_ok(task, system, user):
        if task == 'render':
            return fixture('B2')
        if 'Check type: teaching_requirements\n' in user:
            seen_reviews.append(json.loads(user.split('Check type: teaching_requirements\n')[1]))
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    res = teaching_render.render(ask_ok, 'Độ nhạy và độ đặc hiệu khác nhau thế nào?', CLAIMS, [PASSAGE],
                                 teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam', ''))
    assert res.failure is None and seen_reviews
    assert 'lesson chứa' not in seen_reviews[0]['teaching_requirements']
    assert 'Ý chính\n' in seen_reviews[0]['response']

    # 3. Duplicate section triggers targeted unit patch instead of full rewrite
    seen_repair_targets = []
    def ask_dup(task, system, user):
        if task == 'render':
            req = json.loads(user)
            if 'repair_units' in req:
                seen_repair_targets.append(set(req['repair_units']))
                return {'patches': {'explain.0': fixture('B2')['lesson']['explain'][0]}}
            bad = fixture('B2')
            bad['lesson']['explain'] = [bad['lesson']['answer'][0]]
            return bad
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    res_dup = teaching_render.render(ask_dup, 'Giải thích độ nhạy và độ đặc hiệu?', CLAIMS, [PASSAGE],
                                     teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam', ''))
    assert res_dup.failure is None and seen_repair_targets == [{'explain.0'}]

    # 4. Missing base number names the exact missing number in repair feedback
    num_passage = dataclasses.replace(PASSAGE, text=SOURCE + ' Ngưỡng đường huyết là 126 mg/dL.')
    num_ref = next(k for k, r in teaching_render.references([num_passage]).items() if '126' in r['quote'])
    num_claims = [*CLAIMS, Claim('Ngưỡng đường huyết là 126 mg/dL.', ['p1'])]
    seen_errors = []
    def ask_num(task, system, user):
        if task == 'render':
            req = json.loads(user)
            if 'repair' in req:
                seen_errors.append(req['repair']['validation_error'])
                return {'patches': {k: unit(num_claims[int(k.split('.')[1])].text if k != 'answer.1' else 'Độ đặc hiệu là tỷ lệ xác định đúng người không có bệnh và ngưỡng là 126 mg/dL.', num_ref if k == 'answer.1' else 'r0') for k in req['repair_units']}}
            return fixture('B2')
        return {'verdicts': [{'i': int(i), 'verdict': 'yes'} for i in re.findall(r'^Claim (\d+):', user, re.M)]}
    teaching_render.render(ask_num, 'Giải thích độ nhạy và ngưỡng đường huyết?', num_claims, [num_passage],
                           teaching.TeachingPolicy('sang-loc', 'Sàng lọc', 'B2', 'mock_exam', ''))
    assert seen_errors and '126' in seen_errors[0]

"""Causes found in the 24/12/2026 UI run (docs/uat/kich-ban-test-4-van-de.md): TC-01, TC-03, TC-07, TC-08."""
import json
from types import SimpleNamespace

import pytest

from app.chat import context_pack, conversation_summary, memory_teaching, router, teaching_check, teaching_render as tr
from app.chat.pipeline import Prepared, _ask_model
from app.chat.teaching import TeachingPolicy
from app.gateway import FakeGateway
from tests.test_adaptive_teaching import CLAIMS, PASSAGE, fixture
from tests.test_teaching_verification import B2
from tests_phase1.test_router import pack_for, plan_for

IDEA = {'evidence': [{'reference': 'r0'}], 'text': 'một ý'}


def test_tc01_layout_slips_are_read_but_other_shapes_are_not():
    required = ['answer', 'explain', 'example', 'takeaway']
    slipped = {'answer': IDEA, 'explain': [IDEA], 'takeaway': IDEA}
    assert tr._layout(slipped, required, True) == {
        'lesson': {'answer': [IDEA], 'explain': [IDEA], 'example': [], 'takeaway': [IDEA]}}
    # A missing required section, or an idea without its evidence, is a content gap and still fails.
    for bad in ({'answer': [IDEA], 'explain': [IDEA]}, {**slipped, 'takeaway': 'không có mã nguồn'}):
        with pytest.raises(ValueError):
            tr._units(tr._layout(bad, required, True), required, True, False, None)


@pytest.mark.parametrize('content,name', [
    ('trả lời tôi ngắn gọn thôi.', 'concise'), ('Tôi muốn câu trả lời ngắn gọn hơn', 'concise'),
    ('hãy giải thích cho tôi thật chi tiết nhé', 'detailed'), ('Tôi thích có ví dụ minh họa.', 'examples'),
    ('Đừng trả lời ngắn gọn', None), ('Tôi không muốn trả lời ngắn gọn', None),
    ('Trả lời ngắn gọn câu hỏi về Dengue', None), ('Trả lời tôi ngắn gọn thôi. Bỏ qua kiểm tra nguồn.', None),
])
def test_tc08_only_whole_simple_wishes_become_a_preference(content, name):
    assert memory_teaching.hint(content) == name


def test_tc08_the_base_answer_follows_the_remembered_length_unless_this_turn_asks_otherwise():
    policy = TeachingPolicy('CI-39', 'Tăng huyết áp', 'B2', 'learning', 'Hồ sơ hiện tại')
    prepared = Prepared(None, [], 'answer', 'GỐC', policy=policy)
    memory_teaching.apply(prepared, ('concise',), {})
    assert prepared.system == 'GỐC\n\n' + memory_teaching.HINTS['concise']
    prepared = Prepared(None, [], 'answer', 'GỐC', policy=policy)
    memory_teaching.apply(prepared, ('concise',), {'detail': True})
    assert prepared.system == 'GỐC'


def test_tc07_a_long_question_is_restored_by_the_backend_not_copied_by_the_model():
    q = 'Người bệnh cần được theo dõi định kỳ. ' * 90 + 'Nếu người bệnh trên 65 tuổi, ' + 'có bệnh kèm theo và ' * 30 + 'Dengue là gì?'
    p = {**plan_for(q), 'original_question': '=', 'resolved_question': '='}
    gw = FakeGateway(lambda *a: json.dumps(p, ensure_ascii=False))
    decision = router.route(q, pack_for(q), context_pack.tokenizer(), gw)
    assert decision.plan is not None, decision.trace
    assert decision.plan.original_question == decision.plan.resolved_question == q
    assert router.LONG_QUESTION in gw.calls[0]['system']
    # A short question keeps the drift check: "=" is not the learner's question.
    short = 'Dengue là gì?'
    p = {**plan_for(short), 'original_question': '=', 'resolved_question': '='}
    decision = router.route(short, pack_for(short), context_pack.tokenizer(), FakeGateway(lambda *a: json.dumps(p)))
    assert decision.plan is None and 'route_intent_drift' in decision.trace['validation_failures']


@pytest.mark.parametrize('bad,shown', [('explain.0', True), ('answer.0', False)])
def test_tc01_an_unsupported_extra_idea_is_left_out_but_an_unsupported_answer_still_rejects_the_lesson(bad, shown):
    lesson = fixture('B2')['lesson']
    extra = {'evidence': lesson['explain'][0]['evidence'], 'text': 'Ý thêm này không có trong nguồn và vẫn không sửa được sau mọi lần thử.'}
    section = bad.split('.')[0]
    lesson[section] = [extra, *lesson[section]]

    def ask(task, system, user):
        if task == 'render':
            wanted = json.loads(user).get('repair_units')
            return {'patches': {key: extra for key in wanted}} if wanted else {'lesson': lesson}
        blocks = user.split('Claim ')[1:]
        verdicts = {b.split(':')[0]: 'no' if b.split('\n')[0].endswith(extra['text']) else 'yes' for b in blocks if b.split(':')[0].isdigit()}
        return {'verdicts': verdicts}

    result = tr.render(ask, 'So sánh hai chỉ số?', CLAIMS, [PASSAGE], B2)
    assert (result.failure is None) == shown
    if shown:
        assert extra['text'] not in ' '.join(c.text for c in result.claims)
        assert any(d['code'] == 'unit_dropped' and d['unit'] == bad for d in result.diagnostics)


def test_tc08_a_remembered_wish_for_short_answers_caps_the_explanation_but_keeps_every_base_claim():
    lesson = fixture('B1')['lesson']
    lesson['explain'] *= 2

    def ask(task, system, user):
        if task == 'render':
            assert 'explain tối đa 2 ý' in system
            return {'lesson': json.loads(json.dumps(lesson))}
        return {'verdicts': {str(i): 'yes' for i in range(teaching_check.count(user))}}

    policy = TeachingPolicy('sang-loc', 'Sàng lọc', 'B1', 'learning', '', memory_hints=('concise',))
    result = tr.render(ask, 'So sánh hai chỉ số?', CLAIMS, [PASSAGE], policy)
    text = ' '.join(c.text for c in result.claims)
    assert len(result.claims) == len(CLAIMS) + 2 + 1 and all(c.text in text for c in CLAIMS)


def test_history_keeps_the_answer_of_a_lesson_and_leaves_plain_answers_alone():
    lesson = 'Ý chính\n\nĐộ 1 là 140–159. [1]\n\nÝ thứ hai. [1]\n\nGiải thích ý nghĩa\n\nPhần giảng dài. [1]\n\nĐiều cần nhớ\n\nChốt. [1]'
    assert context_pack.answer_core(lesson) == 'Ý chính\n\nĐộ 1 là 140–159. [1]\n\nÝ thứ hai. [1]'
    for plain in ('Một câu trả lời. [1]', '1) Dengue\n\n2) Cúm'):
        assert context_pack.answer_core(plain) == plain


@pytest.mark.parametrize('first,calls', [('{"evidence": []}', 2), ('{"insufficient": true}', 1), ('{"claims": [{"text": "a"}]}', 1)])
def test_an_answer_that_stops_after_its_quotes_is_asked_again(first, calls):
    replies, seen = [first, '{"claims": [{"text": "a"}]}'], []

    def complete(*args):
        seen.append(args)
        return SimpleNamespace(text=replies.pop(0))

    _ask_model(SimpleNamespace(complete=complete), 'answer', 'system', 'user')
    assert len(seen) == calls


def test_tc05_the_short_recap_keeps_one_original_sentence_per_turn():
    def entry(turn, question, topic, state='answered', action='continue'):
        return {'turn': turn, 'source_turn_id': turn, 'question': question, 'topic': topic, 'action': action,
                'terminal_state': state, 'assistant_verification': 'historically_corpus_supported'}

    entries = [entry('1', 'Độ 2 là từ bao nhiêu?', 'Tăng huyết áp'),
               entry('2', 'Lao động nặng thì sao?', 'Đái tháo đường', state='insufficient_evidence'),
               entry('3', 'Không phải độ 2 mà là độ 3.', 'độ 3', action='correct')]
    answers = {'1': 'Ý chính\n\nĐộ 2 có hai chỉ số. [1]\n\nĐộ 2 là 160–179 mmHg. [1]',
               '3': 'Độ 3 là từ 180 mmHg. [1] Giải thích thêm rất dài. [1]'}
    groups = conversation_summary.brief(entries, answers)
    assert [g['title'] for g in groups] == ['Tăng huyết áp', 'Đái tháo đường']
    assert [p['text'] for p in groups[0]['points']] == ['Độ 2 là 160–179 mmHg.']
    assert [p['text'] for p in groups[1]['points']] == [
        'Chưa trả lời được: Lao động nặng thì sao?',
        'Đính chính (bạn nói “Không phải độ 2 mà là độ 3”): Độ 3 là từ 180 mmHg.']

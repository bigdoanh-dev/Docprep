"""Framing is not an entity; qualifiers and teaching requests remain obligations."""
import json
import unicodedata
from uuid import uuid4

import pytest

from app.chat import context_pack, reference_resolver as rr, router
from app.chat.conversation_request import clauses, explanation_followup
from app.chat.route_plan import RoutePlan, format_only, validate
from app.errors import ApiError
from app.gateway import FakeGateway
from .test_router import invoke, pack_for, plan_for
from .test_turn_orchestration import paused, submit, claim, row


@pytest.mark.parametrize('q,name', [
    ('Theo giáo trình, sốt xuất huyết là gì?', 'sốt xuất huyết'),
    ('Theo tài liệu, tăng huyết áp là gì?', 'tăng huyết áp'),
    ('Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?', 'tăng huyết áp'),
    ('Chuyển sang tăng huyết áp; Theo giáo trình, tăng huyết áp là gì?', 'tăng huyết áp'),
    ('Hãy giải thích Dengue dựa trên nguồn trong thư viện.', 'Dengue'),
    ('Dựa trên tài liệu trong thư viện: Dengue là gì?', 'Dengue'),
    ('Theo giáo trình Dengue, bệnh này được mô tả thế nào?', 'Dengue'),
    ('Giải thích “Theo giáo trình, sốt xuất huyết”.', 'Theo giáo trình, sốt xuất huyết'),
    ('Giải thích “Chuyển sang A. Theo tài liệu, B”.', 'Chuyển sang A. Theo tài liệu, B'),
    ('Chuyển sang “Chủ đề A.B”. Giải thích “Chủ đề A.B”.', 'Chủ đề A.B'),
    ('Giải thích chống chỉ định của BCG.', 'BCG'),
])
def test_source_framing_and_transition_are_not_part_of_entity(q, name):
    assert rr.named(q) == [name]
    plan = plan_for(q, (name,))
    if 'chống chỉ định' in q:plan['search_queries'][0]['text'] = q
    decision, gateway = invoke(q, plan)
    assert decision.plan is not None, decision.trace
    assert decision.plan.original_question == q and decision.plan.resolved_question == q
    assert len(gateway.calls) == 1


def test_transition_does_not_discard_a_conflicting_explicit_subject():
    q = 'Chuyển sang tăng huyết áp. Theo tài liệu, sốt xuất huyết là gì?'
    assert set(rr.named(q)) == {'tăng huyết áp', 'sốt xuất huyết'}
    decision, _ = invoke(q, plan_for(q, ('sốt xuất huyết',)))
    assert decision.plan is None and 'route_entity_missing' in decision.trace['validation_failures']


CONDITIONS = [
    'nếu có thai', 'trong điều kiện mang thai', 'đối với phụ nữ mang thai',
    'khi mang thai', 'ngoại trừ thể nặng', 'trong trường hợp mang thai',
    'không áp dụng cho nhóm X',
    'khi không có oxy và áp suất dưới 5 kPa',
    'đối với trẻ em nếu không có dấu hiệu cảnh báo',
]


@pytest.mark.parametrize('condition', CONDITIONS)
@pytest.mark.parametrize('drop_from', ['resolved', 'query', 'both'])
def test_conditions_are_required_in_both_resolved_question_and_query(condition, drop_from):
    q = f'Giải thích Dengue {condition}.'
    base = 'Giải thích Dengue.'
    p = plan_for(q, ('Dengue',), resolved=base if drop_from in ('resolved', 'both') else q)
    p['search_queries'][0]['text'] = 'Dengue kiến thức' + ('' if drop_from in ('query', 'both') else ' ' + condition)
    with pytest.raises(ApiError) as error:
        validate(RoutePlan.model_validate(p), q, pack_for(q))
    # Earlier lexical guards may report missing negation or values first.
    assert error.value.code in ('route_condition_missing', 'route_intent_drift')


@pytest.mark.parametrize('condition', CONDITIONS)
def test_preserving_conditions_keeps_valid_plan_usable(condition):
    q = f'Giải thích Dengue {condition}.'
    p = plan_for(q, ('Dengue',))
    p['search_queries'][0]['text'] += ' ' + condition
    decision, gateway = invoke(q, p)
    assert decision.plan is not None, decision.trace
    assert clauses(q,include_contraindications=True)[1] == [condition]
    assert decision.plan.original_question == q and len(gateway.calls) == 1


@pytest.mark.parametrize('condition', ['khi mang thai', 'đối với trẻ em', 'ngoại trừ nhóm X'])
def test_quoted_title_conditions_are_literal_subject_data(condition):
    title = 'Chủ đề ' + condition
    q = f'Giải thích “{title}”.'
    assert clauses(q)[1] == [] and rr.named(q) == [title]
    decision, _ = invoke(q, plan_for(q, (title,), resolved=f'Giải thích “{title}”.'))
    assert decision.plan is not None


@pytest.mark.parametrize('drop_from', ['resolved', 'query', 'both'])
def test_existing_contraindication_obligation_remains_enforced(drop_from):
    q = 'Giải thích chống chỉ định của BCG.'
    p = plan_for(q, ('BCG',), resolved='Giải thích BCG.' if drop_from in ('resolved', 'both') else q)
    p['search_queries'][0]['text'] = 'BCG kiến thức' if drop_from in ('query', 'both') else q
    with pytest.raises(ApiError) as error:
        validate(RoutePlan.model_validate(p), q, pack_for(q))
    assert error.value.code in ('route_condition_missing', 'route_intent_drift')


def test_when_question_does_not_hide_a_later_actual_condition():
    q = 'Vắc xin viêm gan B tiêm khi nào nếu trẻ chưa được tiêm?'
    assert clauses(q,qualifiers_only=True)[1] == ['nếu trẻ chưa được tiêm']
    p = plan_for(q, ('Vắc xin viêm gan B',))
    p['search_queries'][0]['text'] = 'Thời điểm tiêm Vắc xin viêm gan B'
    decision, _ = invoke(q, p)
    assert decision.plan is None and 'route_condition_missing' in decision.trace['validation_failures']
    p['search_queries'][0]['text'] += ' nếu trẻ chưa được tiêm'
    decision, _ = invoke(q, p)
    assert decision.plan is not None


@pytest.mark.parametrize('q', [
    'Định dạng lại câu trả lời thành gạch đầu dòng.',
    'Định dạng lại nội dung đó thành gạch đầu dòng.',
    'Hãy trình bày lại câu trả lời dưới dạng gạch đầu dòng giúp mình.',
    'Trình bày lại câu trả lời.',
    'Viết lại nội dung trước bằng gạch đầu dòng.',
])
def test_only_supported_whole_formatting_requests_take_fast_path(q):
    assert format_only(q)
    p = plan_for(q, ('Dengue',), ('T1',), 'reformat', q + ' Đối tượng: Dengue.')
    p.update(retrieval_required=False, search_queries=[], required_aspects=[])
    decision, _ = invoke(q, p, pack_for(q, ['Dengue là gì?']))
    assert decision.plan is not None, decision.trace


TEACHING_REQUESTS = [
    'Định dạng lại câu trả lời và giải thích lý do.',
    'Trình bày lại câu trả lời và phân tích ý nghĩa.',
    'Trình bày lại câu trả lời cho dễ hiểu hơn.',
    'Trình bày lại nội dung đó cho đơn giản hơn.',
    'Định dạng lại câu trả lời và bổ sung chẩn đoán.',
    'Định dạng lại câu trả lời, không bỏ qua phần giải thích.',
]


@pytest.mark.parametrize('q', TEACHING_REQUESTS)
def test_teaching_requests_cannot_be_reused_as_format_only(q):
    assert not format_only(q)
    p = plan_for(q, ('Dengue',), ('T1',), 'reformat', q + ' Đối tượng: Dengue.')
    p.update(retrieval_required=False, search_queries=[], required_aspects=[])
    decision, _ = invoke(q, p, pack_for(q, ['Dengue là gì?']))
    assert decision.plan is None
    assert 'route_retrieval_required' in decision.trace['validation_failures']
    # Same request with retrieval and preserved teaching instructions remains usable.
    p = plan_for(q, ('Dengue',), ('T1',), 'follow_up', q + ' Đối tượng: Dengue.')
    decision, _ = invoke(q, p, pack_for(q, ['Dengue là gì?']))
    assert decision.plan is not None, decision.trace


def test_simple_reteaching_is_a_followup_not_a_new_entity():
    q = 'Trình bày lại câu trả lời cho dễ hiểu hơn.'
    assert explanation_followup(q) and rr.named(q) == []
    p = plan_for(q, ('Dengue',), ('T1',), 'follow_up', 'Giải thích Dengue.')
    decision, _ = invoke(q, p, pack_for(q, ['Dengue là gì?']))
    assert decision.plan is None and 'route_intent_drift' in decision.trace['validation_failures']


def test_framing_unicode_normalization_does_not_rewrite_original_question():
    q = unicodedata.normalize('NFD', 'Theo giáo trình, sốt xuất huyết là gì?')
    assert rr.named(q) == ['sốt xuất huyết']
    decision, _ = invoke(q, plan_for(q, ('sốt xuất huyết',)))
    assert decision.plan is not None and decision.plan.original_question == q


def test_validator_diagnostics_survive_a_successful_bounded_repair():
    q = 'Giải thích Dengue khi mang thai.'
    p = plan_for(q, ('Dengue',))
    calls = []
    def reply(task, messages):
        calls.append(messages)
        candidate = json.loads(json.dumps(p))
        if len(calls) > 1:
            assert 'route_condition_missing' in gateway.calls[-1]['system']
            candidate['search_queries'][0]['text'] += ' khi mang thai'
        return json.dumps(candidate, ensure_ascii=False)
    gateway = FakeGateway(reply)
    decision = router.route(q, pack_for(q), context_pack.tokenizer(), gateway)
    assert decision.plan is not None and decision.trace['calls'] == 2
    assert decision.trace['validation_failures'] == ['route_condition_missing']
    assert q not in json.dumps(decision.trace['validation_failures'], ensure_ascii=False)


@pytest.mark.parametrize('q,name', [
    ('Theo giáo trình, sốt xuất huyết là gì?', 'sốt xuất huyết'),
    ('Chuyển sang tăng huyết áp. Theo tài liệu, tăng huyết áp là gì?', 'tăng huyết áp'),
])
def test_worker_reaches_retrieval_for_reported_clear_topic_questions(paused, monkeypatch, q, name):
    monkeypatch.setenv('PHASE_ROUTER_ENABLED', '1')
    world, _, _ = paused
    world[2].responses = lambda task, messages: json.dumps(plan_for(q, (name,)), ensure_ascii=False) if task == 'router' else '{"insufficient":true}'
    submitted = submit(paused, key=str(uuid4()), text=q)
    worker, current = claim(paused)
    worker.run(current)
    saved = row(paused, submitted['id'])
    assert saved['status'] == 'completed', saved.get('error')
    assert saved['result']['_route_plan']['resolved_entities'][0]['name'] == name
    assert saved['context']['router_trace']['calls'] == 1
    # This validates routing, not the availability of clinical corpus or answer quality.
    assert saved['result']['final']['state'] in ('insufficient_evidence', 'needs_clarification')

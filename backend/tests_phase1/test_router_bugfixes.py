"""Focused routing regressions; scripted semantics are not medical E2E acceptance."""
import unicodedata
import pytest
from app.chat import semantic_planner as sp, reference_resolver as rr
from app.chat.route_plan import format_only
from app.errors import ApiError
from app.repo import long_term
from .test_router import pack_for


@pytest.mark.parametrize('q',[
    'Còn tăng huyết áp thì sao?', 'Mình muốn tìm hiểu về tăng huyết áp.',
    'Chuyển sang tăng huyết áp.', 'Tăng huyết áp có nguy hiểm không?',
])
def test_new_subject_can_escape_history_catalog(q):
    p=pack_for(q,['Dengue là gì?']); f=sp.facts(q,p)
    start=q.index('tăng huyết áp') if 'tăng huyết áp' in q else 0
    text=q[start:start+13]
    s=sp.Semantics(task=None if f['task_locked'] else 'explain',targets=[],
        new_entities=[] if f['locked'] else [{'text':text,'start':start,'end':start+len(text)}],
        axes=[] if f['axes_locked'] else ['nội dung'],new_information=True,clarification=None,risk='low')
    plan,_=sp.compile_plan(q,p,f,s)
    assert [rr.norm(e.name) for e in plan.resolved_entities]==['tăng huyết áp']
    assert plan.topic_action=='switch' and not plan.referenced_turn_ids
    assert 'Dengue' not in plan.search_queries[0].text


@pytest.mark.parametrize('q',[
    'Hôm qua tôi đọc tài liệu về Dengue. Dengue là gì?',
    'Trong tình huống giả định, bệnh nhân được tiêm chủng hôm qua.',
    'Một bệnh nhân sốt từ hôm kia, hãy giải thích nguyên tắc đánh giá tình huống.',
])
def test_temporal_medical_content_is_not_memory_intent(q):
    assert not long_term.requested(q)


@pytest.mark.parametrize('q',[
    'Nêu triệu chứng Dengue dưới dạng gạch đầu dòng.',
    'Giải thích tăng huyết áp bằng bảng.',
    'Bổ sung nguyên nhân và trình bày ngắn gọn.',
])
def test_content_with_presentation_is_not_reuse(q):
    assert not format_only(q)


@pytest.mark.parametrize('q',[
    'Phân tích phát biểu không phải Alpha mà là Beta.',
    'Giải thích câu “không phải Alpha mà là Beta”.',
    'Nếu không phải Alpha mà là Beta thì sao?',
    'Không phải Alpha mà là Beta?',
])
def test_embedded_negation_is_not_correction(q):
    assert rr.correction(q) is None


@pytest.mark.parametrize('q',['Dengue la gi?','Bạn cho mình hỏi Dengue là gì?',
    unicodedata.normalize('NFD','Dengue là gì?')])
def test_definition_normalization(q):
    assert rr.named(q)==['Dengue']


def test_numeric_ordinal_with_so_marker():
    assert rr.ordinal_request('Giải thích câu hỏi số 3.')==('turn',3)


def semantics(f,**kw):
    return sp.Semantics(**{'task':None if f['task_locked'] else 'explain','targets':[],
        'axes':[] if f['axes_locked'] else ['nội dung'],'new_information':f['information_requirement']!='reuse',
        'clarification':None,'risk':'low',**kw})


@pytest.mark.parametrize('entity',[
    {'text':'Beta','start':0,'end':4}, {'text':'Beta','start':90,'end':94},
    {'text':'foreign','start':0,'end':7}, {'text':'Beta','start':None,'end':4},
])
def test_fabricated_or_misaligned_spans_cannot_enter_plan(entity):
    q='Còn Beta thì sao?';p=pack_for(q,['Alpha là gì?']);f=sp.facts(q,p)
    with pytest.raises(ApiError,match='semantic_entity_span_invalid'):
        sp.compile_plan(q,p,f,semantics(f,new_entities=[entity]))


def test_pronoun_cannot_be_fabricated_as_current_entity():
    q='Nó thì sao?';p=pack_for(q);f=sp.facts(q,p)
    with pytest.raises(ApiError,match='semantic_entity_reference_invalid'):
        sp.compile_plan(q,p,f,semantics(f,new_entities=[{'text':'Nó'}]))


def test_unknown_explicit_question_cannot_select_old_catalog_only():
    q='Còn Beta thì sao?';p=pack_for(q,['Alpha là gì?']);f=sp.facts(q,p)
    with pytest.raises(ApiError,match='semantic_reference_conflict'):
        sp.compile_plan(q,p,f,semantics(f,targets=['E1'],relation='continue'))


@pytest.mark.parametrize('q',[
    'So sánh chủ đề đầu tiên và chủ đề hiện tại.',
    'So sánh chủ đề thứ nhất và thứ ba.',
])
def test_multi_reference_keeps_every_requested_target(q):
    p=pack_for(q,['Alpha là gì?','Beta là gì?','Gamma là gì?'])
    p.data['prior_active_topic']={'id':'gamma','title':'Gamma'}
    f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,semantics(f))
    assert {e.name for e in plan.resolved_entities}=={'Alpha','Gamma'}
    assert set(plan.referenced_turn_ids)=={p.reference_map['T1'],p.reference_map['T3']}


def test_recent_two_questions_are_exactly_two_with_stable_aliases():
    q='Nhắc lại hai câu hỏi vừa rồi.';p=pack_for(q,['Alpha là gì?','Beta là gì?','Gamma là gì?'])
    f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,semantics(f))
    assert plan.referenced_turn_ids==[p.reference_map['T2'],p.reference_map['T3']]
    p.data['recent_messages'].pop(1)
    f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,semantics(f))
    assert plan.needs_clarification and not plan.retrieval_required


def test_followup_uses_committed_topic_through_entity_free_turn():
    q='Giải thích đơn giản hơn giúp mình.'
    p=pack_for(q,['Alpha là gì?','Beta là gì?','Giải thích thêm về triệu chứng.'])
    p.data['prior_active_topic']={'id':'beta','title':'Beta'}
    p.data['memory_proposed_topic']={'id':'alpha','title':'Alpha'}
    f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,semantics(f))
    assert [e.name for e in plan.resolved_entities]==['Beta']
    assert plan.referenced_turn_ids==[p.reference_map['T2']]


def test_pending_compare_accepts_current_spans_but_independent_request_escapes():
    q='Dengue và cúm.';p=pack_for(q,['So sánh hai bệnh.'])
    p.data['pending_clarification']={'origin_turn_id':p.reference_map['T1'],
        'original_question':'So sánh hai bệnh.','required_slots':['reference']}
    f=sp.facts(q,p);s=semantics(f,task='compare',axes=[],relation='clarification',
        new_entities=[{'text':'Dengue'},{'text':'cúm'}])
    plan,_=sp.compile_plan(q,p,f,s)
    assert plan.intent=='compare' and plan.topic_action=='clarification_resolved'
    assert {e.name for e in plan.resolved_entities}=={'Dengue','cúm'}
    assert plan.referenced_turn_ids==[p.reference_map['T1']]
    q='Tăng huyết áp có nguy hiểm không?';p.data['current_question']=q;f=sp.facts(q,p)
    plan,_=sp.compile_plan(q,p,f,semantics(f,relation='independent',new_entities=[{'text':'Tăng huyết áp'}]))
    assert plan.topic_action=='switch' and plan.retrieval_required and plan.intent=='knowledge'


@pytest.mark.parametrize('q',[
    'Trình bày lại câu trả lời trước bằng gạch đầu dòng.',
    'Định dạng lại nội dung đó thành gạch đầu dòng.',
    'Nêu nội dung dưới dạng gạch đầu dòng.',
])
def test_format_reuse_requires_owned_source(q):
    p=pack_for(q,['Alpha là gì?']);f=sp.facts(q,p)
    plan,_=sp.compile_plan(q,p,f,semantics(f))
    assert plan.intent=='reformat' and not plan.retrieval_required
    assert plan.referenced_turn_ids==[p.reference_map['T1']]


@pytest.mark.parametrize('q',[
    'Hôm qua tôi đã hỏi bạn về bệnh gì?',
    'Giải thích tiếp chủ đề ở phiên trước.',
    'Tổng hợp các chủ đề tôi đã trao đổi qua các phiên.',
    'Giải thích tiếp chủ đề tôi đã hỏi về Dengue.',
])
def test_explicit_history_intent_still_requests_memory(q):
    assert long_term.requested(q)


@pytest.mark.parametrize('q,text',[
    ('Tăng huyết áp có nguy hiểm không?','tăng huyết áp'),
    (unicodedata.normalize('NFD','Còn Tăng huyết áp thì sao?'),'tăng huyết áp'),
])
def test_text_proposals_keep_original_case_and_unicode(q,text):
    p=pack_for(q);f=sp.facts(q,p)
    plan,d=sp.compile_plan(q,p,f,semantics(f,new_entities=[{'text':text}]))
    entity=plan.resolved_entities[0].name
    span=d['entity_candidates'][-1]['provenance']['span']
    assert q[span[0]:span[1]]==entity and plan.original_question==q


def test_causal_word_do_is_not_pronoun_do():
    assert not rr.is_reference('Bệnh do yếu tố X')
    assert rr.is_reference('bệnh đó')


def test_comparison_with_unspecified_new_subject_stays_unresolved():
    q='So sánh bệnh vừa rồi với một bệnh mới.';p=pack_for(q,['Alpha là gì?'])
    p.data['prior_active_topic']={'id':'alpha','title':'Alpha'}
    assert not rr.comparison_references(q,p)['certain']


def test_current_span_pending_fill_cannot_use_tampered_original():
    q='Alpha và Beta.';p=pack_for(q,['So sánh hai bệnh khi không có yếu tố X.'])
    p.data['pending_clarification']={'origin_turn_id':p.reference_map['T1'],
        'original_question':'So sánh hai bệnh.','required_slots':['reference']}
    with pytest.raises(ApiError,match='pending_original_unavailable'):
        f=sp.facts(q,p)
        sp.compile_plan(q,p,f,semantics(f,task='compare',relation='clarification',new_entities=[{'text':'Alpha'},{'text':'Beta'}]))

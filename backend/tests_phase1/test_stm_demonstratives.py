"""Typed STM references keep their full literal anchor, never guessed medical facts."""
import json
from uuid import uuid4

import pytest

from app.chat import context_pack, reference_resolver as rr, router, semantic_planner as sp
from app.chat.route_plan import dependent, validate, RoutePlan
from app.errors import ApiError
from app.gateway import FakeGateway
from .test_router import pack_for, plan_for, invoke
from .test_semantic_planner import sem
from .test_turn_orchestration import paused, submit, claim, row
from .test_dialogue_context import memory, complete, pack as stored_pack


@pytest.fixture(autouse=True)
def full_router(monkeypatch):
    monkeypatch.delenv('PHASE_ROUTER_ARCHITECTURE',raising=False)
    monkeypatch.setenv('PHASE_ROUTER_RESOLVER_ENABLED','1')


@pytest.mark.parametrize('q',[
    'Bệnh này có biến chứng gì?', 'Mũi này tiêm khi nào?',
    'Chỉ số này có ý nghĩa gì?', 'Hai chỉ số này khác nhau thế nào?',
    'Giải thích bệnh này.', 'Mũi tiêm này tiêm khi nào?',
])
def test_typed_demonstratives_are_dependent_and_empty_history_clarifies(q):
    assert dependent(q)
    gw=FakeGateway(lambda *args:pytest.fail('No model can choose a missing referent'))
    d=router.route(q,pack_for(q),context_pack.tokenizer(),gw)
    assert d.terminal=='needs_clarification' and d.plan is None and not gw.calls


@pytest.mark.parametrize('q',[
    'Theo giáo trình, sốt xuất huyết là gì?',
    'Giải thích “Bệnh này là gì”.', 'Thư viện này có tài liệu gì?',
    'Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?',
])
def test_literal_titles_and_standalone_subjects_do_not_inherit_history(q):
    assert not rr.demonstrative(q,pack_for(q,['Dengue là gì?']))['requested']
    assert not dependent(q)


@pytest.mark.parametrize('q,original,names',[
    ('Bệnh này có biến chứng gì?','Sốt xuất huyết là gì?',['Sốt xuất huyết']),
    ('Mũi này tiêm khi nào?','Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?',['Vắc xin viêm gan B mũi sơ sinh']),
    ('Chỉ số này có ý nghĩa gì?','Độ nhạy là gì?',['Độ nhạy']),
    ('So sánh hai chỉ số này.','So sánh độ nhạy và độ đặc hiệu.',['độ nhạy','độ đặc hiệu']),
])
def test_unambiguous_original_subject_survives_both_router_architectures(q,original,names,monkeypatch):
    p=pack_for(q,[original]);r=rr.demonstrative(q,p)
    assert r['certain'] and r['entities']==names and r['turn_aliases']==['T1']
    spec=plan_for(q,names,('T1',),'compare' if q.startswith('So sánh') else 'follow_up',q+' Đối tượng: '+', '.join(names))
    d,g=invoke(q,spec,p)
    assert d.plan is not None and len(g.calls)==1,d.trace
    hint=json.loads(g.calls[0]['messages'][0]['content'])['resolver_hint']
    assert hint['entities']==names
    monkeypatch.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
    gw=FakeGateway(lambda *a:sem(task='compare' if q.startswith('So sánh') else 'explain',axes=['kiến thức']).model_dump_json())
    d=router.route(q,p,context_pack.tokenizer(),gw)
    assert d.plan is not None and d.terminal is None,d.trace
    assert [e.name for e in d.plan.resolved_entities]==names
    assert all(n in d.plan.search_queries[0].text for n in names)


@pytest.mark.parametrize('history',[
    ['So sánh Dengue và sốt rét.'],
    ['Giải thích Dengue và sốt rét.'],
    ['Giải thích Dengue hoặc sốt rét.'],
    ['Dengue là gì?','Xin chào'],
    ['Dengue là gì?','So sánh Dengue và sốt rét.'],
])
@pytest.mark.parametrize('architecture',['full','compact','deterministic'])
def test_ambiguous_or_interrupted_history_cannot_be_resolved_by_model(history,architecture,monkeypatch):
    if architecture!='full':monkeypatch.setenv('PHASE_ROUTER_ARCHITECTURE',architecture)
    q='Bệnh này có biến chứng gì?';p=pack_for(q,history)
    gw=FakeGateway(lambda *a:pytest.fail('Must clarify instead of choosing from ambiguous context'))
    d=router.route(q,p,context_pack.tokenizer(),gw)
    assert d.terminal=='needs_clarification' and not gw.calls


def test_bare_vaccine_name_does_not_identify_a_dose():
    q='Mũi này tiêm khi nào?'
    assert not rr.demonstrative(q,pack_for(q,['Giải thích vắc xin viêm gan B.']))['certain']


@pytest.mark.parametrize('truncated_name',['Vắc xin viêm gan B','viêm gan B'])
def test_reducing_birth_dose_to_vaccine_is_rejected_even_with_valid_turn(truncated_name):
    q='Mũi này tiêm khi nào?';p=pack_for(q,['Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?'])
    spec=plan_for(q,(truncated_name,),('T1',),'follow_up',q+' Đối tượng: '+truncated_name)
    d,g=invoke(q,spec,p)
    assert d.terminal=='needs_clarification' and d.plan is None and len(g.calls)==2
    assert d.trace['validation_failures']==['route_reference_detail_missing']*2


def test_router_can_repair_dose_loss_using_literal_hint():
    q='Mũi này tiêm khi nào?';name='Vắc xin viêm gan B mũi sơ sinh'
    p=pack_for(q,[name+' tiêm khi nào?']);attempts=[]
    def respond(task,messages):
        attempts.append(messages)
        n='Vắc xin viêm gan B' if len(attempts)==1 else name
        return json.dumps(plan_for(q,(n,),('T1',),'follow_up',q+' Đối tượng: '+n),ensure_ascii=False)
    d=router.route(q,p,context_pack.tokenizer(),FakeGateway(respond))
    assert d.plan and d.plan.resolved_entities[0].name==name
    assert name in d.plan.search_queries[0].text and len(attempts)==2


def test_rescue_query_cannot_silently_drop_birth_dose():
    q='Mũi này tiêm khi nào?';name='Vắc xin viêm gan B mũi sơ sinh'
    p=pack_for(q,[name+' tiêm khi nào?'])
    spec=plan_for(q,(name,),('T1',),'follow_up',q+' Đối tượng: '+name)
    spec['rescue_queries']=[{'text':'Vắc xin viêm gan B thời điểm tiêm','aspect_ids':['a1']}]
    d,g=invoke(q,spec,p)
    assert d.plan and name in d.plan.rescue_queries[0].text and len(g.calls)==1
    assert 'grounded_query_entity_names_restored' in d.trace['metadata_repairs']


def test_reference_chain_keeps_anchor_and_topic_switch_uses_new_anchor():
    q='Bệnh này có biến chứng gì?'
    p=pack_for(q,['Dengue là gì?','Bệnh này có triệu chứng nào?','Giải thích thêm.'])
    assert rr.demonstrative(q,p)['turn_aliases']==['T1']
    p=pack_for(q,['Dengue là gì?','Tăng huyết áp là gì?'])
    assert rr.demonstrative(q,p)['entities']==['Tăng huyết áp']


@pytest.mark.parametrize('damage',['missing_alias','hidden_gap','truncated','superseded','unmapped'])
def test_partial_or_redacted_history_does_not_restore_stale_subject(damage):
    q='Bệnh này có biến chứng gì?';p=pack_for(q,['Dengue là gì?','Bệnh này có triệu chứng nào?','Giải thích thêm.'])
    if damage=='missing_alias':p.reference_map.pop('T1')
    elif damage=='hidden_gap':p.data['recent_messages'].pop(1)
    elif damage=='truncated':p.data['recent_messages'][0]['truncated']=True
    elif damage=='superseded':p.data['recent_messages'][0]['superseded_by']='another-topic'
    else:p.data['recent_messages'][-1]['turn']='T999'
    assert not rr.demonstrative(q,p)['certain']


def test_unauthorized_alias_is_an_authorization_error_not_retrieval_or_clarification():
    q='Bệnh này có biến chứng gì?';p=pack_for(q,['Dengue là gì?']);p.reference_map['T1']='foreign'
    with pytest.raises(ApiError,match='route_reference_forbidden'):rr.demonstrative(q,p)


def test_inherited_population_condition_must_survive_resolved_question_and_query():
    q='Bệnh này có biến chứng gì?';name='Dengue';condition='đối với trẻ dưới 5 tuổi'
    p=pack_for(q,[f'Giải thích {name} {condition}.'])
    for resolved,query in [(False,False),(True,False),(False,True),(True,True)]:
        spec=plan_for(q,(name,),('T1',),'follow_up',q+' Đối tượng: Dengue'+(' '+condition if resolved else ''))
        if query:spec['search_queries'][0]['text']+=' '+condition
        d,_=invoke(q,spec,p)
        assert bool(d.plan)==(resolved and query),d.trace
    f=sp.facts(q,p)
    plan,_=sp.compile_plan(q,p,f,sem(task='explain',axes=['biến chứng']))
    assert condition in plan.resolved_question and condition in plan.search_queries[0].text


def test_changed_population_is_not_silently_merged_with_original_scope():
    q='Bệnh này có biến chứng gì đối với người lớn?'
    p=pack_for(q,['Giải thích Dengue đối với trẻ dưới 5 tuổi.'])
    assert not rr.demonstrative(q,p)['certain']


def test_validator_independently_blocks_choosing_one_of_two_diseases():
    q='Bệnh này có biến chứng gì?';p=pack_for(q,['So sánh Dengue và sốt rét.'])
    spec=plan_for(q,('Dengue',),('T1',),'follow_up',q+' Đối tượng: Dengue')
    spec['referenced_turn_ids']=[p.reference_map['T1']]
    spec['resolved_entities'][0]['turn_ids']=[p.reference_map['T1']]
    with pytest.raises(ApiError,match='route_reference_unresolved'):validate(RoutePlan.model_validate(spec),q,p)


def test_worker_clarifies_unknown_reference_without_model(paused,monkeypatch):
    monkeypatch.setenv('PHASE_ROUTER_ENABLED','1')
    paused[0][2].responses=lambda *a:pytest.fail('Ambiguous reference should not call AI')
    t=submit(paused,key=str(uuid4()),text='Mũi này tiêm khi nào?')
    worker,current=claim(paused);worker.run(current);saved=row(paused,t['id'])
    assert saved['status']=='completed',saved.get('error')
    assert saved['result']['final']['state']=='needs_clarification'
    assert saved['context']['router_trace']['calls']==0


def test_worker_preserves_birth_dose_from_committed_stm(memory,monkeypatch):
    name='Vắc xin viêm gan B mũi sơ sinh';q='Mũi này tiêm khi nào?'
    original=complete(memory,name+' tiêm khi nào?')
    p=stored_pack(memory,q)
    assert rr.demonstrative(q,p)['entities']==[name]
    monkeypatch.setenv('PHASE_ROUTER_ENABLED','1')
    paused=memory[0]
    paused[0][2].responses=lambda task,messages:json.dumps(plan_for(q,(name,),('T1',),'follow_up',q+' Đối tượng: '+name),ensure_ascii=False) if task=='router' else '{"insufficient":true}'
    t=submit(paused,key=str(uuid4()),text=q)
    worker,current=claim(paused);worker.run(current);saved=row(paused,t['id'])
    assert saved['status']=='completed',saved.get('error')
    route=saved['result']['_route_plan']
    assert route['resolved_entities'][0]['name']==name
    assert str(original['id']) in route['referenced_turn_ids']
    assert name in route['resolved_question'] and name in route['search_queries'][0]['text']

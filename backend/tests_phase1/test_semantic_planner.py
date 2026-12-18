import json,copy
import pytest
from app.chat import router,semantic_planner as sp,reference_resolver as rr,context_pack
from app.chat.route_plan import RoutePlan,validate
from app.errors import ApiError
from app.gateway import FakeGateway
from .test_router import pack_for,plan_for

def sem(**kw):return sp.Semantics(**{'task':'explain','targets':[],'axes':['kiến thức'],'new_information':True,'clarification':None,'risk':'low',**kw})

def test_compiler_pins_ordinal_topic_instead_of_latest_active():
 q='Quay lại bệnh đầu tiên.';p=pack_for(q,['Alpha là gì?','Beta là gì?']);p.data['relevant_topics']=[{'id':'beta','title':'Beta'}]
 f=sp.facts(q,p);assert f['catalog'][0]['name']=='Alpha';plan,d=sp.compile_plan(q,p,f,sem(axes=[]));assert plan.resolved_entities[0].name=='Alpha' and plan.referenced_turn_ids==[p.reference_map['T1']]
 assert plan.intent=='follow_up' and plan.topic_action=='return' and plan.retrieval_required


def test_compiler_retains_six_entity_axis_obligations_and_condition():
 q='So sánh Alpha và Beta về triệu chứng, chẩn đoán và phòng bệnh.';p=pack_for(q);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,sem(task='compare',axes=[]));assert len(plan.required_aspects)==3 and all(a.entities==['Alpha','Beta'] for a in plan.required_aspects)
 assert len(plan.search_queries)==1 and plan.search_queries[0].aspect_ids==['a1','a2','a3']
 q='Alpha không áp dụng trong điều kiện X.';p=pack_for(q);f=sp.facts(q,p)
 # No model entity guessing: a syntactically unknown subject cannot be fabricated.
 with pytest.raises(ApiError):sp.compile_plan(q,p,f,sem(targets=['E999']))


def test_correction_is_compiled_with_current_replacement_and_historical_source():
 q='Tôi nhầm, không phải Alpha mà là Beta.';p=pack_for(q,['Alpha là gì?']);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,sem(axes=[]));assert plan.intent=='correction' and plan.topic_action=='correct'
 assert 'Alpha' not in plan.search_queries[0].text and plan.resolved_entities[0].name=='Beta'
 assert plan.referenced_turn_ids==[p.reference_map['T1']]


def test_locked_reference_conflict_is_not_silently_overridden():
 q='Bệnh đầu tiên là gì?';p=pack_for(q,['Alpha là gì?','Beta là gì?']);f=sp.facts(q,p)
 with pytest.raises(ApiError,match='semantic_reference_conflict'):sp.compile_plan(q,p,f,sem(targets=['E999']))


def test_deterministic_recall_skips_model_but_not_source_ownership():
 q='Nhắc lại câu hỏi đầu tiên.';p=pack_for(q,['Alpha là gì?']);gw=FakeGateway(lambda *a:pytest.fail('model not needed'))
 d=sp.run(q,p,context_pack.tokenizer(),gw,allow_deterministic=True);assert d.plan.intent=='recall_history' and not d.plan.retrieval_required and not gw.calls
 assert not d.plan.required_aspects and d.trace['dimensions']['reuse_requires_source_revalidation']
 p.reference_map['T1']='foreign'
 with pytest.raises(ApiError,match='route_reference_forbidden'):sp.run(q,p,context_pack.tokenizer(),gw,allow_deterministic=True)


def test_projection_omits_gold_duplicated_topics_and_irrelevant_context():
 q='Quay lại bệnh đầu tiên.';p=pack_for(q,['Alpha là gì?','Beta là gì?']);p.data['active_topic']={'id':'beta','title':'Beta'}
 data=sp.projection(q,p,sp.facts(q,p));assert [v['turn'] for v in data['context']]==['T1'];assert 'active_topic' not in data and 'expected_entities' not in json.dumps(data)
 assert set(sp.schema(data)['properties'])==set(sp.Semantics.model_fields)


def test_rhetorical_tail_is_not_a_medical_condition_but_condition_still_required():
 q='Alpha không áp dụng với trẻ dưới 5 tuổi và ngưỡng 1 mg/kg được mô tả ra sao?';p=pack_for(q)
 spec=plan_for(q,('Alpha',));spec['search_queries'][0]['text']='Alpha không áp dụng với trẻ dưới 5 tuổi và ngưỡng 1 mg/kg kiến thức'
 assert validate(RoutePlan.model_validate(spec),q,p)
 spec['search_queries'][0]['text']='Alpha ngưỡng 1 mg/kg'
 with pytest.raises(ApiError,match='route_condition_missing'):validate(RoutePlan.model_validate(spec),q,p)


def test_document_quoted_names_are_not_the_request_prefix():
 assert rr.named('So sánh phạm vi nội dung của tài liệu “Sổ tay Alpha” và “Sổ tay Beta”.')==['Sổ tay Alpha','Sổ tay Beta']


def test_semantic_schema_does_not_allow_owned_id_regeneration(monkeypatch):
 q='Alpha là gì?';p=pack_for(q);data=sp.projection(q,p,sp.facts(q,p));schema=router.json_schema(data)
 assert schema['properties']['targets']['maxItems']==0
 monkeypatch.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
 gw=FakeGateway(lambda *a:sem(task=None,axes=[]).model_dump_json());d=router.route(q,p,context_pack.tokenizer(),gw)
 assert d.plan and d.plan.intent=='knowledge' and len(gw.calls)==1


def test_reuse_metadata_repaired_without_removing_knowledge_request(monkeypatch):
 from .test_router import invoke
 q='Nhắc lại câu hỏi đầu tiên.';p=pack_for(q,['Alpha là gì?']);spec=plan_for(q,('Alpha',),('T1',),'recall_history');spec['retrieval_required']=False
 d,g=invoke(q,spec,p);assert d.plan and not d.plan.required_aspects and len(g.calls)==1
 q='Nhắc lại câu hỏi đầu tiên và giải thích thêm chẩn đoán.';p=pack_for(q,['Alpha là gì?']);spec=plan_for(q,('Alpha',),('T1',),'recall_history');spec['retrieval_required']=False
 d,g=invoke(q,spec,p);assert d.plan is None # extra knowledge cannot use pure reuse


def test_compact_wire_schema_seed_and_model_version(monkeypatch):
 from .test_ollama import model
 monkeypatch.setenv('APP_ENV','test');monkeypatch.setenv('PHASE_ROUTER_SAMPLING_SEED','42')
 q='Alpha là gì?';p=pack_for(q);data=sp.projection(q,p,sp.facts(q,p));gw,calls=model()
 gw.complete('router',sp.SYSTEM,[{'role':'user','content':json.dumps(data)}],sp.VERSION)
 body=calls[0][1];assert set(body['format']['properties'])==set(sp.Semantics.model_fields) and body['options']['seed']==42 and body['options']['temperature']==0


def test_both_entities_same_source_and_missing_ordinal_are_scoped():
 q='Cả hai có điểm gì khác nhau?';p=pack_for(q,['So sánh Alpha và Beta.']);f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,sem(task='compare'))
 assert len(plan.resolved_entities)==2 and all(e.turn_ids==[p.reference_map['T1']] for e in plan.resolved_entities)
 q='Chủ đề thứ ba là gì?';p=pack_for(q,['Alpha là gì?']);gw=FakeGateway(lambda *a:pytest.fail('unknown ordinal'))
 d=sp.run(q,p,context_pack.tokenizer(),gw,allow_deterministic=True);assert d.terminal=='needs_clarification' and not gw.calls


def test_legacy_partial_history_cannot_renumber_topic_order():
 p=pack_for('Chủ đề thứ hai là gì?',['Alpha là gì?','Beta là gì?','Gamma là gì?'])
 p.data['recent_messages'].pop(1)
 assert not rr.resolve(p.data['current_question'],p)['certain']


def test_old_turn_return_and_greeting_terminal_text():
 q='Giải thích lại câu hỏi đầu tiên.';p=pack_for(q,['Alpha là gì?','Beta là gì?']);f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,sem(axes=[]))
 assert plan.topic_action=='return' and plan.intent=='follow_up'
 q='Xin chào';p=pack_for(q);gw=FakeGateway(lambda *a:sem(task='greeting',axes=[],new_information=False).model_dump_json())
 assert sp.run(q,p,context_pack.tokenizer(),gw).text


def test_condition_relative_clause_is_never_mistaken_for_question_tail():
 q='Alpha chỉ dùng nếu thuốc được mô tả là không dùng với nhóm X.';p=pack_for(q);spec=plan_for(q,('Alpha',))
 spec['search_queries'][0]['text']='Alpha nếu thuốc kiến thức'
 with pytest.raises(ApiError,match='route_condition_missing'):validate(RoutePlan.model_validate(spec),q,p)

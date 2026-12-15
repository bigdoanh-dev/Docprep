"""Focused structural regressions from the requested eight-turn Memory chain."""
import pytest
from app.chat import router,semantic_planner as sp,reference_resolver as rr,context_pack
from app.gateway import FakeGateway
from .test_router import pack_for

@pytest.mark.parametrize('noun',['chủ đề','bệnh','đối tượng'])
def test_recent_two_resolve_to_owned_distinct_subjects(noun):
 q=f'So sánh hai {noun} vừa rồi.';p=pack_for(q,['Máy Alpha là gì?','Giải thích thêm về nó.','Máy Beta là gì?'])
 assert rr.named(q)==[]
 f=sp.facts(q,p);assert [e['name'] for e in f['catalog']]==['Máy Alpha','Máy Beta']
 plan,_=sp.compile_plan(q,p,f,sp.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
 assert plan.intent=='compare' and not plan.needs_clarification
 assert plan.required_aspects[0].description=='khái niệm'
 assert set(plan.referenced_turn_ids)=={p.reference_map['T1'],p.reference_map['T3']}
 assert all(a.entities==['Máy Alpha','Máy Beta'] for a in plan.required_aspects)

def test_unknown_second_subject_clarifies_without_model():
 q='So sánh hai chủ đề vừa rồi.';p=pack_for(q,['Máy Alpha là gì?'])
 # A foreign/absent alias is not usable as the second source.
 p.data['recent_messages'].append({'turn':'T99','question':'Máy Beta là gì?'})
 d=sp.run(q,p,context_pack.tokenizer(),FakeGateway(lambda *a:pytest.fail('do not ask model to invent a second subject')))
 assert d.terminal=='needs_clarification' and not d.plan.retrieval_required and d.trace['calls']==0

@pytest.mark.parametrize('status',['ambiguous','not_found'])
def test_cross_session_unresolved_keeps_clarification_branch(status):
 q='Quay lại chủ đề ở cuộc hội thoại trước.';p=pack_for(q)
 p.data['cross_session_reference']={'status':status,'topics':['Máy Alpha','Máy Beta']}
 d=router.route(q,p,None,FakeGateway(lambda *a:pytest.fail('cross-session structural ambiguity is not a model task')))
 assert d.terminal=='needs_clarification' and d.trace['calls']==0
 assert d.trace['gate']=='cross_session_'+status

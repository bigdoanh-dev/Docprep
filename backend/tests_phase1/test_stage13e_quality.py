import copy,json
import pytest
from app.chat import semantic_planner as sp,reference_resolver as rr,context_pack
from app.errors import ApiError
from .test_router import pack_for

def proposal(**k):return sp.Semantics(**{'task':None,'targets':[],'axes':[],'new_information':True,'clarification':None,'risk':'low',**k})

@pytest.mark.parametrize('q,names,axes',[
 ('Bây giờ giải thích động cơ Cobalt.',['động cơ Cobalt'],['nội dung']),
 ('Giải thích khái niệm chất Orbis.',['chất Orbis'],['khái niệm']),
 ('Phân tích cơ chế của máy Helix.',['máy Helix'],['cơ chế']),
 ('Mô tả khả năng tái chế của vật liệu Lumen.',['vật liệu Lumen'],['khả năng tái chế']),
 ('So sánh máy Rhea và máy Rhea II về độ bền và hiệu suất.',['máy Rhea','máy Rhea II'],['độ bền','hiệu suất'])])
def test_literal_new_subjects_and_arbitrary_axes(q,names,axes):
 p=pack_for(q,['Máy Alpha là gì?','Máy Beta là gì?']);f=sp.facts(q,p)
 assert [x['name'] for x in f['catalog']]==names and f['locked']
 assert f['axes_locked']==axes and all(x['provenance']['source']=='current_question' for x in f['catalog'])
 plan,_=sp.compile_plan(q,p,f,proposal());assert not plan.referenced_turn_ids and plan.retrieval_required
 assert [a.description for a in plan.required_aspects]==axes

@pytest.mark.parametrize('axis',['đối tượng','nó','máy Alpha'])
def test_placeholder_axes_are_rejected_not_silently_overwritten(axis):
 q='Giải thích máy Alpha.';p=pack_for(q);f=sp.facts(q,p)
 with pytest.raises(ApiError,match='semantic_aspect_placeholder'):sp.compile_plan(q,p,f,proposal(axes=[axis]))


def test_complete_comparison_cannot_ask_to_repeat_the_question():
 q='So sánh máy Alpha và máy Beta về độ bền, hiệu suất và giới hạn nhiệt.';p=pack_for(q);f=sp.facts(q,p)
 assert f['complete'] and sp.schema(sp.projection(q,p,f))['properties']['clarification']=={'type':'null'}
 with pytest.raises(ApiError,match='semantic_clarification_unjustified'):sp.compile_plan(q,p,f,proposal(clarification=q))
 plan,_=sp.compile_plan(q,p,f,proposal());assert len(plan.required_aspects)==3 and all(len(a.entities)==2 for a in plan.required_aspects)


def test_resume_is_explanation_not_formatting_and_retrieval_is_mandatory():
 q='Quay lại chủ đề đầu tiên.';p=pack_for(q,['Máy Alpha là gì?','Máy Beta là gì?']);f=sp.facts(q,p)
 assert f['task_locked']=='explain' and f['information_requirement']=='retrieve'
 with pytest.raises(ApiError,match='semantic_task_conflict'):sp.compile_plan(q,p,f,proposal(task='reformat',new_information=False))
 plan,_=sp.compile_plan(q,p,f,proposal());assert plan.intent=='follow_up' and plan.topic_action=='return' and plan.retrieval_required


def test_new_entity_and_historical_reference_share_only_owned_provenance():
 q='So sánh máy Gamma với chủ đề đầu tiên về hiệu suất.';p=pack_for(q,['Máy Alpha là gì?','Máy Beta là gì?']);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,proposal());assert {e.name.casefold() for e in plan.resolved_entities}=={'máy gamma','máy alpha'}
 assert plan.referenced_turn_ids==[p.reference_map['T1']]
 assert next(e for e in plan.resolved_entities if e.name=='máy Gamma').turn_ids==[]


def test_unknown_reference_and_pending_constraints_are_grounded_clarifications():
 q='Đối tượng thứ ba có cấu tạo gì?';p=pack_for(q,['Máy Alpha là gì?']);f=sp.facts(q,p)
 plan,d=sp.compile_plan(q,p,f,proposal(task='explain',clarification='Bạn nói đối tượng nào?'))
 assert plan.needs_clarification and not plan.retrieval_required and d['clarification_reasons']
 q='Ở trẻ em.';p=pack_for(q,['Giải thích Alpha cho đối tượng nào?']);p.data['pending_clarification']={'origin_turn_id':p.reference_map['T1'],'required_slots':['age','setting'],'original_question':'Giải thích Alpha cho đối tượng nào?'}
 f=sp.facts(q,p);assert f['fulfilled_slots']==['age'] and f['unresolved_slots']==['setting']
 plan,d=sp.compile_plan(q,p,f,proposal());assert plan.needs_clarification and plan.topic_action=='clarification_partial'
 p.data['pending_clarification']['required_slots']=['age'];f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,proposal());assert not plan.needs_clarification and plan.topic_action=='clarification_resolved'
 p.data['pending_clarification']['origin_turn_id']='other-session'
 with pytest.raises(ApiError,match='route_reference_forbidden'):sp.facts(q,p)


def test_real_condition_and_negation_remain_in_compiled_query():
 q='Phân tích cơ chế của máy Alpha trong điều kiện không có oxy và nhiệt độ 35 C.';p=pack_for(q);f=sp.facts(q,p);plan,_=sp.compile_plan(q,p,f,proposal())
 assert 'không có oxy' in plan.search_queries[0].text and '35 C' in plan.search_queries[0].text


def test_known_comparison_task_does_not_lock_unknown_semantic_axes():
 q='So sánh máy Alpha và máy Beta.';p=pack_for(q);f=sp.facts(q,p)
 assert f['task_locked']=='compare' and not f['axes_locked']
 assert sp.schema(sp.projection(q,p,f))['properties']['axes']['maxItems']==6
 plan,_=sp.compile_plan(q,p,f,proposal(axes=['so sánh tổng quát']))
 assert plan.retrieval_required

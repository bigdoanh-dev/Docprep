import pytest
from app.chat import semantic_planner as sp,reference_resolver as rr
from app.chat.route_plan import history_only
from app.errors import ApiError
from .test_router import pack_for

def proposal(**kw):return sp.Semantics(**dict(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low',**kw))

@pytest.mark.parametrize('q',['Nhắc lại nguyên câu hỏi đầu tiên.','Đọc lại câu tôi hỏi lúc trước.','Câu hỏi thứ hai của tôi là gì?'])
def test_explicit_user_message_recall_is_not_knowledge(q):assert history_only(q)


def test_unresolved_ordinal_never_selects_historical_catalog_as_resolved():
 q='Đối tượng thứ năm có đặc điểm gì?';p=pack_for(q,['Máy Azur là gì?']);f=sp.facts(q,p)
 with pytest.raises(ApiError,match='semantic_reference_conflict'):
  sp.compile_plan(q,p,f,sp.Semantics(task='explain',targets=['E1'],axes=[],new_information=True,clarification='Bạn nói đối tượng nào?',risk='low'))
 plan,_=sp.compile_plan(q,p,f,sp.Semantics(task='explain',targets=[],axes=[],new_information=True,clarification='Bạn nói đối tượng nào?',risk='low'))
 assert plan.needs_clarification and not plan.resolved_entities and not plan.referenced_turn_ids

@pytest.mark.parametrize('clause',['khi nhiệt độ không lớn hơn 35 C','nếu áp suất dưới 5 kPa','trong trường hợp không có điện','đối với trẻ em','ngoại trừ nhóm X','không áp dụng cho nhóm Y'])
def test_condition_not_subject_but_preserved_in_query(clause):
 q='Giải thích ngoại lệ của máy Kestrel '+clause+'.';p=pack_for(q);f=sp.facts(q,p)
 assert [x['name'] for x in f['catalog']]==['máy Kestrel']
 plan,_=sp.compile_plan(q,p,f,proposal());assert clause in plan.search_queries[0].text


@pytest.mark.parametrize('q,kind',[('Nhắc lại nguyên văn câu trả lời đầu tiên.','assistant_exact'),('Tóm tắt nội dung đã trao đổi.','summary')])
def test_conversation_operation_kinds_are_distinct(q,kind):
 from app.chat.conversation_request import history_request
 assert history_request(q)['kind']==kind
 assert not history_only('Giải thích thêm kiến thức mới.')


def test_quoted_marker_in_object_name_and_dependent_clause():
 q='Phân tích cơ chế của “máy Khi nhiệt độ đổi” khi không có oxy.';p=pack_for(q);f=sp.facts(q,p)
 assert [e['name'] for e in f['catalog']]==['máy Khi nhiệt độ đổi']
 plan,_=sp.compile_plan(q,p,f,proposal());assert 'khi không có oxy' in plan.search_queries[0].text


def test_two_historical_comparison_targets_keep_distinct_sources():
 q='So sánh chủ đề đầu tiên với chủ đề thứ ba về độ bền.';p=pack_for(q,['Máy Alpha là gì?','Máy Beta là gì?','Máy Gamma là gì?']);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,proposal());assert plan.referenced_turn_ids==[p.reference_map['T1'],p.reference_map['T3']]
 assert {e.name for e in plan.resolved_entities}=={'Máy Alpha','Máy Gamma'}
 assert {e.name:e.turn_ids for e in plan.resolved_entities}=={'Máy Alpha':[p.reference_map['T1']],'Máy Gamma':[p.reference_map['T3']]}


def test_multiple_lists_do_not_default_to_last_list():
 q='Giải thích đối tượng thứ hai.';p=pack_for(q,['Máy Alpha là gì?','Máy Beta là gì?'])
 for v in p.data['recent_messages']:v['assistant']='Danh sách: 1. Lumen; 2. Helios.'
 assert not rr.resolve(q,p)['certain']


def test_history_summary_is_not_verbatim_or_unverified_knowledge():
 q='Tóm tắt nội dung đã trao đổi.';p=pack_for(q,['Máy Alpha là gì?']);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,proposal());assert plan.needs_clarification and not plan.retrieval_required

from .test_dialogue_context import memory,complete
from .test_turn_orchestration import paused,submit,claim,row
from .test_router import plan_for
from app.db import connect
from app.gateway import FakeGateway
from app.chat import pipeline
import json,copy
from uuid import uuid4

@pytest.mark.parametrize('mutation',[None,'unverified','revision'])
def test_worker_assistant_exact_quote_revalidates_source_without_retrieval(memory,monkeypatch,mutation):
 from tests.conftest import birth_dose_json
 from psycopg.types.json import Jsonb
 state=memory[0]
 with connect(state[0][3]) as conn:answer=birth_dose_json(conn)
 state[0][2].responses=lambda *a:answer
 first=submit(state,key=str(uuid4()),text='Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?')
 worker,current=claim(state);worker.run(current);source=row(state,first['id'])
 assert source['result']['final']['state']=='answered'
 if mutation:
  with connect(state[0][3]) as conn:
   if mutation=='unverified':conn.execute('update chat_message set claims_checked=0 where ai_turn_id=%s and role=\'assistant\'',(first['id'],))
   else:
    refs=copy.deepcopy(source['result']['final']['source_references']);refs[0]['document_revision']='changed-revision'
    conn.execute("update ai_turn set result=jsonb_set(result,'{final,source_references}',%s) where id=%s",(Jsonb(refs),first['id']))
 monkeypatch.setenv('PHASE_ROUTER_ENABLED','1')
 q='Nhắc lại nguyên văn câu trả lời đầu tiên.';spec=plan_for(q,('Vắc xin viêm gan B',),('T1',),'recall_history',q+' Đối tượng: Vắc xin viêm gan B')
 spec.update(retrieval_required=False,required_aspects=[],search_queries=[])
 gw=FakeGateway(lambda *a:json.dumps(spec));monkeypatch.setattr(worker,'gateway_factory',lambda:gw)
 monkeypatch.setattr(pipeline,'prepare_answer',lambda *a,**kw:pytest.fail('no corpus retrieval for exact quote'))
 t=submit(state,key=str(uuid4()),text=q);worker,current=claim(state);worker.run(current);saved=row(state,t['id'])
 if mutation:assert saved['status']=='failed' and saved['error']['code']=='route_reuse_source_invalid'
 else:
  assert saved['status']=='completed',saved.get('error')
  assert saved['result']['answer']['text']==source['result']['answer']['text']
  assert saved['result']['answer']['citations']==source['result']['answer']['citations']
  assert saved['context']['router_trace']['backend_path']=='fast_verified_quote'

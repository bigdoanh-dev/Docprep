import pytest
from app.chat import router,semantic_planner as sp,planner_obligations as po,context_pack
from app.gateway import FakeGateway
from .test_router import pack_for
from .test_turn_orchestration import paused
from .test_dialogue_context import memory,pack

@pytest.mark.parametrize('subject',['Máy in','Quang hợp','Robot Beta','Dengue'])
def test_definition_locks_explain_and_escapes_unrelated_pending(subject):
 q=f'{subject} là gì?';p=pack_for(q,['Yêu cầu cũ.'])
 p.data['pending_clarification']={'origin_turn_id':p.reference_map['T1'],'required_slots':['cross_session_reference'],'cross_session':{'question':'Yêu cầu cũ','topics':[]}}
 f=sp.facts(q,p)
 assert f['pending'] is None and f['task_locked']=='explain' and not f['issues']
 assert po.request(q)['axes']==['khái niệm']

@pytest.mark.parametrize('greeting',['hi','Hello!','Xin chào','Chào bạn'])
def test_greeting_suspends_pending_without_model(greeting):
 p=pack_for(greeting,['Yêu cầu cũ.']);pending={'origin_turn_id':p.reference_map['T1'],'required_slots':['reference']}
 p.data['pending_clarification']=pending
 d=router.route(greeting,p,context_pack.tokenizer(),FakeGateway(lambda *a:pytest.fail('Greeting must not call model')))
 assert d.plan.intent=='greeting' and d.plan.topic_action=='continue'
 assert d.trace['pending_suspended'] and p.data['pending_clarification']==pending

def test_denied_memory_does_not_create_reference_pending():
 q='Tổng hợp các chủ đề tôi đã trao đổi qua các phiên.';p=pack_for(q)
 p.data['cross_session_reference']={'status':'consent_required'}
 d=router.route(q,p,None,None)
 assert d.terminal=='declined' and d.plan.topic_action=='cancel' and not d.plan.needs_clarification
 assert 'cross_session_pending' not in d.trace and d.trace['calls']==0

def test_empty_authorized_memory_reports_empty_without_clarification():
 q='Tổng hợp các chủ đề tôi đã trao đổi qua các phiên.';p=pack_for(q)
 p.data['cross_session_reference']={'status':'not_found'}
 d=router.route(q,p,None,None)
 assert d.terminal=='answered' and not d.plan.needs_clarification

def test_pending_survives_greeting_then_yields_to_new_question(memory,monkeypatch):
 from .test_pending_completion import seed_pending,run_turn
 seed_pending(memory)
 before=pack(memory,'Hello!').data['pending_clarification']
 saved,gw=run_turn(memory,'Hello!',monkeypatch)
 assert saved['result']['final']['state']=='answered' and not gw.calls
 after=pack(memory,'Hello!').data['pending_clarification']
 assert after['origin_turn_id']==before['origin_turn_id'] and after['partial_answers']==before['partial_answers']
 saved,gw=run_turn(memory,'Quang hợp là gì?',monkeypatch,answer=True)
 assert saved['result']['_route_plan']['resolved_entities'][0]['name']=='Quang hợp'
 assert pack(memory,'Tiếp?').data['pending_clarification'] is None

@pytest.mark.parametrize('code,detail',[
 ('sandbox_memory_pressure','thiếu bộ nhớ'),
 ('sandbox_resource_unverified','Chưa kiểm tra được tài nguyên'),
 ('mandatory_nli_model_not_qualified','chưa có model kiểm chứng NLI'),
])
def test_resource_stop_is_terminal_and_next_turn_can_run(memory,monkeypatch,code,detail):
 from app.chat.worker import TurnGateway,TurnStopped
 from app.db import connect
 from .test_turn_orchestration import submit,claim,row
 from .test_pending_completion import run_turn
 state=memory[0]
 with monkeypatch.context() as m:
  m.setenv('PHASE_ROUTER_ENABLED','1');m.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
  def stop(*args,**kwargs):raise TurnStopped(code)
  m.setattr(TurnGateway,'complete',stop)
  submitted=submit(state,key=code,text='Máy in là gì?')
  worker,current=claim(state);worker.run(current)
  saved=row(state,submitted['id'])
  assert saved['status']=='failed' and saved['error']['code']==code
  assert detail in saved['error']['message_vi']
  with connect(state[0][3]) as conn:
   assert conn.execute('select count(*) n from ai_model_call where turn_id=%s and ended_at is null',(submitted['id'],)).fetchone()['n']==0
  assert pack(memory,'Hello!').data['pending_clarification'] is None
 # A terminal preflight failure must not keep the next independent request queued.
 saved,gw=run_turn(memory,'Hello!',monkeypatch)
 assert saved['status']=='completed' and not gw.calls

@pytest.mark.parametrize('subject',['Robot Alpha','Quang hợp','Máy in'])
def test_definition_contract_admits_content_without_action_keyword(subject):
 from app.chat.multi_query import _supports
 from types import SimpleNamespace
 q=f'{subject} là gì?';p=pack_for(q);f=sp.facts(q,p)
 plan,_=sp.compile_plan(q,p,f,sp.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
 aspect=plan.required_aspects[0]
 assert aspect.description=='khái niệm'
 assert _supports({'text':f'{subject} là một chủ đề trong tài liệu kiểm thử.'},aspect,subject)
 assert not _supports({'text':'Một đối tượng hoàn toàn khác.'},aspect,subject)

@pytest.mark.parametrize('question,expected',[
 ('Giải thích thêm về chủ đề vừa rồi.',['nội dung']),
 ('Giải thích thêm về triệu chứng của Robot Alpha.',['thêm về triệu chứng']),
 ('Giải thích thêm về triệu chứng Robot Alpha.',['triệu chứng']),
])
def test_explain_action_does_not_replace_content_obligation(question,expected):
 assert po.request(question)['axes']==expected

@pytest.mark.parametrize('q',[
 'Mình chưa hiểu, giải thích đơn giản hơn giúp mình',
 'Tôi vẫn chưa hiểu: vui lòng giải thích dễ hiểu hơn cho tôi.',
 'Bạn có thể diễn giải ngắn gọn hơn giúp em?',
 'Giải thích kỹ hơn.',
])
def test_conversational_explanation_resolves_topic_after_recall(q):
 from app.chat import reference_resolver as rr
 p=pack_for(q,['Máy in là gì?','Nhắc lại câu hỏi đầu tiên.'])
 p.data['recent_messages'][-1]['assistant']='Bạn đã hỏi: Máy in là gì?'
 assert not rr.named(q)
 f=sp.facts(q,p)
 assert f['task_locked']=='explain' and f['locked'] and f['sources']==['T2'] and not f['issues']
 plan,_=sp.compile_plan(q,p,f,sp.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
 assert plan.retrieval_required and plan.resolved_entities[0].name=='Máy in'
 assert plan.referenced_turn_ids==[p.reference_map['T2']]

@pytest.mark.parametrize('questions,answer',[
 ([],None),
 (['Máy Alpha là gì?','Máy Beta là gì?','Nhắc lại các câu hỏi.'],'Máy Alpha là gì? Máy Beta là gì?'),
])
def test_explanation_without_unique_reference_clarifies_without_model(questions,answer):
 q='Tôi chưa hiểu, giải thích dễ hiểu hơn giúp tôi.';p=pack_for(q,questions)
 if answer:p.data['recent_messages'][-1]['assistant']=answer
 d=sp.run(q,p,context_pack.tokenizer(),FakeGateway(lambda *a:pytest.fail('unresolved source must clarify')))
 assert d.terminal=='needs_clarification' and not d.plan.retrieval_required
 assert d.trace['calls']==0

def test_explanation_normalization_preserves_explicit_subject_condition_negation_units():
 from app.chat.conversation_request import request_surface
 from app.chat import reference_resolver as rr
 q='Tôi chưa hiểu, giải thích đơn giản hơn về Máy Alpha khi không có oxy và áp suất dưới 5 kPa giúp tôi.'
 assert rr.named(q)==['Máy Alpha']
 assert 'không có oxy và áp suất dưới 5 kPa' in request_surface(q)
 assert sp.facts(q,pack_for(q))['conditions']==['khi không có oxy và áp suất dưới 5 kPa giúp tôi']

import pytest
from app.chat import semantic_planner as sp,context_pack,router,pipeline
from app.chat.dialogue_memory import Observation
from app.gateway import FakeGateway
from app.db import connect
from app.errors import ApiError
from .test_dialogue_context import memory,complete,pack
from .test_turn_orchestration import paused,submit,claim,row
from .test_router import pack_for
from uuid import uuid4

def good(*a):return sp.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low').model_dump_json()

def seed_pending(memory,q='Đối tượng thứ năm có đặc điểm gì?'):
 complete(memory,'Máy Alpha là gì?')
 return complete(memory,q,Observation(action='clarify',pending={'required_slots':['reference','task']}),state='needs_clarification')

def run_turn(memory,q,monkeypatch,answer=False):
 with monkeypatch.context() as m:
  state=memory[0];m.setenv('PHASE_ROUTER_ENABLED','1');m.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
  t=submit(state,key=str(uuid4()),text=q);worker,current=claim(state);gw=FakeGateway(good);m.setattr(worker,'gateway_factory',lambda:gw)
  if answer:m.setattr(pipeline,'generate',lambda *a,**kw:iter([('done',pipeline.ChatOutcome('answered','Kết quả test kỹ thuật.',[],[]))]))
  else:m.setattr(pipeline,'prepare_answer',lambda *a,**kw:pytest.fail('no retrieval while partial/cancelled'))
  worker.run(current);r=row(state,t['id']);assert r['status']=='completed',r.get('error')
  return r,gw

@pytest.mark.parametrize('first,second',[('Máy Alpha.','Giải thích.'),('Giải thích.','Máy Alpha.')])
def test_reference_and_task_slot_worker_roundtrip(memory,monkeypatch,first,second):
 origin=seed_pending(memory);part,gw=run_turn(memory,first,monkeypatch);assert part['result']['final']['state']=='needs_clarification'
 p=pack(memory,second);pending=p.data['pending_clarification'];assert pending['original_question']=='Đối tượng thứ năm có đặc điểm gì?' and pending['origin_turn_id']==str(origin['id'])
 assert len(pending['required_slots'])==1 and len(pending['slot_values'])==1
 assert not gw.calls
 state=memory[0]
 with connect(state[0][3]) as c:c.execute('update dialogue_state set schema_version=999 where session_id=%s',(state[2],))
 p=pack(memory,second,cache=None);f=sp.facts(second,p)
 assert f['restored_question']=='Máy Alpha có đặc điểm gì?' and not f['unresolved_slots']
 plan,_=sp.compile_plan(second,p,f,sp.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
 assert plan.retrieval_required and plan.topic_action=='clarification_resolved' and plan.required_aspects[0].description=='đặc điểm'
 assert 'Máy Alpha có đặc điểm gì?' in plan.search_queries[0].text
 # End-to-end terminal commit uses a fake answer; not a native/clinical quality claim.
 final,_=run_turn(memory,second,monkeypatch,answer=True);assert final['result']['final']['state'] in ('answered','insufficient_evidence')
 assert final['context']['router_trace']['dimensions']['retrieval_required']
 assert pack(memory,'Còn thiếu gì?').data['pending_clarification'] is None


def test_foreign_stored_slot_cannot_be_used(memory,monkeypatch):
 seed_pending(memory);run_turn(memory,'Máy Alpha.',monkeypatch)
 p=pack(memory,'Giải thích.');p.data['pending_clarification']['slot_values']['reference']['source_turn_ids']=['foreign']
 with pytest.raises(ApiError,match='route_reference_forbidden'):sp.facts('Giải thích.',p)


def test_unknown_answer_is_not_slot_fill(memory):
 seed_pending(memory);p=pack(memory,'Tôi không biết.');f=sp.facts('Tôi không biết.',p);assert not f.get('pending_completion')


def test_cancel_clears_pending_without_model(memory,monkeypatch):
 seed_pending(memory);saved,gw=run_turn(memory,'Hủy yêu cầu.',monkeypatch);assert not gw.calls
 assert saved['context']['router_trace']['pending_cancelled'] and pack(memory,'Còn gì?').data['pending_clarification'] is None


def test_restored_conditions_not_lost(memory,monkeypatch):
 seed_pending(memory,'Đối tượng thứ năm có đặc điểm gì khi không có oxy và áp suất dưới 5 kPa?')
 run_turn(memory,'Máy Alpha.',monkeypatch);p=pack(memory,'Giải thích.');f=sp.facts('Giải thích.',p)
 assert 'không có oxy' in f['restored_question'] and 'dưới 5 kPa' in f['restored_question']


def test_explicit_new_topic_does_not_become_slot_fill(memory,monkeypatch):
 seed_pending(memory);saved,_=run_turn(memory,'Giải thích máy Beta.',monkeypatch,answer=True)
 assert saved['context']['router_trace']['dimensions']['primary_task']=='explain'
 assert pack(memory,'Tiếp?').data['pending_clarification'] is None


def test_invalid_slot_author_is_rejected(memory,monkeypatch):
 seed_pending(memory);run_turn(memory,'Máy Alpha.',monkeypatch);p=pack(memory,'Giải thích.')
 p.data['pending_clarification']['slot_values']['reference']['author_turn_id']='not-owned'
 with pytest.raises(ApiError,match='route_reference_forbidden'):sp.facts('Giải thích.',p)


def test_rejected_task_proposal_is_not_used_as_slot_value(memory,monkeypatch):
 seed_pending(memory);p=pack(memory,'Tôi chưa quyết định.');f=sp.facts('Tôi chưa quyết định.',p)
 assert not f.get('pending_completion') and not p.data['pending_clarification'].get('slot_values')


def test_service_consent_revocation_blocks_slot_read(memory,monkeypatch):
 from app.repo import consent
 from app.chat.worker import utcnow
 state=memory[0];seed_pending(memory);run_turn(memory,'Máy Alpha.',monkeypatch)
 with connect(state[0][3]) as c:consent.withdraw(c,state[1]['id'],'service',utcnow())
 with pytest.raises(ApiError,match='consent_required'):pack(memory,'Giải thích.')

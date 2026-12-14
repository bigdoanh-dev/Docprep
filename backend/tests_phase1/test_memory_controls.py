"""Real API/PostgreSQL/Worker controls; never model or clinical acceptance."""
import json
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.db import connect
from app.errors import ApiError
from app.repo import consent,memory_control,long_term,turns
from app.chat import memory_jobs,context_pack,semantic_planner
from app.chat.worker import utcnow
from app.gateway import FakeGateway
from app.config import settings
from .test_dialogue_context import memory,complete,pack
from .test_turn_orchestration import paused,submit,claim,row
from .test_long_term_memory import grant,session,drain


def note(memory,text='Tôi muốn học bằng ví dụ Robot Alpha.',key=None,**extra):
    return memory[0][0][1][0].post('/v1/chat/memory',json={'content':text,**extra},headers={'Idempotency-Key':key or str(uuid4())})


def forget(memory,**target):
    return memory[0][0][1][0].post('/v1/chat/memory/forget',json=target,headers={'Idempotency-Key':str(uuid4())})


def items(memory):return memory[0][0][1][0].get('/v1/chat/memory').json()['items']


def test_explicit_notes_fail_closed_without_personalization(memory):
    response=note(memory);assert response.status_code==403
    assert response.json()['error']['code']=='personalization_required'
    with connect(memory[0][0][3]) as c:
        assert c.execute('select count(*) n from learner_context_memory').fetchone()['n']==0
        assert c.execute('select count(*) n from learner_memory_operation').fetchone()['n']==0


def test_ten_retries_and_payload_conflict_do_not_duplicate(memory):
    grant(memory);key=str(uuid4())
    results=[note(memory,key=key) for _ in range(10)]
    assert all(r.status_code==200 for r in results)
    assert len({r.json()['memory_id'] for r in results})==1
    assert note(memory,'Nội dung khác',key).status_code==409
    same=note(memory);assert not same.json()['changed']
    assert len(items(memory))==1
    with connect(memory[0][0][3]) as c:
        assert memory_control.revision(c,memory[0][1]['id'])==1
        assert c.execute('select count(*) n from learner_memory_operation').fetchone()['n']==2


def test_manual_memory_works_without_ai_or_corpus_activation(memory,monkeypatch):
    grant(memory);chat=memory[0][0][1][0]
    from dataclasses import replace
    monkeypatch.setattr(chat.app.state,'phase_config',replace(chat.app.state.phase_config,provider='disabled'))
    result=note(memory);assert result.status_code==200
    record=items(memory)[0]
    assert record['source_turn_id'] is None and record['source_operation_id']
    assert record['medical_evidence'] is False and record['verification']=='learner_statement'
    with connect(memory[0][0][3]) as c:
        assert c.execute('select count(*) n from ai_turn').fetchone()['n']==0
        assert c.execute('select count(*) n from ai_model_call').fetchone()['n']==0


def test_notes_and_preferences_reach_only_authorized_context(memory):
    grant(memory)
    assert note(memory,'Tôi muốn học ví dụ Robot Alpha.').status_code==200
    assert note(memory,'Tôi thích câu trả lời ngắn.').status_code==200
    new=session(memory);p=pack(new,'Tôi muốn trao đổi thêm.')
    assert len(p.data['authorized_learner_notes'])==1
    assert p.data['authorized_learner_notes'][0]['medical_evidence'] is False
    assert any('câu trả lời ngắn' in v['content'] for v in p.data['authorized_learner_preferences'])
    assert not any('source_operation_id' in v for v in p.data['authorized_learner_notes'])


def test_forget_is_durable_replay_does_not_restore_and_new_intent_has_new_id(memory):
    grant(memory);key=str(uuid4());first=note(memory,key=key).json();mid=first['memory_id']
    c=memory[0][0][1][0];forget_key=str(uuid4());body={'memory_id':mid}
    removed=c.post('/v1/chat/memory/forget',json=body,headers={'Idempotency-Key':forget_key})
    assert removed.status_code==200 and not items(memory)
    retry=c.post('/v1/chat/memory/forget',json=body,headers={'Idempotency-Key':forget_key})
    assert retry.json()==removed.json()
    assert note(memory,key=key).json()['error']['code']=='memory_operation_superseded'
    second=note(memory).json();assert second['memory_id']!=mid
    assert forget(memory,memory_id=mid).status_code==404
    assert len(items(memory))==1
    with connect(memory[0][0][3]) as db:
        ledger=db.execute('select result from learner_memory_operation').fetchall()
        assert 'Robot Alpha' not in json.dumps(ledger)


def test_ambiguous_forget_never_picks_a_candidate(memory):
    grant(memory);note(memory,'Tôi học Robot Alpha bằng sơ đồ.');note(memory,'Tôi học Robot Alpha bằng ví dụ.')
    response=forget(memory,query='Robot Alpha')
    assert response.status_code==409 and response.json()['error']['code']=='memory_ambiguous'
    assert len(items(memory))==2


def test_forget_source_excludes_dependents_but_keeps_new_topic(memory,monkeypatch):
    grant(memory)
    a=complete(memory,'Robot Alpha là gì?')
    b=complete(memory,'Robot Beta là gì?')
    # Persist an actual dependency as generated by the Router terminal path.
    follow=complete(memory,'Giải thích thêm về Alpha.')
    with connect(memory[0][0][3]) as db:
        from psycopg.types.json import Jsonb
        db.execute("update ai_turn set result=result || %s where id=%s",(Jsonb({'_memory_source_turn_ids':[str(a['id'])]}),follow['id']))
    drain(memory);target=next(v for v in items(memory) if v['source_turn_id']==str(a['id']))
    assert forget(memory,memory_id=target['id']).status_code==200
    p=pack(memory,'Nhắc lại câu hỏi đầu tiên.')
    assert str(a['id']) not in p.source_turn_ids and str(follow['id']) not in p.source_turn_ids
    assert str(b['id']) in p.source_turn_ids
    assert p.data['memory_controls']['history_redacted']
    from app.chat.reference_resolver import resolve
    assert not resolve('Nhắc lại câu hỏi đầu tiên.',p)['certain']
    assert 'Robot Alpha' not in p.router_json()
    # Neither old jobs nor explicit recapture can resurrect the forgotten source.
    with connect(memory[0][0][3]) as db:
        with pytest.raises(ApiError):long_term.capture(db,memory[0][1]['id'],memory[0][2],a['id'])
    assert all(v['source_turn_id']!=str(a['id']) for v in items(memory))


def test_forget_all_stops_late_jobs_and_allows_future_turns(memory):
    grant(memory);old=complete(memory,'Robot Alpha là gì?')
    note(memory,'Tôi thích câu trả lời ngắn.')
    assert forget(memory,all_memories=True).status_code==200
    assert not pack(memory,'Hỏi tiếp.').source_turn_ids
    assert not pack(memory,'Hỏi tiếp.').data['authorized_learner_preferences']
    drain(memory);assert not items(memory)
    fresh=complete(memory,'Robot Beta là gì?');drain(memory)
    assert any(v['source_turn_id']==str(fresh['id']) for v in items(memory))
    assert all(v['source_turn_id']!=str(old['id']) for v in items(memory))
    assert note(memory,'Ghi nhớ mới sau khi quên.').status_code==200


def test_forget_cutoff_is_sequence_not_wall_clock(memory):
    grant(memory);old=complete(memory,'Robot Alpha là gì?')
    with connect(memory[0][0][3]) as c:c.execute("update ai_turn set created_at=now()+interval '1 year' where id=%s",(old['id'],))
    assert forget(memory,all_memories=True).status_code==200
    assert not pack(memory,'Hỏi tiếp.').source_turn_ids


def test_consent_revocation_stops_read_write_but_forget_all_still_works(memory):
    grant(memory);note(memory)
    world=memory[0][0];lid=memory[0][1]['id']
    with connect(world[3]) as c:consent.withdraw(c,lid,'personalization',utcnow())
    assert note(memory).status_code==403
    assert world[1][0].get('/v1/chat/memory').status_code==403
    assert forget(memory,all_memories=True).status_code==200
    assert not pack(memory,'Tiếp tục.').data['authorized_learner_notes']


def test_service_withdrawal_does_not_block_owner_erasure(memory):
    grant(memory);note(memory)
    with connect(memory[0][0][3]) as c:consent.withdraw(c,memory[0][1]['id'],'service',utcnow())
    assert forget(memory,all_memories=True).status_code==200


def test_cross_account_forget_does_not_disclose_or_delete(memory):
    grant(memory);created=note(memory).json()
    with connect(memory[0][0][3]) as db:
        from app.repo.learners import create
        other=create(db,'HV-MEMORY-OTHER',None,'student','2027-03-15',.9,'Synthetic Other')
        consent.give(db,other,'service',settings()['consent']['version'],utcnow())
    with connect(memory[0][0][3]) as db:
        with pytest.raises(ApiError) as e:memory_control.forget(db,other,str(uuid4()),memory_id=created['memory_id'])
        assert e.value.status==404
    assert len(items(memory))==1


def test_module_scoped_note_is_not_used_in_other_module(memory):
    grant(memory);assert note(memory,module_id='g1').status_code==200
    other=session(memory,module='g2')
    assert not pack(other,'Tiếp tục.').data['authorized_learner_notes']


def test_inflight_router_cannot_commit_after_memory_changes(memory,monkeypatch):
    grant(memory);note(memory)
    state=memory[0];monkeypatch.setenv('PHASE_ROUTER_ENABLED','1');monkeypatch.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
    t=submit(state,key=str(uuid4()),text='Robot Alpha là gì?');worker,current=claim(state)
    def response(*args):
        with connect(state[0][3]) as db:memory_control.forget(db,state[1]['id'],str(uuid4()),all_memories=True)
        return semantic_planner.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low').model_dump_json()
    gw=FakeGateway(response);monkeypatch.setattr(worker,'gateway_factory',lambda:gw)
    worker.run(current);saved=row(state,t['id'])
    assert saved['status']=='failed' and saved['error']['code']=='memory_changed'
    with connect(state[0][3]) as db:
        assert db.execute("select count(*) n from chat_message where ai_turn_id=%s and role='assistant'",(t['id'],)).fetchone()['n']==0
        assert db.execute('select state_version from chat_session where id=%s',(state[2],)).fetchone()['state_version']==0


def test_forget_transaction_failure_rolls_back_suppression_and_content(memory,monkeypatch):
    grant(memory);created=note(memory).json();lid=memory[0][1]['id']
    def fail(*a,**kw):raise RuntimeError('simulated terminal write failure')
    with monkeypatch.context() as patch:
        patch.setattr(memory_control,'_finish',fail)
        with pytest.raises(RuntimeError):
            with connect(memory[0][0][3]) as db:memory_control.forget(db,lid,str(uuid4()),memory_id=created['memory_id'])
    assert len(items(memory))==1
    with connect(memory[0][0][3]) as db:assert db.execute('select count(*) n from learner_memory_suppression').fetchone()['n']==0


def test_source_provenance_constraint_and_input_validation(memory):
    grant(memory);client=memory[0][0][1][0]
    assert client.post('/v1/chat/memory',json={'content':'  '},headers={'Idempotency-Key':str(uuid4())}).status_code==422
    assert client.post('/v1/chat/memory',json={'content':'User text','verification':'checked'},headers={'Idempotency-Key':str(uuid4())}).status_code==422
    assert client.post('/v1/chat/memory',json={'content':'Empty identity'},headers={'Idempotency-Key':''}).status_code==422
    assert client.post('/v1/chat/memory',json={'content':'No identity'}).status_code==422
    with connect(memory[0][0][3]) as db:
        import psycopg
        with pytest.raises(psycopg.errors.CheckViolation):
            with db.transaction():db.execute("insert into learner_context_memory(id,learner_id,kind,content,provenance,permission_epoch) values(%s,%s,'learner_statement','invalid','{}',1)",(uuid4(),memory[0][1]['id']))


def test_forgetting_explicit_note_excludes_responses_derived_from_it(memory):
    grant(memory);created=note(memory).json();mid=created['memory_id']
    p=pack(memory,'Robot Beta là gì?');assert mid in p.memory_note_ids
    monkeypatch=memory[1]
    monkeypatch.setenv('PHASE_ROUTER_ENABLED','1');monkeypatch.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
    gateway=FakeGateway(lambda *a:semantic_planner.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low').model_dump_json())
    monkeypatch.setattr(memory[0][0][1][0].app.state.worker,'gateway_factory',lambda:gateway)
    answered=complete(memory,'Robot Beta là gì?')
    with connect(memory[0][0][3]) as c:
        assert mid in c.execute("select result->'_memory_note_ids' ids from ai_turn where id=%s",(answered['id'],)).fetchone()['ids']
    assert forget(memory,memory_id=mid).status_code==200
    p=pack(memory,'Giải thích thêm về nó.')
    assert str(answered['id']) not in p.source_turn_ids
    assert not p.data['authorized_learner_notes']


def test_concurrent_requests_are_atomic_under_runtime_chat_role(memory):
    grant(memory);url=memory[0][0][3];lid=memory[0][1]['id'];key=str(uuid4())
    def save(_):
        with connect(url) as c:
            c.execute('set local role phase_chat')
            return memory_control.remember(c,lid,key,'Tôi thích câu trả lời ngắn.')
    with ThreadPoolExecutor(10) as pool:results=list(pool.map(save,range(10)))
    assert len({r['memory_id'] for r in results})==1 and len(items(memory))==1
    with connect(url) as c:
        c.execute('set local role phase_chat')
        assert len(memory_control.list_memory(c,lid)['items'])==1
        memory_control.forget(c,lid,str(uuid4()),memory_id=results[0]['memory_id'])
    assert not items(memory)
    with connect(url) as c:
        import psycopg
        c.execute('set local role phase_business')
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with c.transaction():c.execute('select * from learner_memory_operation')


def test_remember_keeps_pending_and_topic_while_forget_blocks_legacy_followup(memory):
    from app.chat.dialogue_memory import Observation
    grant(memory)
    complete(memory,'Robot Alpha là gì?')
    complete(memory,'Bạn muốn nội dung nào?',Observation(action='clarify',pending={'required_slots':['task']}),state='needs_clarification')
    before=pack(memory,'Tiếp tục.').data
    assert note(memory).status_code==200
    after=pack(memory,'Tiếp tục.').data
    assert before['pending_clarification']==after['pending_clarification']
    assert before['active_topic']==after['active_topic']
    assert forget(memory,all_memories=True).status_code==200
    state=memory[0];tid=submit(state,key=str(uuid4()),text='Giải thích đơn giản hơn.')['id']
    worker,current=claim(state);current['payload']['mode']='don_gian'
    with connect(state[0][3]) as c:
        prepared=list(worker.prepare(c,current,state[1]))[-1][1]
        assert prepared.outcome.state=='insufficient_evidence'
        assert 'không còn được phép' in prepared.outcome.notice


def test_preference_dependency_is_tracked_even_with_many_newer_notes(memory):
    grant(memory);created=note(memory,'Tôi thích câu trả lời ngắn.').json()
    for i in range(8):assert note(memory,f'Ghi chú riêng {i}: Robot Alpha.').status_code==200
    p=pack(memory,'Robot Beta là gì?')
    assert created['memory_id'] in p.memory_note_ids
    assert any('câu trả lời ngắn' in n['content'] for n in p.data['authorized_learner_preferences'])


def test_legacy_followup_cannot_reuse_answer_after_personalization_withdrawal(memory):
    grant(memory);complete(memory,'Robot Alpha là gì?')
    state=memory[0]
    with connect(state[0][3]) as c:consent.withdraw(c,state[1]['id'],'personalization',utcnow())
    submit(state,key=str(uuid4()),text='Giải thích đơn giản hơn.')
    worker,current=claim(state);current['payload']['mode']='don_gian'
    with connect(state[0][3]) as c:
        prepared=list(worker.prepare(c,current,state[1]))[-1][1]
        assert prepared.outcome.state=='insufficient_evidence'
        assert 'không còn được phép' in prepared.outcome.notice

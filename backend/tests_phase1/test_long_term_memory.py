"""Real Worker/PG memory lifecycle; answer I/O is explicitly controlled, not clinical acceptance."""
from datetime import timedelta
from uuid import uuid4
import pytest
from app.db import connect
from app.config import settings
from app.errors import ApiError
from app.repo import chat, consent, dialogue, long_term
from app.chat import context_pack, memory_jobs, router, semantic_planner
from app.chat.worker import utcnow
from .test_dialogue_context import memory, complete, pack
from .test_turn_orchestration import paused, submit, claim, row


def grant(memory):
    p=memory[0]
    with connect(p[0][3]) as c:consent.give(c,p[1]['id'],'personalization',settings()['consent']['version'],utcnow())


def session(memory, module='g1'):
    p,m,t=memory
    with connect(p[0][3]) as c:sid=chat.create_session(c,p[1]['pseudonym_id'],utcnow(),module_id=module)
    return (p[0],p[1],sid),m,t


def drain(memory):
    for _ in range(12):
        if not memory_jobs.once(lambda:connect(memory[0][0][3])):return
    pytest.fail('Memory job loop exceeded test bound')


def test_abc_recall_persistence_and_full_provenance(memory):
    grant(memory)
    a=complete(memory,'Dengue là gì?',answer='AI claim chưa xác minh.')
    b=session(memory);complete(b,'Tăng huyết áp là gì?')
    drain(memory)
    c=session(memory)
    p=pack(c,'Giải thích tiếp Dengue ở cuộc hội thoại cũ.')
    cross=p.data['cross_session_reference']
    assert cross['status']=='resolved' and cross['topics']==['Dengue']
    assert str(a['id']) in p.source_turn_ids
    view=p.data['relevant_historical_turns'][0]
    provenance=view['provenance']
    assert provenance['source_session_id']==memory[0][2]
    assert provenance['source_turn_id']==str(a['id'])
    assert provenance['module_id']=='g1' and provenance['version']==1
    assert provenance['permission_epoch']==p.diagnostics['permission_epoch']
    assert not provenance['medical_evidence'] and view['assistant'] is None
    facts=semantic_planner.facts(p.data['current_question'],p)
    assert facts['kind']=='cross_session' and facts['locked']
    assert facts['sources']==cross['sources'] and facts['catalog'][0]['name']=='Dengue'
    assert p.token_count<=p.token_limit
    import os,json
    from dataclasses import asdict
    from pathlib import Path
    if os.environ.get('MEMORY_LTM_TRACE_PATH'):
        Path(os.environ['MEMORY_LTM_TRACE_PATH']).write_text(json.dumps({
            'scope':'Synthetic learner, real persisted Worker/PG sources; exported ContextPack for separate native component probe.',
            'clinical_evidence':False,'pack':asdict(p)},ensure_ascii=False,indent=2))
    # New connection + API request, no dependence on in-memory or Redis context cache.
    response=c[0][0][1][0].post(f'/v1/chat/sessions/{c[0][2]}/context-preview',json={'question':p.data['current_question']})
    assert response.status_code==200
    assert response.json()['context']['cross_session_reference']['status']=='resolved'


def test_list_topics_is_literal_bounded_and_zero_model_calls(memory):
    grant(memory);complete(memory,'Dengue là gì?')
    b=session(memory);complete(b,'Tăng huyết áp là gì?');drain(memory)
    c=session(memory);p=pack(c,'Tổng hợp các chủ đề tôi đã trao đổi qua các phiên.')
    class NoModel:
        def complete(self,*a,**kw):pytest.fail('History index must not generate medical claims')
    d=router.route(p.data['current_question'],p,memory[2],NoModel())
    assert d.terminal=='answered' and d.trace['calls']==0
    assert 'Dengue là gì?' in d.text and 'Tăng huyết áp là gì?' in d.text


def test_a_new_question_after_the_colon_does_not_hide_the_named_topic(memory):
    """TC-03: "Tiếp tục … về X ở phiên trước: <câu hỏi mới>" failed because the new question's words were never in Memory."""
    grant(memory)
    complete(memory,'Tăng huyết áp ở người từ 65 tuổi trở lên có mục tiêu bao nhiêu?');drain(memory)
    b=session(memory)
    ask=lambda subject:pack(b,f'Tiếp tục nội dung tôi đã hỏi về {subject} ở phiên trước: nhóm tuổi đó có biến chứng gì?').data['cross_session_reference']['status']
    assert ask('tăng huyết áp')=='resolved'
    assert ask('Dengue')==ask('tăng huyết áp và Dengue')=='not_found'


def test_ambiguous_previous_session_and_time_reference(memory):
    grant(memory);a=complete(memory,'Dengue là gì?')
    complete(memory,'Tăng huyết áp là gì?');drain(memory)
    c=session(memory)
    p=pack(c,'Quay lại chủ đề ở cuộc hội thoại trước.')
    assert p.data['cross_session_reference']['status']=='ambiguous'
    assert not p.source_turn_ids
    d=router.route(p.data['current_question'],p,memory[2],None)
    assert d.terminal=='needs_clarification' and d.trace['calls']==0
    with connect(memory[0][0][3]) as conn:
        # Real persisted source timestamp, constrained to yesterday in application timezone.
        conn.execute("update ai_turn set created_at=now()-interval '1 day' where id=%s",(a['id'],))
    p=pack(c,'Giải thích tiếp bệnh tôi hỏi hôm qua.')
    assert p.data['cross_session_reference']['status']=='resolved'
    assert p.data['cross_session_reference']['topics']==['Dengue']


def test_incremental_dedup_and_late_job_does_not_overwrite_dialogue(memory):
    grant(memory);a=complete(memory,'Dengue là gì?')
    second=complete(memory,'Dengue là gì?')
    drain(memory)
    with connect(memory[0][0][3]) as c:
        records=c.execute("select * from learner_context_memory where provenance->>'type'='discussion'").fetchall()
        assert len(records)==1 and records[0]['provenance']['version']==2
        assert {s['turn_id'] for s in records[0]['provenance']['sources']}=={str(a['id']),str(second['id'])}
        before=dialogue.state(c,memory[0][2])
        long_term.capture(c,memory[0][1]['id'],memory[0][2],second['id'])
        after=dialogue.state(c,memory[0][2])
        assert before==after
        assert c.execute('select provenance from learner_context_memory').fetchone()['provenance']['version']==2


def test_explicit_preference_correction_and_repeated_preference(memory):
    grant(memory);complete(memory,'Tôi thích câu trả lời ngắn.');drain(memory)
    b=session(memory);complete(b,'Đính chính: tôi thích giải thích chi tiết.');drain(memory)
    complete(b,'Tôi thích giải thích chi tiết.');drain(memory)
    c=session(memory);p=pack(c,'Sở thích học của tôi?')
    assert [x['content'].casefold().strip(' .!') for x in p.data['authorized_learner_preferences']]==['tôi thích giải thích chi tiết']
    with connect(memory[0][0][3]) as conn:
        records=conn.execute("select * from learner_context_memory where kind='learning_preference'").fetchall()
        assert len(records)==2 and sum(r['active'] for r in records)==1
        assert max(r['provenance']['version'] for r in records)==2
        assert conn.execute('select count(*) n from mastery').fetchone()['n']==0


def test_discussion_correction_is_not_learner_medical_truth(memory):
    grant(memory);complete(memory,'Dengue là gì?')
    complete(memory,'Đính chính: không phải Dengue mà là tăng huyết áp.');drain(memory)
    with connect(memory[0][0][3]) as c:
        records=c.execute('select * from learner_context_memory').fetchall()
        assert len(records)==2
        rejected=next(r for r in records if r['content']=='Dengue là gì?')
        assert rejected['provenance']['replacement']=='tăng huyết áp'
        assert rejected['provenance']['corrected_by']
        assert all(r['kind']=='learner_statement' and not r['provenance']['medical_evidence'] for r in records)


def test_revoke_regrant_and_pending_job_cannot_resurrect_history(memory):
    grant(memory);source=complete(memory,'Dengue là gì?');drain(memory)
    complete(memory,'Tăng huyết áp là gì?') # pending extraction, not yet processed
    c=session(memory)
    with connect(memory[0][0][3]) as conn:consent.withdraw(conn,memory[0][1]['id'],'personalization',utcnow())
    drain(memory)
    p=pack(c,'Giải thích tiếp Dengue ở cuộc hội thoại cũ.')
    assert p.data['cross_session_reference']['status']=='consent_required'
    assert str(source['id']) not in p.source_turn_ids
    grant(memory)
    p=pack(c,'Giải thích tiếp Dengue ở cuộc hội thoại cũ.')
    assert p.data['cross_session_reference']['status']=='not_found'
    with connect(memory[0][0][3]) as conn:
        assert not long_term.originals(conn,memory[0][1]['id'],c[0][2],[str(source['id'])])
        with pytest.raises(ApiError):long_term.capture(conn,memory[0][1]['id'],memory[0][2],source['id'])


def test_two_user_and_module_isolation(memory):
    from app.repo.learners import create
    grant(memory);source=complete(memory,'Dengue là gì?');drain(memory)
    with connect(memory[0][0][3]) as conn:
        other=create(conn,'HV-LTM-OTHER',None,'student','2027-03-15',.9,'Other')
        for kind in ('service','personalization'):consent.give(conn,other,kind,settings()['consent']['version'],utcnow())
        owner=conn.execute('select * from learner where id=%s',(other,)).fetchone()
        sid=chat.create_session(conn,owner['pseudonym_id'],utcnow(),module_id='g1')
        p=context_pack.build(conn,other,sid,'Giải thích tiếp Dengue ở cuộc hội thoại cũ.',tok=memory[2])
        assert p.data['cross_session_reference']['status']=='not_found'
        assert not long_term.originals(conn,other,sid,[str(source['id'])])
    with connect(memory[0][0][3]) as conn:
        # Null/general module must not expose a g1 discussion.
        sid=chat.create_session(conn,memory[0][1]['pseudonym_id'],utcnow())
        p=context_pack.build(conn,memory[0][1]['id'],sid,'Giải thích tiếp Dengue ở cuộc hội thoại cũ.',tok=memory[2])
        assert p.data['cross_session_reference']['status']=='not_found'


def test_unfinished_request_keeps_user_conditions_and_negation(memory,monkeypatch):
    grant(memory)
    q='Dengue là gì nếu không có dấu hiệu cảnh báo?'
    worker=memory[0][0][1][0].app.state.worker
    monkeypatch.setattr(worker,'plan_route',lambda turn:router.Decision(None,'needs_clarification','Bạn muốn giải thích cho nhóm nào?',{'calls':0}))
    complete(memory,q,state='needs_clarification');drain(memory)
    with connect(memory[0][0][3]) as c:
        r=c.execute('select * from learner_context_memory').fetchone()
        assert r['provenance']['unfulfilled'] is True
        assert r['provenance']['question']==q and r['content']==q


def test_cross_session_worker_route_commit_and_reopen(memory,monkeypatch):
    from .test_pending_completion import run_turn
    grant(memory);source=complete(memory,'Dengue là gì?');drain(memory)
    c=session(memory)
    saved,gw=run_turn(c,'Giải thích tiếp Dengue ở cuộc hội thoại cũ nếu không có dấu hiệu cảnh báo.',monkeypatch,answer=True)
    plan=saved['result']['_route_plan']
    assert plan['referenced_turn_ids']==[str(source['id'])]
    assert plan['resolved_entities'][0]['name']=='Dengue'
    assert 'không có dấu hiệu cảnh báo' in plan['search_queries'][0]['text']
    assert saved['context']['router_trace']['personalization_used']
    p=pack(c,'Còn chủ đề đó?')
    assert p.data['active_topic']['title']=='Dengue'
    with connect(memory[0][0][3]) as conn:
        assert dialogue.state(conn,c[0][2])['data']['last_committed_turn']==str(saved['id'])
        assert conn.execute('select count(*) n from ai_turn_event where turn_id=%s and event=\'final\'',(saved['id'],)).fetchone()['n']==1


def test_cross_session_clarification_choice_restores_request(memory,monkeypatch):
    from .test_pending_completion import run_turn
    grant(memory);source=complete(memory,'Dengue là gì?')
    complete(memory,'Tăng huyết áp là gì?');drain(memory)
    c=session(memory)
    original='Giải thích tiếp bệnh ở cuộc hội thoại trước nếu không có dấu hiệu cảnh báo.'
    first,_=run_turn(c,original,monkeypatch)
    assert first['result']['final']['state']=='needs_clarification'
    p=pack(c,'Dengue.')
    assert p.data['cross_session_reference']['status']=='resolved'
    f=semantic_planner.facts('Dengue.',p)
    assert f['restored_question']==original and not f['unresolved_slots']
    result,_=run_turn(c,'Dengue.',monkeypatch,answer=True)
    plan=result['result']['_route_plan']
    assert plan['referenced_turn_ids']==[str(source['id'])]
    assert 'không có dấu hiệu cảnh báo' in plan['search_queries'][0]['text']
    assert pack(c,'Tiếp?').data['pending_clarification'] is None


def test_cross_session_continuation_retains_source_conditions(memory):
    grant(memory)
    complete(memory,'Giải thích Dengue nếu không có dấu hiệu cảnh báo và dưới 5 mg/kg.')
    drain(memory);c=session(memory)
    q='Giải thích tiếp Dengue ở cuộc hội thoại cũ.'
    p=pack(c,q);f=semantic_planner.facts(q,p)
    plan,_=semantic_planner.compile_plan(q,p,f,semantic_planner.Semantics(
        task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
    assert 'nếu không có dấu hiệu cảnh báo và dưới 5 mg/kg' in plan.resolved_question
    assert 'nếu không có dấu hiệu cảnh báo và dưới 5 mg/kg' in plan.search_queries[0].text


def test_negated_preference_does_not_become_confirmed_preference(memory):
    grant(memory)
    complete(memory,'Không đúng là tôi thích câu trả lời ngắn.')
    drain(memory)
    p=pack(session(memory),'Sở thích học của tôi?')
    assert not p.data['authorized_learner_preferences']


def test_bounded_recovery_indexes_pre_feature_consented_source(memory):
    grant(memory);source=complete(memory,'Dengue là gì?')
    with connect(memory[0][0][3]) as conn:
        # Existing completed source with no derivative job, e.g. deployed before this feature.
        conn.execute('delete from ai_memory_job where source_turn_id=%s',(source['id'],))
    drain(memory)
    p=pack(session(memory),'Giải thích tiếp Dengue ở cuộc hội thoại cũ.')
    assert p.data['cross_session_reference']['status']=='resolved'
    assert str(source['id']) in p.source_turn_ids

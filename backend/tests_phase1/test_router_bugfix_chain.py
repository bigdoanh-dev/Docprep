"""Real PG/Redis/Worker commits with controlled non-answer I/O.

Router semantics are scripted. These tests do NOT accept medical generation,
release readiness, native model quality, or NLI. No production gate is changed.
"""
import json
from pathlib import Path
from uuid import uuid4
import pytest
from app.chat import pipeline, semantic_planner as sp, memory_jobs
from app.chat.dialogue_memory import recover
from app.chat.worker import TurnStopped
from app.db import connect
from app.gateway import FakeGateway
from app.repo import chat, consent, dialogue
from app.config import settings
from .test_dialogue_context import memory, pack, complete
from .test_turn_orchestration import paused, submit, claim, row
from .test_long_term_memory import grant, session, drain


def execute(memory,q,m,new=(),relation=None,fail=None,requested_task='explain'):
    state=memory[0]
    def response(task,messages):
        assert task=='router'
        data=json.loads(messages[-1]['content']);f=data['reference_facts']
        return sp.Semantics(task=None if f['task_locked'] else requested_task,targets=[],
            new_entities=[{'text':n} for n in new],relation=relation,
            axes=[] if f['axes_locked'] or f['information_requirement']=='reuse' else ['nội dung'],
            new_information=f['information_requirement']!='reuse',clarification=None,risk='low').model_dump_json()
    with m.context() as scoped:
        scoped.setenv('PHASE_ROUTER_ENABLED','1');scoped.setenv('PHASE_ROUTER_ARCHITECTURE','compact')
        t=submit(state,key=str(uuid4()),text=q);worker,current=claim(state)
        scoped.setattr(worker,'gateway_factory',lambda:FakeGateway(response))
        def boundary(*args,**kwargs):
            if fail:raise TurnStopped(fail)
            return iter([('prepared',pipeline.Prepared(pipeline.ChatOutcome(
                'insufficient_evidence','Component test: no medical answer generated.',[],[]),[]))])
        scoped.setattr(pipeline,'prepare_answer',boundary)
        worker.run(current)
        saved=row(state,t['id'])
    return saved


def test_required_thirteen_turn_memory_contract(memory,monkeypatch,tmp_path):
    grant(memory)
    # Exact user-requested sequence; expected labels exist only in this test.
    sequence=[
        ('Dengue là gì?',(),{'Dengue'}),
        ('Giải thích thêm về triệu chứng.',(),{'Dengue'}),
        ('Còn tăng huyết áp thì sao?',('tăng huyết áp',),{'tăng huyết áp'}),
        ('Giải thích đơn giản hơn giúp mình.',(),{'tăng huyết áp'}),
        ('Chuyển sang cúm.',('cúm',),{'cúm'}),
        ('So sánh chủ đề đầu tiên và chủ đề hiện tại.',(),{'Dengue','cúm'}),
        ('Quay lại chủ đề thứ hai.',(),{'tăng huyết áp'}),
        ('Nó có những đặc điểm gì?',(),{'tăng huyết áp'}),
        ('Không phải tăng huyết áp mà là đái tháo đường.',(),{'đái tháo đường'}),
        ('Nêu nội dung dưới dạng gạch đầu dòng.',(),{'đái tháo đường'}),
    ]
    trace=[]
    for index,(q,new,expected) in enumerate(sequence,1):
        before=pack(memory,q)
        saved=execute(memory,q,monkeypatch,new)
        plan=(saved.get('result') or {}).get('_route_plan') or saved['context'].get('router_trace',{}).get('route_plan')
        assert plan and {e['name'] for e in plan['resolved_entities']}==expected,(index,saved.get('error'))
        if index==10:
            # A non-answer source cannot be reformatted into a verified answer.
            assert saved['status']=='failed' and saved['error']['code']=='route_reuse_source_invalid'
        else:
            assert saved['status']=='completed',saved.get('error')
            assert saved['result']['final']['state']=='insufficient_evidence'
        after=pack(memory,'Hello!')
        trace.append({'step':index,'turn_id':str(saved['id']),'original_question':q,
            'prior_active_topic':before.data['prior_active_topic'],'memory_proposed_topic':before.data['memory_proposed_topic'],
            'pending_before':before.data['pending_clarification'],'pending_after':after.data['pending_clarification'],
            'route_plan':plan,'trace':saved['context'].get('router_trace'),
            'status':saved['status'],'error':saved.get('error'),'knowledge_e2e':'NOT RUN; controlled non-answer boundary'})
    drain(memory)
    b=session(memory)
    for index,q in enumerate([
        'Tổng hợp các chủ đề tôi đã trao đổi qua các phiên.',
        'Nhắc lại câu hỏi đầu tiên trong phiên trước.',
        'Giải thích tiếp chủ đề tôi đã hỏi về Dengue.',
    ],11):
        before=pack(b,q);saved=execute(b,q,monkeypatch)
        assert saved['status']=='completed',(index,saved.get('error'))
        if index==12:assert 'Dengue là gì?' in saved['result']['answer']['text']
        if index==13:assert saved['result']['_route_plan']['resolved_entities'][0]['name']=='Dengue'
        trace.append({'step':index,'turn_id':str(saved['id']),'original_question':q,'context':before.data,
            'route_plan':saved['result'].get('_route_plan'),'trace':saved['context'].get('router_trace'),
            'status':saved['status'],'error':saved.get('error'),'knowledge_e2e':'NOT RUN; controlled non-answer boundary'})
    out=Path(__file__).resolve().parents[2]/'docs/router-bugfixes-20261218/evidence'
    try:
        out.mkdir(parents=True,exist_ok=True)
        (out/'scripted-thirteen-turns.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2,default=str))
    except OSError:
        (Path('/tmp')/'scripted-thirteen-turns.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2,default=str))


@pytest.mark.parametrize('prior_state',['answered','needs_clarification','declined','runtime_error','nli_block'])
@pytest.mark.parametrize('q,new',[
    ('Tăng huyết áp là gì?',()),
    ('Còn tăng huyết áp thì sao?',('tăng huyết áp',)),
])
def test_switch_after_terminal_or_pending_preserves_old_topic(memory,monkeypatch,prior_state,q,new):
    complete(memory,'Dengue là gì?')
    if prior_state in ('runtime_error','nli_block'):
        failed=execute(memory,'Giải thích thêm về nó.',monkeypatch,
            fail='ai_timeout' if prior_state=='runtime_error' else 'mandatory_nli_model_not_qualified')
        assert failed['status']=='failed'
    elif prior_state=='needs_clarification':
        from app.chat.dialogue_memory import Observation
        complete(memory,'Giải thích bệnh đó.',Observation(action='clarify',pending={'required_slots':['reference']}),state=prior_state)
    elif prior_state=='declined':complete(memory,'Xin tư vấn ca bệnh.',state='declined')
    saved=execute(memory,q,monkeypatch,new)
    assert saved['status']=='completed',saved.get('error')
    assert [e['name'].casefold() for e in saved['result']['_route_plan']['resolved_entities']]==['tăng huyết áp']
    after=pack(memory,'Hello!')
    assert after.data['prior_active_topic']['title'].casefold()=='tăng huyết áp'
    assert after.data['pending_clarification'] is None
    with connect(memory[0][0][3]) as conn:
        s,a,st,reg,*_=recover(conn,memory[0][1]['id'],memory[0][2])
        assert {t.title.casefold() for t in reg.values()}>={'dengue','tăng huyết áp'}
        assert st.state_version==s['state_version']
    trace=saved['context']['router_trace']
    assert trace['committed_state_version']==st.state_version and trace['pending_after'] is None


def test_pending_comparison_commits_with_origin_conditions_and_source(memory,monkeypatch):
    from app.chat.dialogue_memory import Observation
    original='So sánh hai bệnh khi không có yếu tố X và ngưỡng dưới 5 kPa.'
    source=complete(memory,original,Observation(action='clarify',pending={'required_slots':['reference']}),state='needs_clarification')
    saved=execute(memory,'Dengue và cúm.',monkeypatch,('Dengue','cúm'),'clarification',requested_task='compare')
    assert saved['status']=='completed',saved.get('error')
    plan=saved['result']['_route_plan']
    assert plan['intent']=='compare' and plan['topic_action']=='clarification_resolved'
    assert str(source['id']) in plan['referenced_turn_ids']
    assert 'khi không có yếu tố X và ngưỡng dưới 5 kPa' in plan['search_queries'][0]['text']
    assert pack(memory,'Hello!').data['pending_clarification'] is None


def test_embedded_correction_cannot_supersede_long_term_discussion(memory,monkeypatch):
    grant(memory);complete(memory,'Alpha là gì?');drain(memory)
    saved=execute(memory,'Phân tích phát biểu “không phải Alpha mà là Beta”.',monkeypatch)
    assert saved['status']=='completed',saved.get('error')
    assert saved['result']['_route_plan']['topic_action']!='correct'
    drain(memory)
    with connect(memory[0][0][3]) as conn:
        old=conn.execute("select provenance from learner_context_memory where content='Alpha là gì?'").fetchone()
        assert 'replacement' not in old['provenance'] and 'corrected_by' not in old['provenance']

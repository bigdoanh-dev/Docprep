"""Focused acceptance of dialogue recap, recall quality and forget integration."""
import json
import unicodedata
from uuid import uuid4
import pytest
from app.chat import conversation_summary, context_pack
from app.chat.dialogue_memory import Observation
from app.config import settings
from app.db import connect
from app.repo import dialogue, consent, memory_control, long_term
from app.errors import ApiError
from app.chat.worker import utcnow
from .test_dialogue_context import memory, complete as complete_turn, pack
from .test_turn_orchestration import paused
from .test_long_term_memory import grant, session, drain


def complete(memory, question, obs=None, answer='Nội dung hội thoại kiểm thử.', state='answered'):
    # Deliberately controlled answer seam for summary tests. Robot questions
    # are outside the medical corpus, so retrieval would otherwise end early.
    from app.chat import pipeline
    p,monkeypatch,_=memory
    with monkeypatch.context() as scoped:
        scoped.setattr(p[0][1][0].app.state.worker,'prepare',lambda *args:iter([
            ('prepared',pipeline.Prepared(None,[],task='answer'))]))
        return complete_turn(memory,question,obs,answer,state)


def recap(memory, **params):
    return memory[0][0][1][0].get(f'/v1/chat/sessions/{memory[0][2]}/summary',params=params)


def test_recap_both_sides_conditions_corrections_and_unresolved(memory):
    a=complete(memory,'Robot Alpha là gì nếu không có mạng?',Observation('Robot Alpha',action='switch'),
               answer='Chỉ dùng bộ học liệu khi không có mạng. Không bỏ qua điều kiện 5 mg/kg.')
    b=complete(memory,'Không phải Robot Alpha mà là Robot Beta.',Observation('Robot Beta',action='correct'),
               answer='Bạn muốn biết phần nào?',state='needs_clarification')
    before=len(memory[0][0][2].calls)
    response=recap(memory);assert response.status_code==200,response.text
    data=response.json()['summary'];assert data['schema']=='conversation.summary.v2'
    first=data['entries'][0]
    assert first['source_turn_id']==str(a['id'])
    assert 'không có mạng' in first['conditions'][0]
    assert '5 mg/kg' in first['assistant'] and 'Không bỏ qua' in first['assistant']
    assert first['assistant_verification']=='unverified_ai_claim' and not first['medical_evidence']
    assert data['corrections'][0]['source_turn_id']==str(b['id'])
    assert data['open_items'][0]['status']=='needs_clarification'
    assert len(memory[0][0][2].calls)==before


def test_summary_job_uses_original_answers_and_whole_source_spans(memory):
    q='Robot Alpha là gì? '+('Mô tả rất dài. '*30)+' Nếu không có mạng thì sao?'
    a=complete(memory,q,Observation('Robot Alpha',action='switch'),answer='Có thể mở bài đã lưu. Không được coi lịch sử là học liệu.')
    p=memory[0]
    with connect(p[0][3]) as c:
        s,_=dialogue.scope(c,p[1]['id'],p[2]);dialogue.request_summary(c,s,dialogue.catalogue(c,p[1]['id'],p[2]))
    assert context_pack.summary_once(lambda:connect(p[0][3]))
    with connect(p[0][3]) as c:
        stored=dialogue.latest_summary(c,p[2],s['context_epoch'])['data']
    entry=stored['entries'][0]
    assert 'Không được coi lịch sử' in entry['assistant']
    assert 'Nếu không có mạng' in entry['question']
    for quote in entry['question_quotes']:
        assert q[quote['start']:quote['end']]==quote['text']
    assert entry['truncated'] and stored['covered_turn_ids']==[str(a['id'])]


def test_summary_pagination_is_versioned_and_forget_removes_originals(memory):
    grant(memory)
    a=complete(memory,'Robot Alpha là gì?');complete(memory,'Robot Beta là gì?');drain(memory)
    first=recap(memory,limit=1).json();assert first['next_cursor'] is not None
    second=recap(memory,limit=1,after=first['next_cursor'],state_version=first['state_version'],memory_revision=first['memory_revision'])
    assert second.status_code==200 and 'Beta' in second.json()['summary']['entries'][0]['question']
    with connect(memory[0][0][3]) as c:
        target=c.execute('select id from learner_context_memory where source_turn_id=%s',(a['id'],)).fetchone()['id']
        memory_control.forget(c,memory[0][1]['id'],str(uuid4()),memory_id=target)
    stale=recap(memory,after=first['next_cursor'],state_version=first['state_version'],memory_revision=first['memory_revision'])
    assert stale.status_code==409 and stale.json()['error']['code']=='summary_changed'
    fresh=recap(memory).json();assert fresh['total_visible_turns']==1
    assert 'Alpha' not in json.dumps(fresh,ensure_ascii=False)
    assert recap(memory,limit=65).status_code==422


def test_recap_owner_and_revoked_personalized_answer(memory):
    grant(memory);complete(memory,'Robot Alpha là gì?',answer='Nội dung cá nhân hóa riêng của tôi.')
    assert 'Nội dung cá nhân hóa' in recap(memory).text
    from app.repo.learners import create
    with connect(memory[0][0][3]) as c:
        other=create(c,'HV-RECAP-OTHER',None,'student','2027-03-15',.9,'Other')
        consent.give(c,other,'service',settings()['consent']['version'],utcnow())
        with pytest.raises(ApiError,match='session_not_found'):
            conversation_summary.page(c,other,memory[0][2])
    with connect(memory[0][0][3]) as c:consent.withdraw(c,memory[0][1]['id'],'personalization',utcnow())
    fresh=recap(memory).json()['summary']['entries'][0]
    assert fresh['assistant'] is None and fresh['personalized_answer_omitted']
    assert not fresh['assistant_quotes']


def test_glossary_recall_no_accents_aliases_and_isolation(memory,monkeypatch):
    grant(memory)
    a=complete(memory,'Robot Alpha là gì?',Observation('Robot Alpha',aliases=('Máy học A',),action='switch'))
    complete(memory,'Robot Beta là gì?');drain(memory)
    # These are approved glossary equivalences supplied by the existing content
    # seam, not new hardcoded medical synonyms in the implementation.
    from app.repo import content
    monkeypatch.setattr(content,'glossary',lambda c:[{'term':'Robot Alpha','synonyms':['Máy học A'],'ambiguous':False}])
    new=session(memory)
    for q in ['Giải thích tiếp Máy học A ở cuộc hội thoại cũ.',
              'Giai thich tiep may hoc A o cuoc hoi thoai cu.',
              unicodedata.normalize('NFD','Giải thích tiếp Robot Alpha ở cuộc hội thoại cũ.')]:
        p=pack(new,q);cross=p.data['cross_session_reference']
        assert cross['status']=='resolved',(q,cross)
        assert str(a['id']) in p.source_turn_ids
    unknown=pack(new,'Giải thích tiếp Robot Gamma ở cuộc hội thoại cũ.')
    assert unknown.data['cross_session_reference']['status']=='not_found'
    assert pack(session(memory,module='g2'),'Giải thích tiếp Robot Alpha ở cuộc hội thoại cũ.').data['cross_session_reference']['status']=='not_found'


def test_forgotten_recall_does_not_leak_candidate_topic(memory):
    grant(memory);a=complete(memory,'Robot Alpha là gì?');drain(memory)
    with connect(memory[0][0][3]) as c:
        target=c.execute('select id from learner_context_memory where source_turn_id=%s',(a['id'],)).fetchone()['id']
        memory_control.forget(c,memory[0][1]['id'],str(uuid4()),memory_id=target)
    cross=pack(session(memory),'Quay lại chủ đề ở cuộc hội thoại trước.').data['cross_session_reference']
    assert cross['status']=='not_found' and cross['topics']==[]


def test_publish_old_summary_after_memory_mutation_is_rejected(memory):
    grant(memory);complete(memory,'Robot Alpha là gì?')
    p=memory[0]
    with connect(p[0][3]) as c:
        s,_=dialogue.scope(c,p[1]['id'],p[2]);dialogue.request_summary(c,s,dialogue.catalogue(c,p[1]['id'],p[2]))
    with connect(p[0][3]) as c:job=dialogue.claim_summary(c)
    with connect(p[0][3]) as c:memory_control.remember(c,p[1]['id'],str(uuid4()),'Tôi thích ví dụ minh họa.')
    with connect(p[0][3]) as c:
        assert not dialogue.publish_summary(c,job,{'entries':[]})
        assert dialogue.latest_summary(c,p[2],s['context_epoch']) is None


def test_complete_sentence_extraction_never_drops_internal_negation_or_units():
    text='Chỉ dùng khi không vượt 5 mg/kg. Không áp dụng nếu điều kiện chưa đủ.'
    quotes,truncated=conversation_summary.quotes(text)
    assert not truncated and ' '.join(q['text'] for q in quotes)==text
    quotes,truncated=conversation_summary.quotes('Không '+('có điều kiện '*1000)+'5 mg/kg.',budget=100)
    assert not quotes and truncated


def test_budget_omitted_summary_does_not_hide_original_turn(memory):
    a=complete(memory,'Robot Alpha là gì? '+('Điều kiện của câu hỏi cần giữ nguyên. '*10),
               Observation('Robot Alpha',action='switch'),answer=('Không tự bỏ điều kiện 5 mg/kg trong nội dung hội thoại. '*12))
    complete(memory,'Robot Beta là gì?',Observation('Robot Beta',action='switch'))
    p=memory[0]
    with connect(p[0][3]) as c:
        s,_=dialogue.scope(c,p[1]['id'],p[2]);dialogue.request_summary(c,s,dialogue.catalogue(c,p[1]['id'],p[2]))
    assert context_pack.summary_once(lambda:connect(p[0][3]))
    result=pack(memory,'Tiếp tục học.',context_window=4096,output_reserve=768)
    assert str(a['id']) in result.source_turn_ids
    assert result.token_count<=result.token_limit


def test_question_only_summary_is_upgraded_on_next_completed_turn(memory):
    from psycopg.types.json import Jsonb
    a=complete(memory,'Robot Alpha là gì?')
    p=memory[0]
    with connect(p[0][3]) as c:
        s,_=dialogue.scope(c,p[1]['id'],p[2]);dialogue.request_summary(c,s,dialogue.catalogue(c,p[1]['id'],p[2]))
    assert context_pack.summary_once(lambda:connect(p[0][3]))
    with connect(p[0][3]) as c:
        c.execute("update conversation_summary set data=%s where session_id=%s and status='ready'",(
            Jsonb({'schema':'conversation.summary.v1','entries':[{'source_turn_id':str(a['id']),'turn':str(a['seq']),'question':'Robot Alpha là gì?'}]}),p[2]))
    complete(memory,'Robot Beta là gì?')
    assert context_pack.summary_once(lambda:connect(p[0][3]))
    with connect(p[0][3]) as c:
        assert dialogue.latest_summary(c,p[2],s['context_epoch'])['data']['schema']=='conversation.summary.v2'


def test_followup_retains_source_conditions_without_overriding_explicit_new_ones(memory):
    from app.chat import semantic_planner as planner
    complete(memory,'Giải thích Robot Alpha nếu không có mạng và dưới 5 mg/kg.',Observation('Robot Alpha',action='switch'))
    q='Giải thích đơn giản hơn giúp mình.'
    p=pack(memory,q);facts=planner.facts(q,p)
    assert facts['conditions']==['nếu không có mạng và dưới 5 mg/kg']
    plan,_=planner.compile_plan(q,p,facts,planner.Semantics(task=None,targets=[],axes=[],new_information=True,clarification=None,risk='low'))
    assert 'nếu không có mạng và dưới 5 mg/kg' in plan.search_queries[0].text
    new='Giải thích đơn giản hơn nếu có mạng.'
    facts=planner.facts(new,pack(memory,new))
    assert facts['conditions']==['nếu có mạng']


def test_restricted_turn_cannot_read_personalized_answer_via_summary(memory):
    import copy
    grant(memory);complete(memory,'Robot Alpha là gì?',answer='Câu trả lời cá nhân hóa không được mở rộng quyền.')
    complete(memory,'Robot Beta là gì?')
    p=memory[0]
    with connect(p[0][3]) as c:
        s,auth=dialogue.scope(c,p[1]['id'],p[2]);dialogue.request_summary(c,s,dialogue.catalogue(c,p[1]['id'],p[2]))
    assert context_pack.summary_once(lambda:connect(p[0][3]))
    snapshot=copy.deepcopy(auth);snapshot['grants']['personalization']['granted']=False
    result=pack(memory,'Tiếp tục học.',authorization_snapshot=snapshot)
    assert 'Câu trả lời cá nhân hóa' not in result.router_json()
    assert not result.data['policy']['personalization_allowed']


def test_repeated_question_in_new_session_keeps_previous_session_source(memory):
    grant(memory);a=complete(memory,'Robot Alpha là gì?');drain(memory)
    new=session(memory);complete(new,'Robot Alpha là gì?');drain(memory)
    p=pack(new,'Giải thích tiếp Robot Alpha ở cuộc hội thoại trước.')
    assert p.data['cross_session_reference']['status']=='resolved'
    assert str(a['id']) in p.source_turn_ids
    with connect(memory[0][0][3]) as c:
        assert {str(r['id']) for r in long_term.originals(c,memory[0][1]['id'],new[0][2],[str(a['id'])])}=={str(a['id'])}

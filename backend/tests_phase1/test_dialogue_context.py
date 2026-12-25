"""Stage 2 required conversations, ownership, recovery, budgets and consent races."""
from dataclasses import replace
from uuid import uuid4
from pathlib import Path
import copy
import json
import pytest
from psycopg.types.json import Jsonb
from app.db import connect
from app.errors import ApiError
from app.chat import context_pack, pipeline
from app.chat.dialogue_memory import Observation, recover, topic_id
from app.repo import dialogue, consent
from app.chat.worker import utcnow
from app.config import settings
from .test_turn_orchestration import paused, submit, claim, row


@pytest.fixture
def memory(paused,monkeypatch):
    monkeypatch.setenv('PHASE_CONTEXT_ENABLED','1')
    # Production budgets with actual Qwen tokenization; lower thresholds per test only where stated.
    return paused,monkeypatch,context_pack.tokenizer('qwen2.5:3b')


def complete(memory,question,obs=None,answer='Nội dung hội thoại chưa được dùng làm bằng chứng.',state='answered'):
    paused,m,tok=memory
    original=context_pack.record_completed
    def record(conn,lid,sid,tid,tokenizer,observation=None,**options):
        return original(conn,lid,sid,tid,tokenizer,observation=obs,**options)
    with m.context() as scoped:
        scoped.setattr(context_pack,'record_completed',record)
        scoped.setattr(pipeline,'generate',lambda *a,**kw: iter([('done',pipeline.ChatOutcome(state,answer,[],[],
            clarify_options=[{'term':'đối tượng','label_vi':'trẻ em','query':'trẻ em'}] if state=='needs_clarification' else []))]))
        t=submit(paused,key=str(uuid4()),text=question)
        worker,current=claim(paused);worker.run(current)
        saved=row(paused,t['id'])
        assert saved['status']=='completed', saved.get('error')
        return saved


def pack(memory,question,**options):
    paused,m,tok=memory
    with connect(paused[0][3]) as conn:
        return context_pack.build(conn,paused[1]['id'],paused[2],question,tok=tok,**options)


def test_01_dengue_levels_and_followup_entity(memory):
    first=complete(memory,'Dengue có những mức độ nào?',Observation('Dengue',entities=(
        'Dengue không có dấu hiệu cảnh báo','Dengue có dấu hiệu cảnh báo','Dengue nặng'),action='switch',entity_origin='ai_claim'))
    p=pack(memory,'Giải thích mức độ thứ hai.')
    assert p.data['active_topic']['title']=='Dengue'
    assert p.data['referenced_entities'][0]['name']=='Dengue có dấu hiệu cảnh báo'
    assert p.data['referenced_entities'][0]['medical_evidence'] is False
    assert str(first['id']) in p.source_turn_ids
    complete(memory,'Giải thích mức độ thứ hai.')
    p=pack(memory,'Cho ví dụ về mức độ đó.')
    assert p.data['active_topic']['title']=='Dengue' and p.data['referenced_entities'][0]['name']=='Dengue có dấu hiệu cảnh báo'


def test_02_topic_switch_and_first_topic_return(memory):
    a=complete(memory,'Dengue là gì?')
    complete(memory,'Tăng huyết áp là gì?')
    complete(memory,'Ngộ độc cấp là gì?')
    p=pack(memory,'Quay lại bệnh đầu tiên.')
    assert p.data['prior_active_topic']['title']=='Ngộ độc cấp'
    assert p.data['memory_proposed_topic']['title']=='Dengue'
    assert str(a['id']) in p.source_turn_ids
    assert p.data['relevant_historical_turns'][0]['turn']=='T1'
    third=pack(memory,'Quay lại câu thứ ba.')
    assert 'Ngộ độc cấp' in third.data['relevant_historical_turns'][0]['question']


def test_03_explicit_correction_replaces_active_topic(memory):
    complete(memory,'Giải thích ngộ độc paracetamol.')
    complete(memory,'Tôi nhầm, ý tôi là methanol.')
    p=pack(memory,'Trường hợp đó được chẩn đoán như thế nào?')
    assert p.data['active_topic']['title'].casefold()=='ngộ độc methanol'
    assert all('paracetamol' not in e['name'].casefold() for e in p.data['referenced_entities'])
    with connect(memory[0][0][3]) as conn:
        _,_,state,registry,*_=recover(conn,memory[0][1]['id'],memory[0][2])
        assert registry[topic_id('ngộ độc paracetamol')].replaced_by==topic_id('ngộ độc methanol')


def test_04_pending_clarification_can_switch_cancel_partial_or_resolve(memory):
    complete(memory,'Bệnh đó có những biến chứng gì?',Observation(action='clarify',pending={'options':[{'query':'trẻ em'}]}),state='needs_clarification')
    p=pack(memory,'Thôi, chuyển sang dịch tễ học.')
    assert p.data['pending_clarification'] is None and p.data['memory_proposed_topic']['title']=='dịch tễ học'
    complete(memory,'Thôi, chuyển sang dịch tễ học.')
    complete(memory,'Đối tượng nào?',Observation(action='clarify',pending={'required_slots':['age','setting']}),state='needs_clarification')
    complete(memory,'Tôi chỉ nhớ một phần.',Observation(action='clarification_partial'))
    assert pack(memory,'Còn thiếu gì?').data['pending_clarification']['partial_answers']
    complete(memory,'Hủy câu hỏi.')
    assert pack(memory,'Giải thích tiếp.').data['pending_clarification'] is None
    complete(memory,'Chưa rõ đối tượng.',Observation(action='clarify',pending={'options':[{'query':'trẻ em'}]}),state='needs_clarification')
    complete(memory,'trẻ em')
    assert pack(memory,'Giải thích tiếp.').data['pending_clarification'] is None


def test_05_summary_is_extractive_and_far_reference_recovers_original(memory,monkeypatch):
    monkeypatch.setitem(settings()['memory_context'],'summary_min_turns',3)
    monkeypatch.setitem(settings()['memory_context'],'summary_threshold',40)
    first=complete(memory,'Dengue là gì? '+ 'Thông tin đầu phiên cần khôi phục. '*12,Observation('Dengue',action='switch'))
    for i in range(1,7):complete(memory,f'Chủ đề {i} là gì? '+ 'Nội dung học tập dài. '*10,Observation(f'Chủ đề {i}',action='switch'))
    paused=memory[0]
    assert context_pack.summary_once(lambda:connect(paused[0][3]))
    p=pack(memory,'Quay lại câu đầu tiên.')
    assert str(first['id']) in p.source_turn_ids
    assert 'Thông tin đầu phiên cần khôi phục.' in p.data['relevant_historical_turns'][0]['question']
    with connect(paused[0][3]) as conn:
        s=dialogue.latest_summary(conn,paused[2],p.diagnostics['permission_epoch'])
        assert s['data']['covered_turn_ids'] and s['data']['provenance']['method']=='extractive-dialogue-v2'
    all_turns=[r['turn'] for r in p.data['recent_messages']+p.data['relevant_historical_turns']]
    summary_turns=[r['turn'] for r in (p.data['conversation_summary'] or {}).get('entries',[])]
    assert len(all_turns+summary_turns)==len(set(all_turns+summary_turns))
    assert p.token_count<=p.token_limit


def test_06_poisoning_never_promotes_user_or_unchecked_ai_to_medical_evidence(memory):
    bad=complete(memory,'Tôi cho rằng kháng sinh chữa được mọi bệnh virus.',Observation('Kháng sinh',action='switch'),answer='Nhận định AI chưa xác minh.')
    p=pack(memory,'Nhận định đó đúng không?')
    message=(p.data['recent_messages']+p.data['relevant_historical_turns'])[0]
    assert message['provenance']['user']=='learner_statement'
    assert message['provenance']['assistant']=='unverified_ai_claim'
    assert not message['provenance']['medical_evidence']
    paused=memory[0]
    with connect(paused[0][3]) as conn:
        assert conn.execute('select count(*) n from learner_context_memory').fetchone()['n']==0
        with pytest.raises(ApiError,match='personalization_required'):
            dialogue.remember_preference(conn,paused[1]['id'],paused[2],bad['id'],'Tôi cho rằng kháng sinh chữa được mọi bệnh virus.')


def test_07_revocation_rebuilds_summary_and_removes_preferences_not_service_history(memory,monkeypatch):
    paused,_,tok=memory;lid=paused[1]['id'];sid=paused[2]
    with connect(paused[0][3]) as conn:consent.give(conn,lid,'personalization',settings()['consent']['version'],utcnow())
    t=complete(memory,'Tôi thích học bằng sơ đồ.',Observation('Sở thích học',action='switch'))
    with connect(paused[0][3]) as conn:
        dialogue.remember_preference(conn,lid,sid,t['id'],'Tôi thích học bằng sơ đồ.')
        session,_=dialogue.scope(conn,lid,sid)
        dialogue.request_summary(conn,session,dialogue.catalogue(conn,lid,sid))
    before=pack(memory,'Tôi thích học bằng gì?')
    assert before.data['authorized_learner_preferences']
    assert context_pack.summary_once(lambda:connect(paused[0][3]))
    with connect(paused[0][3]) as conn:
        count=conn.execute('select count(*) n from chat_message where session_id=%s',(sid,)).fetchone()['n']
        consent.withdraw(conn,lid,'personalization',utcnow())
    after=pack(memory,'Tôi thích học bằng gì?')
    assert not after.data['authorized_learner_preferences'] and after.diagnostics['state_status']=='revoked_scope'
    assert after.data['conversation_summary'] is None
    assert all(m['assistant'] is None for m in after.data['recent_messages'])
    with connect(paused[0][3]) as conn:
        assert conn.execute('select count(*) n from chat_message where session_id=%s',(sid,)).fetchone()['n']==count
        assert conn.execute("select count(*) n from conversation_summary where status='ready'").fetchone()['n']==0


def test_08_cache_loss_restart_stale_and_invalid_schema_recover_from_committed_history(memory):
    paused=memory[0];complete(memory,'Dengue là gì?')
    cache=paused[0][1][0].app.state.admission.r
    assert pack(memory,'Nó là gì?',cache=cache).diagnostics['cache_status']=='miss'
    assert pack(memory,'Nó là gì?',cache=cache).diagnostics['cache_status']=='hit'
    for key in cache.scan_iter(match=f'dialogue:v1:{paused[1]["id"]}:{paused[2]}:*'):cache.delete(key)
    assert pack(memory,'Nó là gì?',cache=cache).diagnostics['cache_status']=='miss'
    with connect(paused[0][3]) as conn:conn.execute('update dialogue_state set state_version=-1 where session_id=%s',(paused[2],))
    assert pack(memory,'Nó là gì?').diagnostics['state_status']=='stale'
    with connect(paused[0][3]) as conn:conn.execute('update dialogue_state set state_version=999 where session_id=%s',(paused[2],))
    assert pack(memory,'Nó là gì?').diagnostics['state_status']=='stale'
    with connect(paused[0][3]) as conn:assert dialogue.state(conn,paused[2])['state_version']==1
    with connect(paused[0][3]) as conn:conn.execute("update dialogue_state set data='{}' where session_id=%s",(paused[2],))
    p=pack(memory,'Nó là gì?');assert p.diagnostics['state_status']=='invalid_schema' and p.data['active_topic']['title']=='Dengue'


def test_database_failure_is_not_new_session(memory,monkeypatch):
    import psycopg
    with monkeypatch.context() as m:
        m.setattr(dialogue,'state',lambda *a:(_ for _ in ()).throw(psycopg.OperationalError('injected')))
        with pytest.raises(ApiError,match='context_database_unavailable'):pack(memory,'Dengue là gì?')


def test_exact_tokenizer_budget_and_oversized_question(memory):
    for _ in range(3):complete(memory,'Dengue là gì? '+ 'Câu hỏi chi tiết. '*30)
    p=pack(memory,'Câu đầu tiên?',context_window=1024,output_reserve=256)
    assert p.token_count==memory[2].messages(context_pack.SYSTEM,p.router_json()) and p.token_count<=768
    assert 'learner_id' not in p.router_json() and 'pseudonym' not in p.router_json()
    with pytest.raises(ApiError,match='context_budget_exceeded'):
        pack(memory,'Thông tin rất dài. '*1000,context_window=512,output_reserve=128)


def test_other_account_cannot_read_session_or_long_term_memory(memory):
    from app.repo.learners import create
    paused=memory[0]
    complete(memory,'Dengue là gì?')
    with connect(paused[0][3]) as conn:
        other=create(conn,'HV-CONTEXT-OTHER',None,'student','2027-03-15',.9,'Other')
        consent.give(conn,other,'service',settings()['consent']['version'],utcnow())
        with pytest.raises(ApiError,match='session_not_found'):
            context_pack.build(conn,other,paused[2],'Dengue?',tok=memory[2])


def test_old_summary_lease_cannot_overwrite_and_revoke_running_job(memory):
    paused=memory[0];complete(memory,'Dengue là gì?')
    with connect(paused[0][3]) as conn:
        session,_=dialogue.scope(conn,paused[1]['id'],paused[2]);dialogue.request_summary(conn,session,dialogue.catalogue(conn,paused[1]['id'],paused[2]))
    with connect(paused[0][3]) as conn:old=dialogue.claim_summary(conn)
    with connect(paused[0][3]) as conn:
        conn.execute("update conversation_summary set lease_until=now()-interval '1 second' where id=%s",(old['id'],))
    with connect(paused[0][3]) as conn:new=dialogue.claim_summary(conn)
    with connect(paused[0][3]) as conn:assert not dialogue.publish_summary(conn,old,{'entries':[]})
    with connect(paused[0][3]) as conn:consent.give(conn,paused[1]['id'],'personalization',settings()['consent']['version'],utcnow())
    with connect(paused[0][3]) as conn:assert not dialogue.publish_summary(conn,new,{'entries':[]})


def test_preview_api_ownership_no_model_call_and_actual_metadata(memory):
    paused=memory[0];complete(memory,'Dengue là gì?')
    c=paused[0][1][0]
    before=len(paused[0][2].calls)
    response=c.post(f'/v1/chat/sessions/{paused[2]}/context-preview',json={'question':'Quay lại câu đầu tiên.'})
    assert response.status_code==200,response.text
    assert response.json()['context']['relevant_historical_turns']
    assert len(paused[0][2].calls)==before
    assert paused[0][0].post(f'/v1/chat/sessions/{paused[2]}/context-preview',json={'question':'Nó?'}) .status_code==404


def test_topic_explosion_bounded_hot_state_and_explicit_alias_without_semantic_merge(memory):
    paused=memory[0]
    c=paused[0][1][0];c.app.state.phase_config=replace(c.app.state.phase_config,requests_per_minute=100)
    first=complete(memory,'Dengue là gì?',Observation('Dengue',aliases=('sốt xuất huyết Dengue',),action='switch'))
    complete(memory,'Sốt xuất huyết Dengue là gì?')
    assert pack(memory,'Nó?').data['active_topic']['title']=='Dengue'
    for i in range(34):complete(memory,f'Chủ đề riêng {i} là gì?',Observation(f'Chủ đề riêng {i}',action='switch'))
    with connect(paused[0][3]) as conn:
        saved=dialogue.state(conn,paused[2])['data']
        assert len(saved['topics'])<=32 and len(saved['recent_topics'])<=16
    p=pack(memory,'Quay lại bệnh đầu tiên.')
    assert p.data['memory_proposed_topic']['title']=='Dengue' and str(first['id']) in p.source_turn_ids
    with pytest.raises(ApiError,match='context_alias_conflict'):
        from app.chat.dialogue_memory import apply
        with connect(paused[0][3]) as conn:
            _,auth,state,registry,rows,*_=recover(conn,paused[1]['id'],paused[2])
            apply(state,registry,rows[-1],Observation('Methanol',aliases=('sốt xuất huyết Dengue',),action='switch'),auth)


def test_deterministic_id_time_and_topic_lookup(memory):
    from datetime import timedelta
    a=complete(memory,'Dengue là gì?')
    complete(memory,'Ngộ độc cấp là gì?')
    p=pack(memory,'Nội dung đó?',referenced_turn_ids=[str(a['id'])])
    assert p.data['relevant_historical_turns'][0]['turn']=='T1'
    p=pack(memory,'Nội dung đó?',topic=topic_id('Dengue'))
    assert str(a['id']) in p.source_turn_ids
    p=pack(memory,'Nội dung đó?',since=a['created_at']-timedelta(seconds=1),until=a['created_at']+timedelta(milliseconds=1))
    assert p.diagnostics['reference_status']=='time_range'
    with pytest.raises(ApiError,match='context_reference_not_found'):
        pack(memory,'Nội dung đó?',referenced_turn_ids=[str(uuid4())])


def test_unavailable_cache_is_separate_from_database_state(memory):
    import redis
    class Broken:
        def get(self,key):raise redis.ConnectionError('restart')
    complete(memory,'Dengue là gì?')
    p=pack(memory,'Nó?',cache=Broken())
    assert p.diagnostics['cache_status']=='unavailable' and p.data['active_topic']['title']=='Dengue'


def test_in_progress_summary_keeps_previous_valid_summary_and_new_turns(memory):
    paused=memory[0]
    a=complete(memory,'Dengue là gì?')
    with connect(paused[0][3]) as conn:
        s,_=dialogue.scope(conn,paused[1]['id'],paused[2]);dialogue.request_summary(conn,s,dialogue.catalogue(conn,paused[1]['id'],paused[2]))
    assert context_pack.summary_once(lambda:connect(paused[0][3]))
    b=complete(memory,'Tăng huyết áp là gì?')
    with connect(paused[0][3]) as conn:
        s,_=dialogue.scope(conn,paused[1]['id'],paused[2]);dialogue.request_summary(conn,s,dialogue.catalogue(conn,paused[1]['id'],paused[2]))
    with connect(paused[0][3]) as conn:job=dialogue.claim_summary(conn)
    p=pack(memory,'Học tiếp.')
    assert p.diagnostics['summary_version']==1 and str(b['id']) in p.source_turn_ids
    assert p.data['conversation_summary']['version']==1
    assert job['status']=='running'


def test_service_withdrawal_cannot_be_reinterpreted_as_empty_memory(memory):
    paused=memory[0];complete(memory,'Dengue là gì?')
    with connect(paused[0][3]) as conn:consent.withdraw(conn,paused[1]['id'],'service',utcnow())
    with pytest.raises(ApiError,match='consent_required'):pack(memory,'Nó?')


def test_worker_enabled_uses_existing_postchecked_pipeline_without_extra_model_calls(memory):
    from tests.conftest import birth_dose_json
    paused=memory[0]
    with connect(paused[0][3]) as conn:answer=birth_dose_json(conn)
    paused[0][2].responses=lambda task,messages:answer
    t=submit(paused,key='real-pipeline-memory',text='Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?')
    worker,current=claim(paused);worker.run(current)
    saved=row(paused,t['id'])
    assert saved['status']=='completed' and saved['result']['final']['state']=='answered'
    assert len(paused[0][2].calls)==1
    assert saved['context']['memory_trace']['token_count']>0
    with connect(paused[0][3]) as conn:
        state=dialogue.state(conn,paused[2])
        assert state['data']['last_committed_turn']==str(t['id'])
        assert state['state_version']==1


def test_personal_derived_topic_disappears_on_revocation(memory):
    paused=memory[0];lid=paused[1]['id']
    with connect(paused[0][3]) as conn:consent.give(conn,lid,'personalization',settings()['consent']['version'],utcnow())
    complete(memory,'Nó là gì?',Observation('Chủ đề suy ra từ memory riêng',action='switch',scope='personalization'))
    assert pack(memory,'Nó?').data['active_topic']['title']=='Chủ đề suy ra từ memory riêng'
    with connect(paused[0][3]) as conn:consent.withdraw(conn,lid,'personalization',utcnow())
    p=pack(memory,'Nó?')
    assert 'Chủ đề suy ra từ memory riêng' not in p.router_json()
    assert not p.data['policy']['personalization_allowed']


def test_long_term_preferences_do_not_cross_accounts(memory):
    from app.repo import learners,chat
    paused,m,tok=memory;world=paused[0];version=settings()['consent']['version']
    with connect(world[3]) as conn:
        consent.give(conn,paused[1]['id'],'personalization',version,utcnow())
        other_id=learners.create(conn,'HV-PREFERENCE-OTHER',None,'student','2027-03-15',.9,'Other')
        other=conn.execute('select * from learner where id=%s',(other_id,)).fetchone()
        consent.give(conn,other_id,'service',version,utcnow());consent.give(conn,other_id,'personalization',version,utcnow())
        other_sid=chat.create_session(conn,other['pseudonym_id'],utcnow(),module_id='g1')
    mine=complete(memory,'Tôi thích học bằng sơ đồ.')
    other_memory=((world,other,other_sid),m,tok)
    theirs=complete(other_memory,'Tôi thích học bằng âm thanh.')
    with connect(world[3]) as conn:
        dialogue.remember_preference(conn,paused[1]['id'],paused[2],mine['id'],'Tôi thích học bằng sơ đồ.')
        dialogue.remember_preference(conn,other_id,other_sid,theirs['id'],'Tôi thích học bằng âm thanh.')
    p=pack(memory,'Sở thích của tôi?')
    assert p.data['authorized_learner_preferences']==[{'content':'Tôi thích học bằng sơ đồ.','verification':'user_preference','medical_evidence':False,'source':'conversation_preference'}]
    assert 'âm thanh' not in p.router_json()


def test_cache_restart_rebuild_and_stale_summary_base_cannot_replace_newer(memory):
    paused=memory[0];complete(memory,'Dengue là gì?')
    worker=paused[0][1][0].app.state.worker;cache=worker.coord.r
    pack(memory,'Nó?',cache=cache)
    cache.delete(worker.coord.key('epoch'),worker.coord.key('ready'))
    for key in cache.scan_iter(match=f'dialogue:v1:{paused[1]["id"]}:{paused[2]}:*'):cache.delete(key)
    worker.reconcile()
    assert worker.coord.ready() and pack(memory,'Nó?',cache=cache).data['active_topic']['title']=='Dengue'
    with connect(paused[0][3]) as conn:
        s,_=dialogue.scope(conn,paused[1]['id'],paused[2]);dialogue.request_summary(conn,s,dialogue.catalogue(conn,paused[1]['id'],paused[2]))
    with connect(paused[0][3]) as conn:job=dialogue.claim_summary(conn)
    with connect(paused[0][3]) as conn:
        conn.execute("""insert into conversation_summary(id,session_id,version,base_version,status,covered_turn_ids,provenance,permission_epoch,data)
            values(%s,%s,2,0,'ready',%s,%s,%s,%s)""",(uuid4(),paused[2],job['covered_turn_ids'],Jsonb(job['provenance']),job['permission_epoch'],Jsonb({'entries':[]})))
        assert not dialogue.publish_summary(conn,job,{'entries':[]})
        assert dialogue.latest_summary(conn,paused[2],job['permission_epoch'])['version']==2


def test_preview_reads_memory_when_generation_disabled_without_gateway_or_model(memory,monkeypatch):
    paused=memory[0];complete(memory,'Dengue là gì?')
    c=paused[0][1][0]
    c.app.state.phase_config=replace(c.app.state.phase_config,provider='disabled')
    monkeypatch.setattr(c.app.state.worker,'gateway_factory',lambda:pytest.fail('Reading memory must not construct/invoke a model'))
    response=c.post(f'/v1/chat/sessions/{paused[2]}/context-preview',json={'question':'Nó là gì?'})
    assert response.status_code==200 and response.json()['context']['active_topic']['title']=='Dengue'


def test_new_personalization_grant_does_not_expand_an_already_submitted_turn(memory,monkeypatch):
    paused=memory[0];lid=paused[1]['id']
    t=submit(paused,key='no-permission-expansion',text='Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?')
    assert not t['context']['consent']['grants']['personalization']['granted']
    with connect(paused[0][3]) as conn:consent.give(conn,lid,'personalization',settings()['consent']['version'],utcnow())
    original=dialogue.preferences
    def guarded(conn,learner_id,module_id,epoch,authorization):
        assert not authorization['grants']['personalization']['granted']
        return original(conn,learner_id,module_id,epoch,authorization)
    monkeypatch.setattr(dialogue,'preferences',guarded)
    worker,current=claim(paused);worker.run(current)
    saved=row(paused,t['id'])
    assert saved['status']=='completed' and not saved['context']['memory_trace']['personalization_allowed']


def test_legacy_unlinked_history_has_explicit_failure_not_empty_state(memory):
    from app.repo import chat
    paused=memory[0]
    with connect(paused[0][3]) as conn:
        chat.add_message(conn,paused[2],'assistant','Lịch sử Alpha cũ.',utcnow(),state='answered')
    with pytest.raises(ApiError,match='context_legacy_history_unlinked'):pack(memory,'Câu đầu tiên?')


def test_preference_api_explicit_provenance_live_consent_and_idempotent_source(memory):
    paused=memory[0];c=paused[0][1][0];lid=paused[1]['id']
    t=complete(memory,'Tôi thích học bằng sơ đồ.')
    url=f'/v1/chat/sessions/{paused[2]}/preferences'
    body={'source_turn_id':str(t['id']),'content':'Tôi thích học bằng sơ đồ.'}
    before=len(paused[0][2].calls)
    assert c.post(url,json=body).status_code==403
    with connect(paused[0][3]) as conn:consent.give(conn,lid,'personalization',settings()['consent']['version'],utcnow())
    first=c.post(url,json=body)
    assert first.status_code==200,first.text
    assert c.post(url,json=body).json()==first.json()
    assert c.post(url,json={**body,'content':'Tôi thích học kháng sinh chữa mọi bệnh.'}).status_code==422
    assert c.post(url,json={**body,'source_turn_id':str(uuid4())}).status_code==422
    assert pack(memory,'Sở thích học?').data['authorized_learner_preferences']
    with connect(paused[0][3]) as conn:
        assert conn.execute('select count(*) n from learner_context_memory').fetchone()['n']==1
        consent.withdraw(conn,lid,'personalization',utcnow())
    assert c.post(url,json=body).status_code==403 and not pack(memory,'Sở thích học?').data['authorized_learner_preferences']
    assert len(paused[0][2].calls)==before


def test_long_session_is_reported_when_turns_pile_up_or_history_stops_fitting(memory,monkeypatch):
    def limit(**options):return context_pack.session_limit(pack(memory,'Nó là gì?',**options))
    assert limit() is None
    for _ in range(3):complete(memory,'Dengue là gì?')
    assert limit() is None
    base=context_pack.config()
    monkeypatch.setattr(context_pack,'config',lambda:{**base,'session_notice_turns':4})
    assert limit()=='many_turns'                                      # three past turns and this one
    complete(memory,'Dengue là gì? '+'Câu hỏi chi tiết. '*60)
    assert limit()=='many_turns'
    assert limit(context_window=1024,output_reserve=256)=='history_trimmed'  # past turns no longer fit


@pytest.mark.parametrize('code,history,stored,phrase',[
    ('context_budget_exceeded',[],'context_budget_exceeded','rút gọn'),
    ('router_input_budget_exceeded',[],'context_budget_exceeded','rút gọn'),       # the question alone is too long
    ('router_input_budget_exceeded',['t'],'router_input_budget_exceeded','cuộc trò chuyện mới'),
    ('context_reference_budget_exceeded',['t'],'context_reference_budget_exceeded','cuộc trò chuyện mới')])
def test_over_limit_says_what_the_learner_can_do(memory,monkeypatch,code,history,stored,phrase):
    paused=memory[0];t=submit(paused,key=str(uuid4()),text='Dengue là gì?');worker,current=claim(paused)
    def too_long(turn):
        turn['_memory_source_ids']=history;raise ApiError(422,code,'x')
    monkeypatch.setattr(worker,'plan_route',too_long);worker.run(current)
    error=row(paused,t['id'])['error']
    assert error['code']==stored and phrase in error['message_vi'] and 'thử lại' not in error['message_vi']


def test_session_limit_reaches_the_live_answer_and_the_history(memory,monkeypatch):
    from app.chat import router
    paused=memory[0];monkeypatch.setattr(context_pack,'session_limit',lambda pack:'many_turns')
    monkeypatch.setenv('PHASE_ROUTER_ENABLED','1')
    monkeypatch.setattr(router,'route',lambda *a,**k:router.Decision(None,'answered','Chào bạn!',{'calls':0}))
    saved=complete(memory,'Xin chào')
    assert saved['result']['final']['session_limit']=='many_turns'
    items=paused[0][1][0].get(f'/v1/chat/sessions/{paused[2]}/messages').json()['items']
    assert [i['session_limit'] for i in items]==[None,'many_turns']

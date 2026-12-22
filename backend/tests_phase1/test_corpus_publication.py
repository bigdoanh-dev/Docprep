import copy
from uuid import uuid4
import pytest
from app.content import publication
from app.content.service import canonical, sha
from app.db import connect
from app.repo import content, corpus, embeddings
from app.chat.retrieval import get_passages
from app.errors import ApiError


def package(conn,version='content-test-a'):
    target=conn.execute('select i.id,n.code from core_issue i join competency_node n on n.core_issue_id=i.id order by i.id limit 1').fetchone()
    domain=conn.execute('select id from exam_competency_component order by id limit 1').fetchone()['id']
    cid=str(uuid4());location={'section_path':['Nguồn kiểm thử'],'anchor':'test'}
    text='Nguồn phát hành phục vụ kiểm tra quyền đọc và truy vết.'
    c={'id':cid,'revision':str(uuid4()),'source_chunk_id':'test#c01','text':text,'search_text':text,'kind':'text',
       'location':location,'source_hash':sha(canonical([text,location,'text'])),
       'document':{'title':'Nguồn kiểm thử','external_doc_id':'test','publication_year':None},
       'classification':{'van_de':[{'id':target['id'],'primary':True}],'mien':[{'id':'1.1'}],'content_type':'khác'},
       'mapping':{'version':'test-v1','approved':True,'issues':{str(target['id']):{'runtime_issue_id':target['id'],'competency_code':target['code']}},'domains':{'1.1':domain}},
       'approvals':[{'purpose':p,'decision':'accept','chunk_id':cid} for p in ('classification','content')]}
    m={'schema':'content.release.v1','version':version,'trust':'local_dev','policy':'human-v1','chunks':[c]}
    return {'manifest':m,'manifest_sha256':sha(canonical(m)),'signature':None}


def test_candidate_hidden_then_active_and_durable_citations(world):
    b,chats,_,url=world
    with connect(url) as conn:
        p=package(conn);r=publication.publish(conn,p,'test-publisher')
        assert publication.publish(conn,p,'test-publisher')['reused'] is True
        pid=conn.execute('select passage_id from corpus_release_member where release_id=%s',(r['release_id'],)).fetchone()['passage_id']
        assert content.passage_view(conn,pid) is None
        assert get_passages(conn,[pid])=={}
        assert content.citations_for(conn,[pid])==[]
        assert all(row['id']!=pid for row in embeddings.corpus(conn))
        assert [row['id'] for row in embeddings.corpus(conn,'content-test-a')]==[pid]
        publication.activate(conn,'content-test-a','operator','Verified local snapshot')
        assert corpus.selected(conn)=='content-test-a'
        assert pid in get_passages(conn,[pid])
        from app.chat.compose import evidence_block as _passages_block
        from app.privacy import validate_prompt
        validate_prompt('test',[{'role':'user','content':_passages_block(list(get_passages(conn,[pid]).values()))}])
    assert chats[0].get('/v1/passages/'+pid).status_code==200
    assert b.get('/v1/modules').status_code==200


def test_page_map_sets_page_start_without_touching_approved_location(world):
    _,_,_,url=world
    with connect(url) as conn:
        p=package(conn,'content-test-pages');c=p['manifest']['chunks'][0]
        c['page_map']={'printed_pages':['23','24'],'version':'ngodoc-pages-v1'}
        p['manifest_sha256']=sha(canonical(p['manifest']))
        r=publication.publish(conn,p,'operator')
        row=conn.execute('''select p.page_start from passage p join corpus_release_member m on m.passage_id=p.id
            where m.release_id=%s''',(r['release_id'],)).fetchone()
        assert row['page_start']==23 and 'printed_pages' not in c['location']


def test_pin_activation_rollback_revocation_and_late_worker(world):
    _,_,_,url=world
    with connect(url) as conn:
        a=package(conn,'a');publication.publish(conn,a,'operator');publication.activate(conn,'a','operator','first')
        b=package(conn,'b');publication.publish(conn,b,'operator')
        a_pid=conn.execute('select passage_id from corpus_release_member m join corpus_release r on r.id=m.release_id where r.version=%s',('a',)).fetchone()['passage_id']
        b_pid=conn.execute('select passage_id from corpus_release_member m join corpus_release r on r.id=m.release_id where r.version=%s',('b',)).fetchone()['passage_id']
        with corpus.pinned('a'):
            publication.activate(conn,'b','operator','second')
            assert set(get_passages(conn,[a_pid,b_pid]))=={a_pid}
        assert set(get_passages(conn,[a_pid,b_pid]))=={b_pid}
        publication.activate(conn,'a','operator','rollback')
        assert corpus.selected(conn)=='a'
        publication.activate(conn,'a','operator','withdraw',revoke=True)
        with pytest.raises(ApiError,match='corpus_revoked'):corpus.selected(conn)
        with pytest.raises(ApiError,match='corpus_revoked'):corpus.recheck(conn,'a','scripted')


def test_real_model_and_modified_release_fail_closed(world,monkeypatch):
    _,_,_,url=world
    with connect(url) as conn:
        p=package(conn);publication.publish(conn,p,'operator')
        with pytest.raises(ApiError,match='corpus_not_verified'):corpus.recheck(conn,'content-test-a','ollama')
        bad=copy.deepcopy(p);bad['manifest']['chunks'][0]['text']='modified'
        with pytest.raises(ValueError,match='modified'):publication.publish(conn,bad,'operator')
        with monkeypatch.context() as env:
            env.setenv('APP_ENV','production')
            with pytest.raises(RuntimeError,match='dev/test'):publication.activate(conn,'content-test-a','operator','not allowed')


def test_authored_references_survive_corpus_switch_without_exposing_unpublished_sources(world):
    _,chats,_,url=world
    with connect(url) as conn:
        # Existing lessons/questions point at legacy sources independent of the AI corpus.
        legacy=content.citations_for(conn,['tc-p02'])[0]
        a=package(conn,'references-a');ar=publication.publish(conn,a,'operator')
        publication.activate(conn,'references-a','operator','first source')
        a_pid=conn.execute('select passage_id from corpus_release_member where release_id=%s',(ar['release_id'],)).fetchone()['passage_id']
        b=package(conn,'references-b');br=publication.publish(conn,b,'operator')
        b_pid=conn.execute('select passage_id from corpus_release_member where release_id=%s',(br['release_id'],)).fetchone()['passage_id']
        assert content.citations_for(conn,['tc-p02'])==[legacy]
        assert content.citations_for(conn,[b_pid])==[]
        with corpus.pinned('references-b',index=True):
            corpus.scope(conn)
            assert content.citations_for(conn,[b_pid])==[]
            assert content.passage_source(conn,b_pid) is None
            assert content.passage_view(conn,b_pid) is None
        publication.activate(conn,'references-b','operator','switch active corpus')
        # Retrieval stays scoped to B, while bibliographic metadata may cite ready A.
        assert get_passages(conn,[a_pid])=={}
        refs=content.citations_for(conn,[a_pid,'missing',b_pid,'tc-p02'])
        assert [(r['n'],r['passage_id']) for r in refs]==[(1,a_pid),(3,b_pid),(4,'tc-p02')]
        publication.activate(conn,'references-b','operator','withdraw B',revoke=True)
        assert content.citations_for(conn,[b_pid])==[]
        assert content.citations_for(conn,[a_pid])[0]['passage_id']==a_pid
        assert content.passage_source(conn,a_pid) is not None
        assert content.passage_view(conn,a_pid) is not None
    assert chats[0].get('/v1/passages/'+a_pid).status_code==200
    assert chats[1].get('/v1/passages/'+b_pid).status_code==404


def test_publisher_and_business_cannot_write_outside_their_domains(world):
    _,_,_,url=world
    with connect(url) as conn:
        assert not conn.execute("select has_table_privilege('phase_business','corpus_release','INSERT') allowed").fetchone()['allowed']
        exists=conn.execute("select 1 from pg_roles where rolname='phase_publisher'").fetchone()
        if exists:
            assert not conn.execute("select has_table_privilege('phase_publisher','learner_identity','SELECT') allowed").fetchone()['allowed']
            assert not conn.execute("select has_table_privilege('phase_publisher','item_response','INSERT') allowed").fetchone()['allowed']


def _internal(p,issue_id=58,primary_internal=True,**target):
    c=p['manifest']['chunks'][0];core=c['classification']['van_de'][0]['id']
    c['mapping']['issues'][str(issue_id)]={'runtime_issue_id':None,'competency_code':f'NB-{issue_id}','internal':True,**target}
    c['classification']['van_de']=([{'id':issue_id,'primary':True},{'id':core,'primary':False}] if primary_internal
                                   else [{'id':core,'primary':True},{'id':issue_id,'primary':False}])
    p['manifest_sha256']=sha(canonical(p['manifest']))
    return p


def test_internal_issue_publishes_on_nb_code_without_touching_core_topics(world):
    _,_,_,url=world
    with connect(url) as conn:
        assert conn.execute("select count(*) n from competency_node where parent_code='NB' and core_issue_id is null").fetchone()['n']==10
        assert not any(t['code'].startswith('NB') for t in content.topics(conn))
        r=publication.publish(conn,_internal(package(conn,'content-test-internal')),'operator')
        code=conn.execute('''select p.competency_code from passage p join corpus_release_member m on m.passage_id=p.id
            where m.release_id=%s''',(r['release_id'],)).fetchone()['competency_code']
        assert code=='NB-58'
        # A secondary internal issue keeps the core primary code.
        r=publication.publish(conn,_internal(package(conn,'content-test-internal-2'),primary_internal=False),'operator')
        code=conn.execute('''select p.competency_code from passage p join corpus_release_member m on m.passage_id=p.id
            where m.release_id=%s''',(r['release_id'],)).fetchone()['competency_code']
        assert code.startswith('CI-')


@pytest.mark.parametrize('bad',[{'competency_code':'NB-99'},{'competency_code':'CI-01'},{'runtime_issue_id':1}])
def test_internal_issue_target_must_be_an_nb_node(world,bad):
    _,_,_,url=world
    with connect(url) as conn:
        with pytest.raises(ValueError,match='Issue mapping missing'):
            publication.publish(conn,_internal(package(conn,'content-test-internal-bad'),**bad),'operator')

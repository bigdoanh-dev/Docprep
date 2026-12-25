"""Authenticated Memory controls. No model, corpus approval or learner assessment."""
import hashlib
import json
from uuid import uuid4,uuid5,NAMESPACE_URL
from psycopg.types.json import Jsonb
from app.errors import ApiError
from app.privacy import clean
from app.repo import consent,turns
from app.chat.reference_resolver import norm

MAX_ITEMS=100
VERSION='explicit-memory-v1'


def source_predicate(turn='t',session='s'):
    # Callers supply source-code aliases, never request strings.
    assert turn in ('t',) and session in ('s',)
    return f"""not exists(select 1 from learner_memory_suppression f
      where f.learner_id={turn}.learner_id and (f.all_modules or f.module_id is not distinct from {session}.module_id)
      and ((f.scope='source' and f.source_turn_id={turn}.id)
        or (f.scope='all' and {turn}.seq<=f.cutoff_seq)))"""


def visible_ids(conn,learner_id,ids):
    if not ids:return set()
    return {str(r['id']) for r in conn.execute(f"""select t.id from ai_turn t join chat_session s on s.id=t.session_id
      where t.learner_id=%s and t.id=any(%s::uuid[]) and {source_predicate()}""",(learner_id,list(map(str,ids))))}


def key_allowed(conn,lid,module,key):
    return not conn.execute("""select 1 from learner_memory_suppression where learner_id=%s and scope='key'
        and (all_modules or module_id is not distinct from %s) and memory_key=%s limit 1""",(lid,module,key)).fetchone()


def revision(conn,lid):
    row=conn.execute('select memory_revision from learner where id=%s',(lid,)).fetchone()
    if not row:raise ApiError(404,'learner_not_found','Không tìm thấy tài khoản.')
    return row['memory_revision']


def _owner(conn,lid,*,personal=False):
    conn.execute("set local lock_timeout='3s'");conn.execute("set local statement_timeout='5s'")
    turns.lock_learner(conn,lid)
    row=conn.execute('select * from learner where id=%s and active',(lid,)).fetchone()
    if not row:raise ApiError(404,'learner_not_found','Không tìm thấy tài khoản.')
    auth=consent.snapshot(conn,lid) if personal else None
    if personal and not auth['grants']['personalization']['granted']:
        raise ApiError(403,'personalization_required','Cần bật cá nhân hóa để ghi nhớ hoặc xem bộ nhớ.')
    return row,auth


def _begin(conn,lid,key,action,payload,*,personal=False):
    owner,auth=_owner(conn,lid,personal=personal)
    if not isinstance(key,str) or not key.strip() or len(key)>128:
        raise ApiError(422,'request_identity_required','Cần Idempotency-Key hợp lệ cho thao tác bộ nhớ.')
    digest=hashlib.sha256(json.dumps([action,payload],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    old=conn.execute('select * from learner_memory_operation where learner_id=%s and request_key=%s',(lid,key)).fetchone()
    if old:
        if old['payload_hash']!=digest:raise ApiError(409,'idempotency_conflict','Khóa này đã dùng cho thao tác khác.')
        # Only metadata is replayed; forgotten content never lives in this ledger.
        return owner,auth,old,True
    if conn.execute("select count(*) n from learner_memory_operation where learner_id=%s and created_at>clock_timestamp()-interval '60 seconds'",(lid,)).fetchone()['n']>=20:
        raise ApiError(429,'memory_rate_limited','Bạn thao tác bộ nhớ quá nhanh. Hãy đợi một lát.')
    op={'id':uuid4(),'payload_hash':digest,'request_key':key,'action':action}
    return owner,auth,op,False


def _finish(conn,lid,op,changed,**result):
    if changed:
        conn.execute('update learner set memory_revision=memory_revision+1 where id=%s',(lid,))
        # Derived state/summary must be rebuilt against current forget barriers.
        conn.execute('delete from dialogue_state where session_id in (select s.id from chat_session s join learner l on l.pseudonym_id=s.learner_pid where l.id=%s)',(lid,))
        conn.execute("update conversation_summary set status='invalid',data='{}',lease_token=null,lease_until=null where session_id in (select s.id from chat_session s join learner l on l.pseudonym_id=s.learner_pid where l.id=%s)",(lid,))
    result={'operation_id':str(op['id']),'changed':bool(changed),'revision':revision(conn,lid),**result}
    conn.execute('insert into learner_memory_operation(id,learner_id,request_key,payload_hash,action,result) values(%s,%s,%s,%s,%s,%s)',
        (op['id'],lid,op['request_key'],op['payload_hash'],op['action'],Jsonb(result)))
    return result


def view(row):
    p=row['provenance']
    return {'id':str(row['id']),'content':row['content'],'kind':row['kind'],'module_id':row['module_id'],
        'version':p.get('version',1),'source_turn_id':str(row['source_turn_id']) if row['source_turn_id'] else None,
        'source_operation_id':p.get('source_operation_id'),'created_at':row['created_at'].isoformat(),
        'verification':p.get('verification','learner_statement'),'medical_evidence':False}


def list_memory(conn,lid,*,limit=50,before=None):
    owner,auth=_owner(conn,lid,personal=True)
    if not 1<=limit<=MAX_ITEMS:raise ApiError(422,'memory_limit_invalid','Giới hạn bộ nhớ không hợp lệ.')
    if before is not None and (not isinstance(before,int) or before<0 or before>4096):raise ApiError(422,'memory_cursor_invalid','Mốc phân trang không hợp lệ.')
    # A stable bounded offset is sufficient for control UI; writes cause a refresh from zero.
    offset=before or 0
    rows=conn.execute("""select * from learner_context_memory where learner_id=%s and active
        and permission_epoch=%s and provenance->>'consent_record_id'=%s
        order by created_at desc,id desc limit %s offset %s""",
        (lid,owner['context_epoch'],str(auth['grants']['personalization']['record_id']),limit+1,offset)).fetchall()
    return {'items':[view(r) for r in rows[:limit]],'next_cursor':str(offset+limit) if len(rows)>limit else None,'revision':owner['memory_revision']}


def notes(conn,lid,module,epoch,auth):
    if not auth['grants']['personalization']['granted']:return []
    return conn.execute("""select * from learner_context_memory where learner_id=%s and active
        and permission_epoch=%s and (module_id is null or module_id=%s)
        and kind<>'learning_preference' and provenance->>'type'='explicit_note' and provenance->>'consent_record_id'=%s
        order by created_at desc,id desc limit 8""",(lid,epoch,module,str(auth['grants']['personalization']['record_id']))).fetchall()


def remember(conn,lid,key,content,module=None):
    content=clean(content).strip()
    if not content or len(content)>1200:raise ApiError(422,'memory_content_invalid','Nội dung ghi nhớ phải có từ 1 đến 1.200 ký tự.')
    owner,auth,op,replayed=_begin(conn,lid,key,'remember',{'content':content,'module_id':module},personal=True)
    if replayed:
        if not conn.execute('select id from learner_context_memory where id=%s and learner_id=%s',(op['result']['memory_id'],lid)).fetchone():
            raise ApiError(409,'memory_operation_superseded','Mục này đã được quên; yêu cầu cũ không được khôi phục.')
        return op['result']
    if module is not None and not conn.execute('select id from module where id=%s',(module,)).fetchone():
        raise ApiError(404,'module_not_found','Không tìm thấy học phần.')
    mk='explicit:'+hashlib.sha256(norm(content).encode()).hexdigest()
    ident=uuid5(NAMESPACE_URL,f'explicit:{lid}:{module}:{owner["context_epoch"]}:{mk}:{op["id"]}')
    old=conn.execute("""select id from learner_context_memory where learner_id=%s
        and module_id is not distinct from %s and permission_epoch=%s and active
        and provenance->>'type'='explicit_note' and provenance->>'memory_key'=%s""",
        (lid,module,owner['context_epoch'],mk)).fetchone()
    if old:return _finish(conn,lid,op,False,memory_id=str(old['id']))
    from app.repo.long_term import STYLE
    from app.chat.memory_teaching import hint
    kind='learning_preference' if STYLE.search(content) or hint(content) else 'learner_statement'
    provenance={'type':'explicit_note','method':VERSION,'source':'authenticated_user_request','source_operation_id':str(op['id']),
        'scope':'personalization','verification':'user_preference' if kind=='learning_preference' else 'learner_statement',
        'medical_evidence':False,'version':1,'consent_record_id':str(auth['grants']['personalization']['record_id']),
        'module_id':module,'memory_key':mk}
    # Explicit new intent may re-remember content; old source tombstones remain permanent.
    conn.execute("delete from learner_memory_suppression where learner_id=%s and scope='key' and module_id is not distinct from %s and memory_key=%s",(lid,module,mk))
    conn.execute('''insert into learner_context_memory(id,learner_id,module_id,kind,content,provenance,permission_epoch,source_turn_id)
        values(%s,%s,%s,%s,%s,%s,%s,null)''',(ident,lid,module,kind,content,Jsonb(provenance),owner['context_epoch']))
    return _finish(conn,lid,op,True,memory_id=str(ident))


def _suppress(conn,lid,module,scope,*,source=None,memory_key=None,all_modules=False):
    ident=uuid5(NAMESPACE_URL,f'forget:{lid}:{module}:{all_modules}:{scope}:{source or memory_key or "all"}')
    cutoff=conn.execute('select coalesce(max(seq),0) n from ai_turn where learner_id=%s',(lid,)).fetchone()['n'] if scope=='all' else None
    conn.execute('''insert into learner_memory_suppression(id,learner_id,module_id,all_modules,scope,source_turn_id,memory_key,cutoff_seq)
        values(%s,%s,%s,%s,%s,%s,%s,%s) on conflict(id) do update set created_at=clock_timestamp(),cutoff_seq=excluded.cutoff_seq''',
        (ident,lid,module,all_modules,scope,source,memory_key,cutoff))


def _dependent_sources(conn,lid,module,roots,note_ids=()):
    if not roots and not note_ids:return set()
    all_modules=bool(note_ids and module is None)
    rows=conn.execute('''select t.id,t.seq,t.created_at,t.result,t.context from ai_turn t join chat_session s on s.id=t.session_id
        join learner l on l.pseudonym_id=s.learner_pid and l.id=t.learner_id
        where t.learner_id=%s and (%s or s.module_id is not distinct from %s) and t.kind='chat'
        order by t.seq limit 4097''',(lid,all_modules,module)).fetchall()
    if len(rows)>4096:raise ApiError(409,'memory_forget_scope_too_large','Phạm vi lịch sử cần xử lý riêng; chưa thay đổi bộ nhớ.')
    if not set(roots)<={str(r['id']) for r in rows}:raise ApiError(409,'memory_provenance_invalid','Nguồn bộ nhớ không thuộc phạm vi được phép.')
    selected=set(roots)
    selected.update(str(r['id']) for r in rows if set((r['result'] or {}).get('_memory_note_ids',[])) & set(note_ids))
    cutoff=min((r['seq'] for r in rows if str(r['id']) in selected),default=None)
    for r in rows:
        result=r['result'] or {};refs=set(result.get('_memory_source_turn_ids') or [])
        refs.update((result.get('_route_plan') or {}).get('referenced_turn_ids',[]))
        backend=(r['context'].get('router_trace') or {}).get('backend_path')
        # Old literal listings lacked explicit dependency IDs. Conservatively exclude
        # derived listings after the forgotten source, retaining standalone new topics.
        legacy_list=cutoff is not None and r['seq']>=cutoff and backend in ('cross_session_user_history','fast_history')
        if refs & selected or legacy_list:selected.add(str(r['id']))
    return selected


def _keys(row):
    from app.repo.long_term import STYLE
    p=row['provenance'];v=norm(row['content']);keys={p.get('memory_key'),'explicit:'+hashlib.sha256(v.encode()).hexdigest()}
    if p.get('type')=='discussion':keys.add('discussion:'+hashlib.sha256(v.encode()).hexdigest())
    match=STYLE.search(row['content'])
    if match:keys.add('preference:'+hashlib.sha256(norm(match.group(1)).replace('học bằng sơ đồ','học theo sơ đồ').encode()).hexdigest())
    return keys-{None}


def forget(conn,lid,key,*,memory_id=None,query=None,all_memories=False):
    supplied=sum((memory_id is not None,query is not None,bool(all_memories)))
    if supplied!=1:raise ApiError(422,'memory_target_required','Chọn một mục, nội dung hoặc tất cả bộ nhớ.')
    owner,auth,op,replayed=_begin(conn,lid,key,'forget',{'memory_id':str(memory_id) if memory_id else None,'query':query,'all_memories':all_memories})
    if replayed:return op['result']
    if all_memories:
        _suppress(conn,lid,None,'all',all_modules=True)
        count=conn.execute('delete from learner_context_memory where learner_id=%s returning id',(lid,)).fetchall()
        # Legacy derivatives must not survive a user-requested full forget either.
        from app.chat.lifecycle import _erase_legacy_memory
        _erase_legacy_memory(conn,lid)
        return _finish(conn,lid,op,True,forgotten_count=len(count))
    if memory_id:
        rows=conn.execute('select * from learner_context_memory where id=%s and learner_id=%s for update',(memory_id,lid)).fetchall()
        if not rows:raise ApiError(404,'memory_not_found','Không tìm thấy mục bộ nhớ thuộc tài khoản này.')
    else:
        if not query or not query.strip() or len(query)>1200:raise ApiError(422,'memory_target_required','Nêu rõ nội dung muốn quên.')
        auth=consent.snapshot(conn,lid)
        if not auth['grants']['personalization']['granted']:raise ApiError(403,'personalization_required','Cá nhân hóa đang tắt; có thể chọn quên toàn bộ.')
        # Prefer an exact normalized match; never pick a fuzzy winner for deletion.
        rows=conn.execute("""select * from learner_context_memory where learner_id=%s and active and permission_epoch=%s
            and strpos(lower(content),lower(%s))>0 order by created_at desc limit 21 for update""",(lid,owner['context_epoch'],query.strip())).fetchall()
        exact=[r for r in rows if norm(r['content'])==norm(query)]
        rows=exact or rows
        if not rows:raise ApiError(404,'memory_not_found','Không tìm thấy mục bộ nhớ phù hợp.')
        if len(rows)!=1:raise ApiError(409,'memory_ambiguous','Có nhiều mục phù hợp. Hãy mở Profile → Bộ nhớ và chọn đúng mục cần quên.')
    target=rows[0];module=target['module_id'];roots={str(target['source_turn_id'])} if target['source_turn_id'] else set()
    roots.update(s['turn_id'] for s in target['provenance'].get('sources',[]))
    note_ids=[str(target['id'])] if target['provenance'].get('type')=='explicit_note' else []
    sources=_dependent_sources(conn,lid,module,roots,note_ids)
    for source in sources:_suppress(conn,lid,module,'source',source=source,all_modules=bool(note_ids and module is None))
    for mk in _keys(target):_suppress(conn,lid,module,'key',memory_key=mk)
    removed=conn.execute('''delete from learner_context_memory m where learner_id=%s and
        (id=%s or source_turn_id=any(%s::uuid[]) or exists(select 1 from jsonb_array_elements(coalesce(m.provenance->'sources','[]')) v
            where v->>'turn_id'=any(%s::text[])) or (module_id is not distinct from %s and
            regexp_replace(lower(normalize(content,NFC)),'\\s+',' ','g')=%s)) returning id''',
        (lid,target['id'],list(sources),list(sources),module,norm(target['content']))).fetchall()
    return _finish(conn,lid,op,True,forgotten_count=len(removed))

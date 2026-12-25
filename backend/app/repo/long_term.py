"""Incremental, consented conversation index. Never a source of medical evidence.

Uses the existing learner_context_memory table; no profile/assessment mutation.
Learner advisory mutex serializes writes with consent withdrawal. Jobs only read
their committed source turn, never overwrite DialogueState or resummarize history.
"""
import hashlib
import re
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from uuid import uuid5, NAMESPACE_URL
from psycopg.types.json import Jsonb
from app.errors import ApiError
from app.privacy import clean
from app.repo import dialogue, consent
from app.chat.reference_resolver import norm, correction, named
from app.text import unaccent

VERSION = 'conversation-incremental-v1'
STYLE = re.compile(r'^(?:(?:đính chính|ý tôi là)\s*[: ,]+)?(?:tôi thích|mình thích|tôi muốn học|ưu tiên học|sở thích học)\s+'
                   r'(câu trả lời ngắn|giải thích chi tiết|ví dụ minh họa|gạch đầu dòng|học theo sơ đồ|học bằng sơ đồ|học bằng âm thanh)[.!]?$', re.I)
CROSS = re.compile(r'hôm qua|hôm kia|cuộc (?:hội thoại|trò chuyện) (?:trước|cũ)|'
                   r'phiên (?:trước|cũ)|các (?:cuộc hội thoại|phiên)|xuyên (?:phiên|session)|'
                   r'(?:tổng hợp|liệt kê|nhắc lại|giải thích tiếp).*(?:chủ đề|câu hỏi).*đã (?:hỏi|trao đổi|thảo luận)', re.I)


def requested(question):
    # Time is a filter only after a conversation-retrieval intent is present.
    q=unaccent(norm(question))
    return bool(re.search(unaccent(CROSS.pattern),q,re.I) and (
        re.search(r'\b(?:toi|minh|em)\s+(?:da\s+)?(?:hoi|trao doi|thao luan)',q)
        or re.match(r'^(?:hay\s+)?(?:nhac lai|tong hop|liet ke|giai thich tiep|tiep tuc|quay lai)\b',q)
        and re.search(r'(?:cau hoi|chu de|cuoc hoi thoai|cuoc tro chuyen|phien|session)',q)))


def _query(question, glossary):
    """Reuse approved glossary equivalences; never infer new medical synonyms."""
    from app.chat.normalise import normalise
    from app.chat.conversation_request import clauses
    subject,_=clauses(question)
    stop=set(unaccent('giải thích tiếp tục thêm bệnh tôi mình em đã hỏi về hôm qua kia quay lại chủ đề ở cuộc hội thoại trò chuyện trước cũ phiên session nội dung trao đổi thảo luận đó phần hãy bạn giúp với muốn tìm hiểu là gì như thế nào').split())
    parsed=normalise(subject,[g for g in glossary if not g.get('ambiguous')])
    loose={unaccent(w) for w in parsed.loose if unaccent(w) not in stop and len(w)>1}
    concepts=[list(dict.fromkeys(unaccent(norm(form)) for form in group)) for group in parsed.concepts]
    return loose,concepts


def _match(row, terms, concepts):
    p=row['provenance'];obs=row.get('observation') or {}
    text=unaccent(norm(' '.join([row['content'],p.get('topic') or '',p.get('replacement') or '',*obs.get('aliases',[])])))
    words=set(re.findall(r'\w+',text))
    phrase=lambda form:bool(re.search(r'(?<!\w)'+re.escape(form)+r'(?!\w)',text))
    # All content obligations must match. A common word or one half of a
    # two-topic request must not silently resolve to the most recent topic.
    return terms<=words and all(any(phrase(form) for form in group) for group in concepts)


def _upsert(conn, session, learner_id, turn, key, content, payload, kind='learner_statement'):
    from app.repo import memory_control
    if (str(turn['id']) not in memory_control.visible_ids(conn,learner_id,[turn['id']])
            or not memory_control.key_allowed(conn,learner_id,session['module_id'],key)):
        raise ApiError(409,'memory_forgotten','Nguồn đã được quên; không ghi lại từ job cũ.')
    ident = uuid5(NAMESPACE_URL, f'ltm:{learner_id}:{session["module_id"]}:{session["context_epoch"]}:{key}')
    old = conn.execute('select * from learner_context_memory where id=%s for update', (ident,)).fetchone()
    source = {'turn_id': str(turn['id']), 'session_id': session['id'], 'at': turn['asked_at'].isoformat()}
    previous = old['provenance'] if old else {}
    if source['turn_id'] in [s['turn_id'] for s in previous.get('sources', [])]:
        return ident
    # Late delivery may add provenance, but cannot replace a newer correction/value.
    sources = sorted(previous.get('sources', []) + [source], key=lambda s: (s['at'], s['turn_id']))[-8:]
    newest = sources[-1]['turn_id'] == source['turn_id']
    if newest and kind=='learning_preference':previous={k:v for k,v in previous.items() if k!='superseded_by'}
    provenance = {**previous, **(payload if newest else {}), 'method': VERSION, 'scope': 'personalization',
                  'medical_evidence': False, 'verification': 'learner_statement' if kind!='learning_preference' else 'user_preference',
                  'version': previous.get('version', 0)+1, 'sources': sources,
                  'consent_record_id': turn['context']['consent']['grants']['personalization']['record_id'],
                  'module_id': session['module_id'],'memory_key':key}
    conn.execute('''insert into learner_context_memory
        (id,learner_id,module_id,kind,content,provenance,permission_epoch,source_turn_id)
        values(%s,%s,%s,%s,%s,%s,%s,%s) on conflict(id) do update
        set content=excluded.content,provenance=excluded.provenance,source_turn_id=excluded.source_turn_id,
            active=case when %s then true else learner_context_memory.active end''',
        (ident,learner_id,session['module_id'],kind,content if newest or not old else old['content'],
         Jsonb(provenance),session['context_epoch'],turn['id'] if newest or not old else old['source_turn_id'],newest))
    return ident


def save_preference(conn, session, learner_id, turn, content):
    """Only called after dialogue.remember_preference validates literal user provenance."""
    match=STYLE.search(content.strip())
    if not match:
        # Existing explicitly confirmed free-form preferences retain their own key.
        value=content
    else:value=re.sub(r'^(?:đính chính|ý tôi là)\s*[: ,]+','',match.group(0),flags=re.I).strip()
    changed=bool(correction(content))
    canonical=norm(match.group(1)).replace('học bằng sơ đồ','học theo sơ đồ') if match else norm(value)
    key='preference:'+hashlib.sha256(canonical.encode()).hexdigest()
    ident=_upsert(conn,session,learner_id,turn,key,value,
                  {'type':'learning_preference','preference_slot':'explanation_style' if match else 'explicit'},'learning_preference')
    if changed:
        # Explicit correction replaces the style slot, preserving superseded records.
        conn.execute('''update learner_context_memory set active=false,
            provenance=provenance || %s where learner_id=%s and permission_epoch=%s
            and module_id is not distinct from %s and kind='learning_preference' and active and id<>%s
            and provenance->>'preference_slot'='explanation_style'
            and coalesce((provenance->'sources'->-1->>'at')::timestamptz,created_at)<=%s''',
            (Jsonb({'superseded_by':str(ident)}),learner_id,session['context_epoch'],session['module_id'],ident,turn['asked_at']))
    # A late older preference must not resurrect a choice replaced by a correction.
    newer=conn.execute('''select id from learner_context_memory where learner_id=%s
        and permission_epoch=%s and module_id is not distinct from %s and active
        and provenance->>'type'='learning_preference' and provenance->>'correction'='true'
        and (provenance->'sources'->-1->>'at')::timestamptz>%s limit 1''',
        (learner_id,session['context_epoch'],session['module_id'],turn['asked_at'])).fetchone()
    if changed:conn.execute("update learner_context_memory set provenance=provenance || '{\"correction\":true}'::jsonb where id=%s",(ident,))
    if newer:conn.execute('update learner_context_memory set active=false where id=%s',(ident,))
    return ident


def capture(conn, learner_id, session_id, turn_id):
    session,auth=dialogue.scope(conn,learner_id,session_id)
    if not auth['grants']['personalization']['granted']:
        raise ApiError(403,'personalization_required','Memory liên phiên cần quyền cá nhân hóa hiện hành.')
    found=dialogue.original(conn,learner_id,session_id,[str(turn_id)])
    if not found:raise ApiError(404,'memory_source_missing','Không tìm thấy lượt nguồn đã commit.')
    turn=found[0]
    if turn['context']['module_id']!=session['module_id']:
        raise ApiError(409,'memory_scope_changed','Học phần của nguồn hội thoại đã thay đổi.')
    consent.recheck(conn,learner_id,turn['context']['consent'])
    if not turn['context']['consent']['grants']['personalization']['granted']:
        raise ApiError(403,'memory_source_unconsented','Lượt nguồn không cho phép Memory liên phiên.')
    q=turn['question'].strip()
    if STYLE.search(q):
        return dialogue.remember_preference(conn,learner_id,session_id,turn_id,q,session['module_id'])
    if requested(q):return None  # Do not recursively remember an index of memories.
    obs=turn.get('observation') or {}
    # Topics are conversational labels; generated claims/entities are never user facts.
    topics=named(q)
    title=(topics[0] if topics else obs.get('topic'))
    correction_scope=correction(q) if obs.get('action')=='correct' else None
    payload={'type':'discussion','topic':clean(title) if title else None,
             'question':clean(q)[:1200], 'question_truncated':len(q)>1200,
             'terminal_state':turn['state'], 'unfulfilled':turn['state'] in ('needs_clarification','insufficient_evidence'),
             'correction':correction_scope, 'topic_origin':'user_text' if topics else 'conversation_annotation'}
    key='discussion:'+hashlib.sha256(norm(q).encode()).hexdigest()
    ident=_upsert(conn,session,learner_id,turn,key,clean(q)[:1200],payload)
    if correction_scope and correction_scope['rejected']:
        # Mark only exact explicit subject replacements, not all discussions of a disease.
        conn.execute('''update learner_context_memory set provenance=provenance || %s
            where learner_id=%s and permission_epoch=%s and module_id is not distinct from %s
            and active and provenance->>'type'='discussion' and lower(provenance->>'topic')=lower(%s)
            and id<>%s and (provenance->'sources'->-1->>'at')::timestamptz<=%s''',
            (Jsonb({'corrected_by':str(ident),'replacement':correction_scope['replacement']}),learner_id,
             session['context_epoch'],session['module_id'],correction_scope['rejected'],ident,turn['asked_at']))
    return ident


def originals(conn, learner_id, session_id, ids):
    """Additional cross-session references must be indexed, current, same owner/module."""
    local=dialogue.original(conn,learner_id,session_id,ids)
    missing=set(map(str,ids))-{str(r['id']) for r in local}
    if not missing:return local
    session,auth=dialogue.scope(conn,learner_id,session_id)
    if not auth['grants']['personalization']['granted']:return local
    permitted=conn.execute('''select distinct t.id,t.session_id from learner_context_memory m
        join ai_turn t on (t.id=m.source_turn_id or exists(
            select 1 from jsonb_array_elements(coalesce(m.provenance->'sources','[]'::jsonb)) source
            where source->>'turn_id'=t.id::text))
        join chat_session s on s.id=t.session_id
        join learner l on l.pseudonym_id=s.learner_pid
        where m.learner_id=%s and l.id=m.learner_id and t.learner_id=l.id and m.active
        and m.permission_epoch=%s and m.module_id is not distinct from %s
        and s.module_id is not distinct from %s and m.provenance->>'method'=%s
        and t.context->>'module_id' is not distinct from s.module_id
        and m.provenance->>'consent_record_id'=%s and t.status='completed'
        and t.context->'consent'->'grants'->'personalization'->>'record_id'=%s
        and t.id=any(%s::uuid[])''',
        (learner_id,session['context_epoch'],session['module_id'],session['module_id'],VERSION,
         str(auth['grants']['personalization']['record_id']),str(auth['grants']['personalization']['record_id']),list(missing))).fetchall()
    # Bounded by the caller's <=8 references; source ownership is rechecked by original().
    for row in permitted:local+=dialogue.original(conn,learner_id,row['session_id'],[str(row['id'])])
    return local


def search(conn, learner_id, session, auth, question, *, now=None):
    if not requested(question):return None,[]
    result={'status':'not_found','medical_evidence':False,'sources':[], 'topics':[]}
    if not auth['grants']['personalization']['granted']:
        return {**result,'status':'consent_required'},[]
    now=(now or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))).astimezone(ZoneInfo('Asia/Ho_Chi_Minh'))
    plain=unaccent(norm(question))
    days=2 if 'hom kia' in plain else 1 if 'hom qua' in plain else None
    start=datetime.combine((now-timedelta(days=days)).date(),time.min,now.tzinfo) if days else None
    end=start+timedelta(days=1) if start else None
    listing=bool(re.search(r'(?:tong hop|liet ke|nhac lai).*(?:chu de|cau hoi)',plain))
    previous=bool(re.search(r'(?:cuoc (?:hoi thoai|tro chuyen)|phien) truoc',plain))
    from app.chat.conversation_request import clauses
    from app.repo.content import glossary
    terms,concepts=_query(question,glossary(conn))
    from app.repo.memory_control import source_predicate
    # Existing scope index, strict module isolation, bounded conversation index.
    rows=conn.execute(f'''select m.*,t.id source_turn_id,t.session_id,t.created_at asked_at,t.seq,
        t.result->'_context_observation' observation from learner_context_memory m
        cross join lateral jsonb_array_elements(coalesce(m.provenance->'sources','[]'::jsonb)) source
        join ai_turn t on t.id::text=source->>'turn_id' join chat_session s on s.id=t.session_id
        join learner l on l.pseudonym_id=s.learner_pid
        where m.learner_id=%s and l.id=m.learner_id and t.learner_id=l.id and m.active
        and m.permission_epoch=%s and m.module_id is not distinct from %s
        and s.module_id is not distinct from %s and s.id<>%s and t.status='completed'
        and t.context->>'module_id' is not distinct from s.module_id
        and m.provenance->>'method'=%s and m.provenance->>'type'='discussion'
        and m.provenance->>'consent_record_id'=%s
        and t.context->'consent'->'grants'->'personalization'->>'record_id'=%s
        and {source_predicate()}
        and (%s::timestamptz is null or t.created_at>=%s) and (%s::timestamptz is null or t.created_at<%s)
        order by t.created_at desc,t.id desc limit 4097''',
        (learner_id,session['context_epoch'],session['module_id'],session['module_id'],session['id'],VERSION,
         str(auth['grants']['personalization']['record_id']),str(auth['grants']['personalization']['record_id']),start,start,end,end)).fetchall()
    result['index_limit_reached']=len(rows)>4096
    rows=rows[:4096]
    if previous and rows:
        latest=rows[0]['session_id'];rows=[r for r in rows if r['session_id']==latest]
    from app.chat.reference_resolver import ordinal_request
    position=ordinal_request(question)
    exact_previous=bool(previous and position and position[0]=='turn')
    if exact_previous and rows:
        # Ordinals belong to the original committed session, never the bounded
        # Memory result set or the receiving session's T aliases.
        catalogue=dialogue.catalogue(conn,learner_id,rows[0]['session_id'])
        n=position[1]
        target=next((r for i,r in enumerate(catalogue,1) if r.get('session_ordinal',i)==n),None)
        wanted=str(target['id']) if target else None
        rows=[r for r in rows if str(r['source_turn_id'])==wanted]
        listing=False;terms=set()
    if not listing and not exact_previous and (terms or concepts):
        # "Tiếp tục … về X ở phiên trước: <câu hỏi mới>": the new question may use words the old turn never had.
        head=question.partition(':')[0]
        framed=_query(head,glossary(conn)) if head!=question and requested(head) else (set(),[])
        rows=[r for r in rows if _match(r,terms,concepts)] or [r for r in rows if any(framed) and _match(r,*framed)]
    result['index_limit_reached']=result['index_limit_reached'] or len(rows)>256
    rows=rows[:256]
    result['match_method']='approved_glossary_and_normalized_terms'
    if not rows:return {**result,'status':'ambiguous' if result['index_limit_reached'] else 'not_found'},[]
    # Explicit correction remains context, never silently present rejected subject as current.
    topics={norm(r['provenance'].get('replacement') or r['provenance'].get('topic') or r['content']) for r in rows}
    result['topics']=list(dict.fromkeys(r['provenance'].get('replacement') or r['provenance'].get('topic') or r['content'][:120] for r in rows))[:8]
    if result['index_limit_reached'] or (len(topics)>1 and not listing):
        return {**result,'status':'ambiguous'},[]
    chosen=rows[:8] if listing else rows[:1]
    sources=originals(conn,learner_id,session['id'],[str(r['source_turn_id']) for r in chosen])
    by={str(r['id']):r for r in sources}
    chosen=[r for r in chosen if str(r['source_turn_id']) in by]
    if not chosen:return result,[]
    result.update(status='list' if listing else 'resolved',selection_truncated=len(rows)>len(chosen))
    if exact_previous:result['resolved_ordinal']=True
    if not listing:
        # Conversation conditions constrain the request, never prove a medical claim.
        result['inherited_conditions']=clauses(by[str(chosen[0]['source_turn_id'])]['question'])[1]
    metas=[]
    for r in chosen:
        tid=str(r['source_turn_id']);p=r['provenance']
        metas.append({'id':r['source_turn_id'],'seq':r['seq'],'session_id':r['session_id'],
                      'question':by[tid]['question'],'observation':r['observation'],
                      'memory_provenance':{'memory_id':str(r['id']),'version':p['version'],
                          'source_session_id':r['session_id'],'source_turn_id':tid,'at':r['asked_at'].isoformat(),
                          'module_id':r['module_id'],'permission_epoch':r['permission_epoch'],
                          'correction':p.get('correction'),'corrected_by':p.get('corrected_by'),
                          'medical_evidence':False}})
    return result,metas

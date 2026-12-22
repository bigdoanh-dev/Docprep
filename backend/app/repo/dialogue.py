"""Owned, committed conversation sources. PostgreSQL is the only recovery authority."""
from datetime import datetime, timezone
from uuid import uuid4,uuid5,NAMESPACE_URL
import psycopg
from psycopg.types.json import Jsonb
from app.errors import ApiError
from app.repo import consent, turns


def scope(conn, learner_id, session_id):
    turns.lock_learner(conn, learner_id)
    row = conn.execute('''select s.*,l.context_epoch,l.active from chat_session s
        join learner l on l.pseudonym_id=s.learner_pid where s.id=%s and l.id=%s and s.kind='chat' ''', (session_id,learner_id)).fetchone()
    if not row or not row['active']:
        raise ApiError(404,'session_not_found','Không tìm thấy phiên thuộc tài khoản này.')
    authorization = consent.snapshot(conn,learner_id)
    return row, authorization


def catalogue(conn, learner_id, session_id, *, before_seq=None, limit=4096):
    unscoped=conn.execute("""select 1 from ai_turn t join chat_session s on s.id=t.session_id
        join learner l on l.pseudonym_id=s.learner_pid where t.session_id=%s and l.id=%s
        and t.kind='chat' and t.status='completed'
        and coalesce(t.context->>'schema','')<>'turn.context.v1' limit 1""",
        (session_id,learner_id)).fetchone()
    if unscoped:
        raise ApiError(409,'context_legacy_history_unlinked',
                       'Lịch sử cũ chưa có provenance quyền hợp lệ; cần đối soát trước khi dùng Memory.')
    legacy=conn.execute("""select 1 from chat_message m join chat_session s on s.id=m.session_id
        join learner l on l.pseudonym_id=s.learner_pid where m.session_id=%s and l.id=%s
        and m.role='assistant' and m.ai_turn_id is null limit 1""",(session_id,learner_id)).fetchone()
    if legacy:
        raise ApiError(409,'context_legacy_history_unlinked','Lịch sử Alpha chưa có liên kết turn; cần đối soát, không coi là phiên mới.')
    rows = conn.execute('''select t.id,t.seq,t.user_message_id,t.context,t.result->'_context_observation' observation,
        t.result->'final'->'source_references' source_references,
        left(u.text,1000) question,m.id assistant_message_id,m.state,m.claims_checked,
        m.claims_removed,m.citations,m.corpus_version,m.created_at,t.created_at asked_at
        from ai_turn t join chat_session s on s.id=t.session_id
        join learner l on l.pseudonym_id=s.learner_pid
        left join chat_message u on u.id=t.user_message_id and u.session_id=s.id and u.role='user'
        left join chat_message m on m.ai_turn_id=t.id and m.role='assistant' and m.session_id=s.id
        where t.session_id=%s and l.id=%s and t.learner_id=l.id and t.kind='chat' and t.status='completed'
          and (%s::bigint is null or t.seq<%s) order by t.seq limit %s''',
        (session_id,learner_id,before_seq,before_seq,limit+1)).fetchall()
    if len(rows)>limit:
        raise ApiError(409,'context_history_limit','Lịch sử vượt giới hạn phục hồi; cần phân trang hoặc bảo trì.')
    if any(r['question'] is None or r['assistant_message_id'] is None for r in rows):
        raise ApiError(409,'context_history_unlinked','Lịch sử cũ thiếu liên kết turn/message; không giả lập phiên mới.')
    from app.repo import memory_control
    visible=memory_control.visible_ids(conn,learner_id,[r['id'] for r in rows])
    for i,row in enumerate(rows,1):row['session_ordinal']=i
    return [r for r in rows if str(r['id']) in visible]


def original(conn, learner_id, session_id, ids):
    if not ids:return []
    from app.repo.memory_control import source_predicate
    return conn.execute(f'''select t.id,t.seq,t.created_at asked_at,t.session_id,u.text question,m.text answer,m.state,m.claims_checked,m.citations,m.corpus_version,t.context,
        t.result->'final'->'source_references' source_references,
        t.result->'_context_observation' observation,t.result->'_evidence_coverage' evidence_coverage,
        t.result->'_checked_answer' checked_answer,m.notice
        from ai_turn t join chat_session s on s.id=t.session_id join learner l on l.pseudonym_id=s.learner_pid
        join chat_message u on u.id=t.user_message_id and u.session_id=s.id
        join chat_message m on m.ai_turn_id=t.id and m.role='assistant' and m.session_id=s.id
        where l.id=%s and t.learner_id=l.id and s.id=%s and t.status='completed' and t.id=any(%s::uuid[]) and {source_predicate()}
        order by t.seq''', (learner_id,session_id,list(ids))).fetchall()


def summary_sources(conn, learner_id, session_id, ids):
    # Build the recap from both original messages, not a 300-character preview.
    return original(conn,learner_id,session_id,ids)


def state(conn, session_id):
    return conn.execute('select * from dialogue_state where session_id=%s',(session_id,)).fetchone()


def save_state(conn, session, data, expected_stored_version=None):
    conn.execute('''insert into dialogue_state(session_id,schema_version,state_version,permission_epoch,data)
        values(%s,1,%s,%s,%s) on conflict(session_id) do update
        set schema_version=1,state_version=excluded.state_version,permission_epoch=excluded.permission_epoch,
            data=excluded.data,updated_at=now()
        where dialogue_state.state_version<=excluded.state_version or dialogue_state.state_version=%s''',
        (session['id'],session['state_version'],session['context_epoch'],Jsonb(data),expected_stored_version))


def latest_summary(conn, session_id, epoch):
    return conn.execute("select * from conversation_summary where session_id=%s and status='ready' and permission_epoch=%s order by version desc limit 1",
                        (session_id,epoch)).fetchone()


def request_summary(conn, session, rows):
    if not rows:return None
    if conn.execute("select 1 from conversation_summary where session_id=%s and status in ('pending','running')",(session['id'],)).fetchone():return None
    old=latest_summary(conn,session['id'],session['context_epoch']);base=old['version'] if old else 0
    version=conn.execute('select coalesce(max(version),0)+1 n from conversation_summary where session_id=%s',(session['id'],)).fetchone()['n']
    jid=uuid4()
    from app.repo.memory_control import revision
    from app.chat.conversation_summary import METHOD
    owner=conn.execute('select id from learner where pseudonym_id=%s',(session['learner_pid'],)).fetchone()
    conn.execute('''insert into conversation_summary(id,session_id,version,base_version,status,covered_turn_ids,provenance,permission_epoch)
        values(%s,%s,%s,%s,'pending',%s,%s,%s)''',
        (jid,session['id'],version,base,[r['id'] for r in rows],Jsonb({'method':METHOD,'scope':'service',
         'memory_revision':revision(conn,owner['id']),
         'source_state_version':session['state_version']}),session['context_epoch']))
    return jid


def claim_summary(conn):
    return conn.execute("""update conversation_summary set status='running',lease_token=%s,
        lease_until=now()+interval '30 seconds',attempts=attempts+1 where id=(
        select id from conversation_summary where (status='pending' or (status='running' and lease_until<now()))
        and attempts<3 order by created_at limit 1 for update skip locked) returning *""",(uuid4(),)).fetchone()


def publish_summary(conn, job, data):
    owner=conn.execute('''select l.id from chat_session s join learner l on l.pseudonym_id=s.learner_pid
                         where s.id=%s''',(job['session_id'],)).fetchone()
    if not owner:return False
    session, authorization=scope(conn,owner['id'],job['session_id'])
    from app.repo.memory_control import revision, visible_ids
    fresh=latest_summary(conn,session['id'],session['context_epoch'])
    if (session['context_epoch']!=job['permission_epoch'] or (fresh['version'] if fresh else 0)!=job['base_version']
        or job['provenance'].get('memory_revision',revision(conn,owner['id']))!=revision(conn,owner['id'])
        or set(map(str,job['covered_turn_ids']))!=visible_ids(conn,owner['id'],job['covered_turn_ids'])):
        conn.execute("update conversation_summary set status='invalid' where id=%s and lease_token=%s",(job['id'],job['lease_token']))
        return False
    row=conn.execute("""update conversation_summary set status='ready',data=%s,lease_until=null
        where id=%s and status='running' and lease_token=%s and lease_until>now() returning version""",
        (Jsonb(data),job['id'],job['lease_token'])).fetchone()
    if row:
        conn.execute("""update dialogue_state set data=jsonb_set(data,'{summary_version}',to_jsonb(%s::bigint))
            where session_id=%s and permission_epoch=%s and coalesce((data->>'summary_version')::bigint,0)<%s""",
            (job['version'],session['id'],session['context_epoch'],job['version']))
    return bool(row)


def remember_preference(conn, learner_id, session_id, turn_id, content, module_id=None):
    session,auth=scope(conn,learner_id,session_id)
    if not auth['grants']['personalization']['granted']:
        raise ApiError(403,'personalization_required','Chưa có quyền lưu sở thích liên phiên.')
    source=original(conn,learner_id,session_id,[str(turn_id)])
    if not source or content not in source[0]['question'] or not content.strip() or len(content)>400:
        raise ApiError(422,'memory_provenance_invalid','Sở thích phải được xác nhận từ phát biểu của chính người học.')
    if module_id is not None and module_id!=session['module_id']:
        raise ApiError(403,'memory_scope_invalid','Phạm vi học phần không hợp lệ.')
    import re
    if not re.search(r'\b(tôi thích|mình thích|tôi muốn học|ưu tiên học|sở thích học)\b',content,re.I):
        raise ApiError(422,'memory_preference_required','Không lưu phát biểu chuyên môn thành sở thích học tập.')
    from app.repo.long_term import save_preference
    # This explicit API confirmation authorizes this preference now. Automatic
    # extraction separately requires the source turn's original personalization grant.
    confirmed={**source[0],'context':{**source[0]['context'],'consent':auth}}
    return save_preference(conn,session,learner_id,confirmed,content)


def preferences(conn, learner_id, module_id, epoch, authorization):
    if not authorization['grants']['personalization']['granted']:return []
    return conn.execute("""select id,content,provenance,source_turn_id from learner_context_memory
        where learner_id=%s and kind='learning_preference' and active and permission_epoch=%s
          and (module_id is null or module_id=%s) order by created_at desc limit 8""",(learner_id,epoch,module_id)).fetchall()

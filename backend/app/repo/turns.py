"""Durable AI state. Locks shared with lifecycle triggers; all user text is pre-sanitised."""
import hashlib
import json
import uuid
from datetime import timedelta
from psycopg.types.json import Jsonb
from app.errors import ApiError

ADMISSION_LOCK = 71103001
RECOVERY_LOCK = 71103002


def lock_learner(conn, learner_id):
    conn.execute("select pg_advisory_xact_lock(71103, %s)", (learner_id,))


def guard(conn, learner_id, now):
    from app.config import settings
    lock_learner(conn, learner_id)
    learner = conn.execute("select * from learner where id=%s", (learner_id,)).fetchone()
    if not learner or not learner["active"]:
        raise ApiError(403, "forbidden", "Tài khoản không còn hoạt động.")
    from app.repo.consent import has_current_service_consent
    if not has_current_service_consent(conn, learner_id, settings()["consent"]["version"]):
        raise ApiError(403, "consent_required", "Bạn cần đồng ý điều khoản dịch vụ.")
    if conn.execute("""select 1 from exam_attempt where learner_id=%s
                         and submitted_at is null and deadline_at > %s limit 1""", (learner_id, now)).fetchone():
        raise ApiError(409, "ai_during_exam", "Không sử dụng AI khi đang làm bài thi.")
    return learner


def own(conn, learner_id, turn_id):
    expire_owned(conn, learner_id, turn_id)
    row = conn.execute("select * from ai_turn where id=%s and learner_id=%s", (turn_id, learner_id)).fetchone()
    if row is None:
        raise ApiError(404, "turn_not_found", "Không tìm thấy lượt AI.")
    return row


def expire_owned(conn, learner_id, turn_id=None):
    """DB-only deadline backstop for reads when dispatch has stopped or Redis is down."""
    expired = conn.execute("""update ai_turn set
        status=case when model_started then 'interrupted' else 'failed' end,
        finished_at=now(),error='{"code":"ai_timeout","message_vi":"Lượt AI đã hết thời gian xử lý."}'::jsonb
        where learner_id=%s and (%s::uuid is null or id=%s) and status in ('queued','running')
          and (deadline_at<=now() or (status='queued' and queue_deadline<=now()))
        returning id,model_started""", (learner_id,turn_id,turn_id)).fetchall()
    for turn in expired:
        if turn['model_started']:
            conn.execute('update ai_model_call set quarantined=true where turn_id=%s and ended_at is null', (turn['id'],))


def get(conn, turn_id):
    return conn.execute("select * from ai_turn where id=%s", (turn_id,)).fetchone()


def submit(conn, cfg, learner_id, kind, route, key, raw_payload, payload, now, begin, *, configuration_snapshot=None):
    fingerprint = hashlib.sha256(json.dumps(raw_payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    # Serialises capacity checks + enqueue sequence with outbox publication; never spans model I/O.
    conn.execute("select pg_advisory_xact_lock(%s)", (ADMISSION_LOCK,))
    guard(conn, learner_id, now)
    old = conn.execute("select * from ai_turn where learner_id=%s and route=%s and idempotency_key=%s",
                       (learner_id, route, key)).fetchone()
    if old:
        if old["payload_hash"] != fingerprint:
            raise ApiError(409, "idempotency_conflict", "Khóa gửi lại đã dùng cho nội dung khác.")
        return old
    client_id = raw_payload.get('client_message_id')
    if client_id:
        previous = conn.execute('select * from ai_turn where learner_id=%s and client_message_id=%s',
                                (learner_id, client_id)).fetchone()
        if previous:
            if previous['payload_hash'] != fingerprint or previous['route'] != route:
                raise ApiError(409, 'idempotency_conflict', 'Client message ID đã được dùng cho nội dung khác.')
            return previous
    active = conn.execute("select * from ai_turn where learner_id=%s and status in ('queued','running') order by seq",
                          (learner_id,)).fetchall()
    sid = raw_payload.get('session_id') if kind == 'chat' else None
    if active and (sid is None or any(t['session_id'] != sid for t in active)):
        raise ApiError(409, "ai_turn_active", "Bạn đã có một lượt AI đang xử lý.")
    if len(active) >= cfg.learner_pending:
        raise ApiError(429, 'ai_session_queue_full', 'Phiên đã có quá nhiều câu hỏi đang chờ.')
    recent = conn.execute("select count(*) n from ai_turn where learner_id=%s and created_at>%s - interval '60 seconds'",
                          (learner_id, now)).fetchone()['n']
    if recent >= cfg.requests_per_minute:
        raise ApiError(429, 'ai_rate_limited', 'Bạn gửi câu hỏi quá nhanh. Hãy thử lại sau.')
    waiting = conn.execute("select count(*) n from ai_turn where status='queued'").fetchone()["n"]
    if waiting >= cfg.waiting:
        raise ApiError(429, "ai_queue_full", "Hàng đợi AI đã đầy. Vui lòng thử lại sau.")
    from app.repo import corpus
    payload = {**payload, '_corpus_version': payload.get('_corpus_version') or corpus.selected(conn)}
    corpus.recheck(conn, payload['_corpus_version'], cfg.provider)
    begun = begin()
    if isinstance(begun, tuple):
        session_id, user_message_id = begun
    else:
        session_id = begun
        # Compatibility with internal begin callbacks; serialized by admission/learner locks.
        user = conn.execute("select id from chat_message where session_id=%s and role='user' order by id desc limit 1",(session_id,)).fetchone()
        user_message_id = user['id'] if user else None
    from app.chat.turn_context import capture
    learner = conn.execute('select * from learner where id=%s', (learner_id,)).fetchone()
    context = capture(conn, cfg, learner, session_id, payload['_corpus_version'], kind, configuration_snapshot)
    turn_id = uuid.uuid4()
    turn = conn.execute("""insert into ai_turn
        (id,learner_id,session_id,kind,route,idempotency_key,payload_hash,payload,queue_deadline,deadline_at,created_at,
         client_message_id,depends_on_turn,context,user_message_id)
        values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *""",
        (turn_id, learner_id, session_id, kind, route, key, fingerprint, Jsonb(payload),
         now + timedelta(seconds=cfg.queue_s), now + timedelta(seconds=cfg.turn_s), now,
         client_id, active[-1]['id'] if active else None, Jsonb(context),user_message_id)).fetchone()
    conn.execute("insert into ai_outbox(turn_id) values (%s)", (turn_id,))
    return turn


def replay(conn, learner_id, route, key, raw):
    """Retry lookup before provider/Redis readiness or a new corpus selection."""
    old = conn.execute('select * from ai_turn where learner_id=%s and route=%s and idempotency_key=%s',
                       (learner_id, route, key)).fetchone()
    if old:
        fingerprint = hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if old['payload_hash'] != fingerprint:
            raise ApiError(409, 'idempotency_conflict', 'Khóa gửi lại đã dùng cho nội dung khác.')
    return old


def failure(conn, turn_id, status, code, message, fence=None):
    sql = """update ai_turn set status=%s, error=%s, finished_at=now()
             where id=%s and status in ('queued','running')"""
    args = [status, Jsonb({"code": code, "message_vi": message}), turn_id]
    if fence is not None:
        sql += " and fence=%s"
        args.append(fence)
    conn.execute(sql, args)


def snapshot(turn):
    return {"turn_id": str(turn["id"]), "kind": turn["kind"], "session_id": turn["session_id"],
            "turn_status": turn["status"], "result": {k:v for k,v in turn["result"].items() if not k.startswith("_")} if turn["result"] else None, "error": turn["error"],
            "client_message_id": str(turn['client_message_id']) if turn.get('client_message_id') else None,
            "trace_id": (turn.get('context') or {}).get('trace_id')}


def terminal(turn):
    return turn["status"] not in ("queued", "running")


def final_failure(turn):
    return {"turn_id": str(turn["id"]), "turn_status": turn["status"], "state": None, "message_id": None,
            "error": turn["error"] or {"code": "ai_cancelled", "message_vi": "Lượt AI đã dừng."}}


PROGRESS = frozenset(('accepted','context_resolving','retrieving','reranking',
    'evidence_checking','generating','verifying','answering','checking_sources'))


def progress(conn, turn_id, fence, status):
    """Only allowlisted metadata; row lock serializes progress against terminal commit."""
    if status not in PROGRESS:
        return
    row = conn.execute("update ai_turn set event_seq=event_seq+1 where id=%s and fence=%s "
        "and status='running' and deadline_at>now() returning event_seq", (turn_id,fence)).fetchone()
    if row:
        conn.execute("insert into ai_turn_event(turn_id,seq,event,data) values(%s,%s,'status',%s)",
            (turn_id,row['event_seq'],Jsonb({'status':status,'turn_id':str(turn_id)})))


def events(conn, turn_id, after):
    return conn.execute('select seq,event,data from ai_turn_event where turn_id=%s and seq>%s order by seq limit 100',
                        (turn_id,after)).fetchall()


def authorize_result(conn, turn):
    """A historical snapshot is provenance, never a permanent authorization grant."""
    if turn['status'] != 'completed':return turn
    if not turn.get('context'):
        raise ApiError(409,'result_unavailable','Kết quả không còn khả dụng hoặc chưa xác minh được quyền.')
    from app.repo import corpus, consent
    captured = turn['context']
    version = captured.get('corpus',{}).get('version')
    if version:
        corpus.recheck(conn,version,lock='read')
    lock_learner(conn,turn['learner_id'])
    current = get(conn,turn['id'])
    if not current or current['status']!='completed':
        raise ApiError(409,'result_unavailable','Kết quả không còn khả dụng.')
    consent.snapshot(conn,turn['learner_id'])  # service permission is current, even for non-personal results
    grants = captured.get('consent',{}).get('grants',{})
    if grants.get('personalization',{}).get('granted'):
        consent.recheck(conn,turn['learner_id'],captured['consent'])
    if not turn.get('result'):raise ApiError(409,'result_unavailable','Kết quả đã được xóa theo quyền dữ liệu.')
    return turn

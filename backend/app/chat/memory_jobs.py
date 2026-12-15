"""Postcommit incremental conversation jobs. No inferred competence or medical claims."""
from uuid import uuid4
from app.repo import consent, dialogue, turns, long_term
from app.errors import ApiError

VERSION=long_term.VERSION


def reconcile(conn):
    """Bounded recovery for pre-feature/commit-without-pump sources, not full-history summarization.

    Only original grants identical to the live records are eligible. Regranting
    must not import previously unconsented sessions. once() rechecks all grants.
    """
    conn.execute('''insert into ai_memory_job(source_turn_id,state_version,permission_epoch,extractor_version)
        select t.id,(t.context->>'state_version')::bigint+1,l.context_epoch,%s
        from ai_turn t join chat_session s on s.id=t.session_id
        join learner l on l.id=t.learner_id and l.pseudonym_id=s.learner_pid
        join consent_record p on p.learner_id=l.id and p.kind='personalization' and p.withdrawn_at is null
        join consent_record c on c.learner_id=l.id and c.kind='service' and c.withdrawn_at is null
        where t.kind='chat' and t.status='completed' and s.kind='chat' and l.active
        and t.context->>'schema'='turn.context.v1'
        and t.context->'consent'->'grants'->'personalization'->>'granted'='true'
        and t.context->'consent'->'grants'->'personalization'->>'record_id'=p.id::text
        and t.context->'consent'->'grants'->'service'->>'record_id'=c.id::text
        and not exists(select 1 from ai_memory_job j where j.source_turn_id=t.id)
        order by t.created_at limit 16 on conflict(source_turn_id) do nothing''',(VERSION,))


def enqueue(conn, turn):
    grants=turn['context']['consent']['grants']
    if turn['kind']!='chat' or not grants['personalization']['granted']:
        return
    question=conn.execute('select text from chat_message where id=%s and role=\'user\'',
                          (turn.get('user_message_id'),)).fetchone()
    if not question:
        return
    owner=conn.execute('select context_epoch from learner where id=%s',(turn['learner_id'],)).fetchone()
    conn.execute('''insert into ai_memory_job(source_turn_id,state_version,permission_epoch,extractor_version)
        values(%s,%s,%s,%s) on conflict(source_turn_id) do nothing''',
        (turn['id'],turn['context']['state_version']+1,owner['context_epoch'],VERSION))


def once(connect):
    token=uuid4()
    with connect() as conn:
        reconcile(conn)
        conn.execute("""update ai_memory_job set status='failed',lease_until=null,error_code='memory_budget_exhausted'
            where status in ('pending','running') and
            (created_at<now()-interval '1 day' or (attempts>=3 and (lease_until is null or lease_until<now())))""")
        job=conn.execute("""update ai_memory_job set status='running',attempts=attempts+1,
            lease_token=%s,lease_until=now()+interval '10 seconds' where source_turn_id=(
            select source_turn_id from ai_memory_job where attempts<3 and next_attempt_at<=now()
            and (status='pending' or (status='running' and lease_until<now()))
            order by created_at for update skip locked limit 1) returning *""",(token,)).fetchone()
    if not job:return False
    try:
        with connect() as conn:
            turn=turns.get(conn,job['source_turn_id'])
            if not turn:return False  # erasure cascades the job
            turns.lock_learner(conn,turn['learner_id'])
            # Lock after the learner mutex, matching the terminal transaction order.
            current=conn.execute('select * from ai_memory_job where source_turn_id=%s for update',
                                 (turn['id'],)).fetchone()
            if not current or current['lease_token']!=token or current['status']!='running':return False
            live=conn.execute('select lease_until>clock_timestamp() as live from ai_memory_job where source_turn_id=%s',
                              (turn['id'],)).fetchone()['live']
            owner=conn.execute('select context_epoch from learner where id=%s',(turn['learner_id'],)).fetchone()
            session=conn.execute('select state_version from chat_session where id=%s',(turn['session_id'],)).fetchone()
            skipped=(not live or not owner or not session or owner['context_epoch']!=job['permission_epoch']
                     or session['state_version']<job['state_version'] or job['extractor_version']!=VERSION
                     or turn['status']!='completed')
            if not skipped:
                consent.recheck(conn,turn['learner_id'],turn['context']['consent'])
                question=conn.execute('select text from chat_message where id=%s',(turn['user_message_id'],)).fetchone()
                if question and long_term.STYLE.search(question['text'].strip()):
                    dialogue.remember_preference(conn,turn['learner_id'],turn['session_id'],turn['id'],question['text'],
                                                 turn['context']['module_id'])
                elif question:
                    long_term.capture(conn,turn['learner_id'],turn['session_id'],turn['id'])
                else:skipped=True
            conn.execute("update ai_memory_job set status=%s,lease_until=null,error_code=null where source_turn_id=%s and lease_token=%s",
                         ('skipped' if skipped else 'done',turn['id'],token))
        return True
    except Exception as exc:
        permanent=isinstance(exc,ApiError) and exc.status in (403,404,409,422)
        with connect() as conn:
            conn.execute("""update ai_memory_job set status=%s,lease_until=null,error_code=%s,
                next_attempt_at=now()+make_interval(secs=>power(2,attempts)::int)
                where source_turn_id=%s and lease_token=%s and status='running'""",
                ('skipped' if permanent else 'failed' if job['attempts']>=3 else 'pending',
                 'memory_scope_changed' if permanent else 'memory_unavailable',job['source_turn_id'],token))
        return True

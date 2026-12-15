"""Purpose-scoped erasure after immediate consent invalidation. No LLM or service-history purge."""
from uuid import uuid4
from app.repo import turns


def once(connect,cache=None):
    token=uuid4()
    with connect() as conn:
        conn.execute("update data_lifecycle_job set status='failed',error_code='lifecycle_retry_exhausted' where (status='running' and lease_until<now() and attempts>=3) or (status in ('pending','running') and created_at<now()-interval '1 day')")
        job=conn.execute("""update data_lifecycle_job set status='running',attempts=attempts+1,lease_token=%s,
            lease_until=now()+interval '30 seconds' where id=(select id from data_lifecycle_job
            where attempts<3 and next_attempt_at<=now() and (status='pending' or (status='running' and lease_until<now()))
            order by id for update skip locked limit 1) returning *""",(token,)).fetchone()
    if not job:return False
    try:
        with connect() as conn:
            conn.execute("set local lock_timeout='3s'");conn.execute("set local statement_timeout='5s'")
            turns.lock_learner(conn,job['learner_id'])
            current=conn.execute('select * from data_lifecycle_job where id=%s for update',(job['id'],)).fetchone()
            if not current or current['lease_token']!=token or current['status']!='running':return False
            if not conn.execute('select lease_until>clock_timestamp() valid from data_lifecycle_job where id=%s',(job['id'],)).fetchone()['valid']:return False
            scope=(job['learner_id'],job['revoked_epoch'])
            _erase_legacy_memory(conn,job['learner_id'])
            conn.execute('delete from learner_topic_profile where learner_id=%s and permission_epoch<%s',scope)
            conn.execute('delete from learner_context_memory where learner_id=%s and permission_epoch<%s',scope)
            conn.execute('''delete from conversation_summary x using chat_session s,learner l
                where x.session_id=s.id and s.learner_pid=l.pseudonym_id and l.id=%s and x.permission_epoch<%s''',scope)
            conn.execute("""update ai_memory_job j set status='skipped',lease_until=null,error_code='memory_scope_changed'
                from ai_turn t where j.source_turn_id=t.id and t.learner_id=%s and j.permission_epoch<%s""",scope)
            # Only results captured under the withdrawn personalization grant; user questions,
            # service-only answers, assessments and research data are not deleted here.
            ids=[r['id'] for r in conn.execute("""select id from ai_turn where learner_id=%s
                and (context->'consent'->'grants'->'personalization'->>'record_id')::bigint=%s""",
                (job['learner_id'],job['consent_record_id']))]
            if ids:
                conn.execute('delete from ai_stage_span where turn_id=any(%s)',(ids,))
                conn.execute("""update chat_message set text='Kết quả cá nhân hóa đã được xóa theo lựa chọn quyền dữ liệu.',
                    citations='[]',trace='[]',notice='personalization_erased',clarify_options='[]',searched='[]',
                    retrieved_passage_ids='{}',claims_checked=null,claims_removed=null,teaching=null
                    where ai_turn_id=any(%s) and role='assistant'""",(ids,))
                conn.execute("""update ai_turn set result=null where id=any(%s)""",(ids,))
            # Erase cached dialogue derived from prior personal scope; originals remain for authorized rebuild.
            conn.execute('''delete from dialogue_state d using chat_session s,learner l
                where d.session_id=s.id and s.learner_pid=l.pseudonym_id and l.id=%s and d.permission_epoch<%s''',scope)
            if cache is not None:
                prefix=cache.key(f"context:dialogue:v1:{job['learner_id']}:*")
                removed=set()
                for key in cache.r.scan_iter(match=prefix,count=100):
                    parts=key.split(':')
                    if len(parts)>=2 and parts[-2].isdigit() and int(parts[-2])<job['revoked_epoch']:
                        removed.add(key)
                        if len(removed)>1000:raise RuntimeError('cache_cleanup_over_budget')
                if removed:cache.r.unlink(*removed)
            conn.execute("update data_lifecycle_job set status='done',completed_at=clock_timestamp(),lease_until=null,error_code=null where id=%s and lease_token=%s",(job['id'],token))
        return True
    except Exception:
        with connect() as conn:
            conn.execute("""update data_lifecycle_job set status=%s,error_code='lifecycle_unavailable',lease_until=null,
                next_attempt_at=now()+make_interval(secs=>power(2,attempts)::int) where id=%s and lease_token=%s and status='running'""",
                ('failed' if job['attempts']>=3 else 'pending',job['id'],token))
        return True


def _erase_legacy_memory(conn, learner_id):
    """Compatibility cleanup for the replaced Memory implementation, never raw service history."""
    if conn.execute("select to_regclass('public.learner_memory') present").fetchone()['present']:
        conn.execute('delete from learner_memory where learner_id=%s',(learner_id,))
    for table in ('session_summary','dialogue_state_legacy_v1'):
        if conn.execute('select to_regclass(%s) present',('public.'+table,)).fetchone()['present']:
            # table is selected from this fixed source-code tuple, never request input.
            conn.execute(f"""delete from {table} x using chat_session s,learner l
                where x.session_id=s.id and s.learner_pid=l.pseudonym_id and l.id=%s""",(learner_id,))
    if conn.execute("select to_regclass('public.memory_outbox') present").fetchone()['present']:
        conn.execute("""update memory_outbox set status='skipped',lease_token=null,
            last_error='legacy_memory_retired' where learner_id=%s and status in ('pending','running')""",(learner_id,))

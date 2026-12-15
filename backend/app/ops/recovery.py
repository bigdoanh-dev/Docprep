"""Fail-closed restore drill. This intentionally cannot target a production database."""
import os


def quarantine_restored(conn):
    if (os.environ.get('APP_ENV') not in ('dev','test') or conn.info.host not in ('127.0.0.1','localhost')
            or not conn.info.dbname.startswith('docprep_restore_')):
        raise RuntimeError('restore_quarantine_requires_isolated_local_database')
    # A backup can predate a withdrawal. Never trust its old grants/tokens as current rights.
    conn.execute('delete from auth_token')
    conn.execute('update learner set active=false')
    conn.execute('update consent_record set withdrawn_at=clock_timestamp() where withdrawn_at is null')
    conn.execute('delete from learner_context_memory')
    conn.execute('delete from learner_topic_profile')
    conn.execute('delete from dialogue_state')
    conn.execute("update conversation_summary set status='invalid',data='{}',lease_until=null")
    conn.execute("update ai_memory_job set status='skipped',lease_until=null,error_code='restore_quarantined'")
    conn.execute("update learner_profile_job set status='skipped',lease_until=null,error_code='restore_quarantined'")
    return {'quarantined':True,'admission_allowed':False,'reconfirmation_required':True}


def require_history_provenance(conn):
    """Read-only rollout gate; never fabricates authorization or rewrites legacy history."""
    invalid=conn.execute("""select 1 from chat_message m join chat_session s on s.id=m.session_id
        left join learner l on l.pseudonym_id=s.learner_pid left join ai_turn t on t.id=m.ai_turn_id
        where m.role='assistant' and (t.id is null or t.session_id is distinct from m.session_id
            or t.learner_id is distinct from l.id) limit 1""").fetchone()
    if invalid:raise RuntimeError('legacy_history_requires_reviewed_provenance_backfill')

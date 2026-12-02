"""Claim one durable job at a time. A superseded lease cannot commit mutations."""
import logging
import uuid

from app.chat.long_memory import process_cleanup_job, process_remember_job
from app.chat.memory_scope import resolve_scope
from app.chat.session_summary import run_incremental_summary
from app.config import settings
from app.repo import learners

log = logging.getLogger(__name__)


def _execute(conn, gateway, job):
    if job["job_type"] == "cleanup":
        return process_cleanup_job(conn, gateway, job)["status"]
    if gateway is None:
        return "skipped"
    if job["job_type"] == "remember":
        return process_remember_job(conn, gateway, job)["status"]
    learner = learners.get(conn, job["learner_id"])
    session = conn.execute("select module_id from chat_session where id=%s", (job["session_id"],)).fetchone()
    if not learner or not session:
        return "skipped"
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], job["session_id"], session["module_id"],
                          job["payload"].get("corpus_version", settings()["corpus_version"]))
    if scope.consent_epoch != job["expected_epoch"] or not scope.in_session_allowed:
        return "skipped"
    run_incremental_summary(conn, gateway, scope)
    return "done"


def drain(connect, gateway, limit=5):
    processed = 0
    for _ in range(limit):
        token = uuid.uuid4()
        with connect() as conn:
            job = conn.execute("""
                update memory_outbox set status='running', lease_token=%s, attempts=attempts+1,
                    available_at=now()+interval '5 minutes'
                where id=(select id from memory_outbox where status in ('pending','running')
                          and available_at<=now() order by (job_type='cleanup') desc,id
                          limit 1 for update skip locked) returning *
                """, (token,)).fetchone()
        if not job:
            break
        try:
            with connect() as conn:
                status = _execute(conn, gateway, job)
                if status == "failed":
                    raise RuntimeError("memory_model_failed")
                done = conn.execute("""update memory_outbox set status=%s, lease_token=null, processed_at=now()
                                  where id=%s and lease_token=%s and status='running'""",
                                    (status, job["id"], token))
                if done.rowcount != 1:
                    conn.rollback()
        except Exception as exc:
            with connect() as conn:
                conn.execute("""update memory_outbox set status=case when attempts<3 then 'pending' else 'failed' end,
                    available_at=now()+interval '10 seconds'*attempts, last_error=%s,lease_token=null
                    where id=%s and lease_token=%s""", (type(exc).__name__,job["id"],token))
            log.warning("memory_job_failed", extra={"job_id":job["id"],"error_type":type(exc).__name__})
        processed += 1
    return processed

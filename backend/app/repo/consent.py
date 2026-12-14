"""Consent records: service (required), research and personalization (optional), each withdrawable."""
from functools import wraps
import psycopg
from app.errors import ApiError
from app.config import settings


def fail_closed_read(fn):
    @wraps(fn)
    def read(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except psycopg.Error as exc:
            raise ApiError(503, 'consent_unavailable', 'Chưa xác minh được quyền sử dụng. Hãy thử lại sau.') from exc
    return read


@fail_closed_read
def has_current_service_consent(conn, learner_id: int, version: str) -> bool:
    return conn.execute(
        """select 1 from consent_record
           where learner_id = %s and kind = 'service' and version = %s and policy_version=%s and withdrawn_at is null limit 1""",
        (learner_id, version,settings()['production_controls']['policy_version'])).fetchone() is not None


@fail_closed_read
def active(conn, learner_id: int, kind: str) -> dict | None:
    """The latest record of that kind that has not been withdrawn."""
    return conn.execute(
        """select * from consent_record where learner_id = %s and kind = %s and withdrawn_at is null
           order by id desc limit 1""", (learner_id, kind)).fetchone()


def give(conn, learner_id: int, kind: str, version: str, now) -> None:
    conn.execute('select pg_advisory_xact_lock(71103,%s)', (learner_id,))
    conn.execute("insert into consent_record(learner_id, kind, version, given_at,policy_version) values (%s, %s, %s, %s,%s)",
                 (learner_id, kind, version, now, settings()['production_controls']['policy_version']))


def withdraw(conn, learner_id: int, kind: str, now) -> None:
    conn.execute('select pg_advisory_xact_lock(71103,%s)', (learner_id,))
    conn.execute(
        "update consent_record set withdrawn_at = %s where learner_id = %s and kind = %s and withdrawn_at is null",
        (now, learner_id, kind))


@fail_closed_read
def snapshot(conn, learner_id: int) -> dict:
    """Read-only provenance. Any database failure propagates; never writes consent defaults."""
    from app.config import settings
    from app.errors import ApiError
    version = settings()['consent']['version']
    records = {kind: active(conn, learner_id, kind) for kind in ('service', 'personalization', 'research')}
    grants = {kind: {'granted': bool(r and r['version'] == version and r['policy_version']==settings()['production_controls']['policy_version']),
                     'record_id': r['id'] if r else None, 'version': r['version'] if r else None,
                     'policy_version':r['policy_version'] if r else None,'updated_at':r['updated_at'].isoformat() if r else None}
              for kind, r in records.items()}
    if not grants['service']['granted']:
        raise ApiError(403, 'consent_required', 'Bạn cần đồng ý điều khoản dịch vụ.')
    return {'version': version, 'grants': grants}


def recheck(conn, learner_id: int, captured: dict) -> None:
    from app.errors import ApiError
    current = snapshot(conn, learner_id)
    # Regranting creates a new record and must not resurrect an old prepared prompt.
    for kind in ('service', 'personalization'):
        old = captured['grants'][kind]
        if (kind == 'service' or old['granted']) and old != current['grants'][kind]:
            raise ApiError(409, 'consent_changed', 'Quyền sử dụng đã thay đổi. Hãy gửi câu hỏi mới.')

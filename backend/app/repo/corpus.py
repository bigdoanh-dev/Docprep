"""Release pin carried by a worker context, never mutable global configuration."""
import os
from contextvars import ContextVar
from contextlib import contextmanager
from app.config import settings
from app.errors import ApiError

_version=ContextVar('corpus_version',default=None)
_index=ContextVar('corpus_index',default=False)
_evaluation=ContextVar('candidate_evaluation_version',default=None)


def selected(conn):
    row=conn.execute('''select r.version,r.status from corpus_activation a join corpus_release r on r.id=a.release_id
        where a.channel=%s''',(os.environ.get('CONTENT_CORPUS_CHANNEL','local'),)).fetchone()
    if row and row['status']!='ready':
        raise ApiError(503,'corpus_revoked','Release đang chọn đã bị thu hồi hoặc chưa sẵn sàng.')
    return row['version'] if row else settings()['corpus_version']


def scope(conn,version=None,index=None):
    v=version or _version.get() or selected(conn)
    if _evaluation.get() is not None and not evaluating(v):
        raise ApiError(403,'evaluation_scope_invalid','Evaluation không được đổi release.')
    conn.execute("select set_config('app.corpus_version',%s,true),set_config('app.corpus_index',%s,true)",
                 (v,'on' if evaluating(v) or (index if index is not None else _index.get()) else 'off'))
    return v


@contextmanager
def pinned(version,index=False):
    a=_version.set(version);b=_index.set(index)
    try:yield
    finally:_version.reset(a);_index.reset(b)


def evaluation_active():
    return _evaluation.get() is not None


def evaluating(version):
    return (_evaluation.get()==version and os.environ.get('APP_ENV') in ('dev','test')
            and os.environ.get('PHASE_CANDIDATE_EVALUATION')=='1')


@contextmanager
def candidate_evaluation(version):
    """Ops-only artifact evaluation. No activation or permission to publish an answer.

    Callers must use read-only transactions for corpus reads. Native trust opt-in is
    checked separately by recheck; this context never approves a package or model.
    """
    if (os.environ.get('APP_ENV') not in ('dev','test')
            or os.environ.get('PHASE_CANDIDATE_EVALUATION')!='1' or not version):
        raise ApiError(403,'evaluation_disabled','Candidate evaluation chỉ dành cho dev/test opt-in.')
    if _evaluation.get() is not None:raise ApiError(403,'evaluation_scope_invalid','Không lồng scope evaluation.')
    token=_evaluation.set(version)
    try:
        with pinned(version):yield
    finally:_evaluation.reset(token)


def unverified_allowed():
    """Explicit dev/test opt-in to call a real model on an unsigned local_dev release. Off by default;
    has no effect outside APP_ENV=dev/test."""
    return os.environ.get('APP_ENV') in ('dev','test') and os.environ.get('PHASE_ALLOW_UNVERIFIED_CORPUS')=='1'


def recheck(conn,version,provider=None,lock=False):
    if lock is True:
        conn.execute('select pg_advisory_xact_lock(hashtextextended(%s,0))',('corpus:'+version,))
    row=conn.execute('select * from corpus_release_guard(%s)' if lock else 'select trust,status from corpus_release where version=%s',(version,)).fetchone()
    if not row and (os.environ.get('APP_ENV') not in ('dev','test') or version != settings()['corpus_version']):
        raise ApiError(503,'corpus_not_verified','Không tìm thấy nguồn đã phát hành hợp lệ.')
    if row and row['status']=='revoked':
        raise ApiError(409,'corpus_revoked','Nguồn của lượt AI đã bị thu hồi.')
    if provider in ('ollama','anthropic','google') and not row:
        raise ApiError(503,'corpus_not_verified','Cần nguồn đã phát hành hợp lệ trước khi gọi model thật.')
    if provider in ('ollama','anthropic','google') and row and row['trust']!='verified' and not unverified_allowed():
        raise ApiError(503,'corpus_not_verified','Nguồn local chưa được xác minh để gọi model thật.')
    if _evaluation.get() is not None and not evaluating(version):
        raise ApiError(403,'evaluation_scope_invalid','Evaluation không được đổi release.')
    if row and row['status']=='candidate' and not (_index.get() or evaluating(version)):
        raise ApiError(409,'corpus_not_active','Nguồn chưa được kích hoạt hợp lệ.')
    if os.environ.get('APP_ENV') not in ('dev','test') and (not row or row['trust']!='verified'):
        raise ApiError(503,'corpus_not_verified','Cần gói nguồn đã được xác minh.')


def reference(conn, version):
    recheck(conn, version)
    row = conn.execute('select id,version,trust from corpus_release where version=%s', (version,)).fetchone()
    return {'release_id': str(row['id']) if row else None, 'version': version,
            'trust': row['trust'] if row else 'legacy_dev'}


def source_references(conn, ids):
    """Equivalent anchors for citations; reject old release IDs rather than silently reuse them."""
    scope(conn)
    rows = conn.execute('''select p.id,p.release_id,p.document_id,p.section,m.source_revision_ref
        from passage p left join corpus_release_member m on m.release_id=p.release_id and m.passage_id=p.id
        where p.id=any(%s) and corpus_passage_visible(p.id)''', (ids,)).fetchall()
    if set(ids) != {r['id'] for r in rows}:
        raise ApiError(409,'citation_scope_changed','Trích đoạn không còn hợp lệ trong nguồn của lượt này.')
    return [{'passage_id': r['id'], 'release_id': str(r['release_id']) if r['release_id'] else None,
             'document_revision': r['source_revision_ref'] or r['document_id'], 'section_anchor': r['section']}
            for r in rows]

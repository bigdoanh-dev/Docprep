"""L01: Server-side MemoryScope resolution and consent enforcement."""
from dataclasses import dataclass

from app.config import settings
from app.repo import consent as consent_repo
from app.repo import memory as memory_repo


@dataclass(frozen=True)
class MemoryScope:
    learner_id: int
    learner_pid: str
    session_id: int
    module_id: str | None
    corpus_version: str
    in_session_allowed: bool
    cross_session_allowed: bool
    personalization_allowed: bool
    consent_epoch: int


def resolve_scope(
    conn,
    learner_id: int,
    learner_pid: str,
    session_id: int,
    module_id: str | None,
    corpus_version: str,
) -> MemoryScope:
    """Resolve authenticated scope and consent strictly from server DB state."""
    service_ver = settings()["consent"]["version"]
    in_session = consent_repo.has_current_service_consent(conn, learner_id, service_ver)
    personalization = consent_repo.active(conn, learner_id, "personalization") is not None
    epoch = memory_repo.get_memory_epoch(conn, learner_id)
    return MemoryScope(
        learner_id=learner_id,
        learner_pid=learner_pid,
        session_id=session_id,
        module_id=module_id,
        corpus_version=corpus_version,
        in_session_allowed=in_session,
        cross_session_allowed=in_session and personalization,
        personalization_allowed=in_session and personalization,
        consent_epoch=epoch,
    )

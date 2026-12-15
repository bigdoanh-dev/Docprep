"""Phase 1 has explicit, independent runtime configuration. No implicit external provider."""
from dataclasses import dataclass
import os
import re
from app.config import require_dev_env


def integer(name, default, minimum=1):
    value = int(os.environ.get(name, default))
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True)
class PhaseConfig:
    redis_url: str
    namespace: str
    provider: str
    pool_max: int
    active: int
    waiting: int
    queue_s: int
    turn_s: int
    lease_s: int
    event_ttl_s: int
    model_limit: int
    learner_pending: int = 3
    requests_per_minute: int = 20
    dispatch_attempts: int = 8
    worker_attempts: int = 3

    @classmethod
    def load(cls):
        provider = os.environ.get("PHASE_MODEL_PROVIDER", "disabled")
        if provider not in ("disabled", "scripted", "ollama", "anthropic", "google"):
            raise RuntimeError("Phase 1 model protocol is unapproved; use disabled, scripted or dev/test ollama/anthropic/google")
        # anthropic and google send learner text to a cloud model: dev/test with demo or synthetic learners only.
        if provider in ("scripted", "ollama", "anthropic", "google"):
            require_dev_env("PHASE_MODEL_PROVIDER=" + provider)
        namespace = os.environ.get("PHASE_REDIS_NAMESPACE", "docprep:phase1")
        if not re.fullmatch(r"[a-zA-Z0-9:_-]{1,80}", namespace):
            raise RuntimeError("Invalid PHASE_REDIS_NAMESPACE")
        cfg = cls(os.environ.get("REDIS_URL", "redis://127.0.0.1:16379/0"), namespace, provider,
                  integer("PHASE_POOL_MAX", 5), integer("PHASE_ACTIVE_TURNS", 1),
                  integer("PHASE_MAX_WAITING", 20), integer("PHASE_QUEUE_SECONDS", 60),
                  integer("PHASE_TURN_SECONDS", 360), integer("PHASE_LEASE_SECONDS", 15, 3),
                  integer("PHASE_EVENT_TTL_SECONDS", 3600), integer("PHASE_MODEL_SLOTS", 1),
                  integer('PHASE_LEARNER_PENDING', 3), integer('PHASE_REQUESTS_PER_MINUTE', 20),
                  integer('PHASE_DISPATCH_ATTEMPTS', 8), integer('PHASE_WORKER_ATTEMPTS', 3))
        if cfg.turn_s <= cfg.queue_s:
            raise RuntimeError("PHASE_TURN_SECONDS must exceed PHASE_QUEUE_SECONDS")
        return cfg


def validate_pipeline_configuration():
    """Reject inconsistent Chat flags before starting a worker; never grant source/model approval."""
    from app.config import settings
    definitions = {
        'context': ('PHASE_CONTEXT_ENABLED', 'memory_context'),
        'router': ('PHASE_ROUTER_ENABLED', 'router'),
        'multi_query': ('PHASE_MULTI_RETRIEVAL_ENABLED', 'multi_retrieval'),
        'aspect': ('PHASE_ASPECT_RERANK_ENABLED', 'aspect_rerank'),
        'coverage': ('PHASE_EVIDENCE_COVERAGE_ENABLED', 'evidence_coverage'),
        'grounded': ('PHASE_GROUNDED_ANSWER_ENABLED', 'grounded_answer'),
    }
    active = {}
    for name, (key, section) in definitions.items():
        value = os.environ.get(key)
        if value is not None and value not in ('0', '1'):
            raise RuntimeError('invalid_pipeline_flag:' + key)
        active[name] = value == '1' if value is not None else bool(settings().get(section, {}).get('enabled', False))
    for name, required in {
        'multi_query': ('router',),
        'aspect': ('multi_query', 'router'),
        'coverage': ('aspect', 'multi_query', 'router'),
        'grounded': ('coverage', 'aspect', 'multi_query', 'router'),
    }.items():
        if active[name] and not all(active[key] for key in required):
            raise RuntimeError('pipeline_configuration_invalid:' + name + '_dependencies_missing')
    return active

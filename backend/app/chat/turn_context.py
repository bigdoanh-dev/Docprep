"""Versioned orchestration metadata, never supplied by the learner or sent to a model."""
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime
import hashlib
import json
import os
from uuid import uuid4

from dotenv import dotenv_values
from app.config import BACKEND_DIR, settings
from app.errors import ApiError
from app.repo import consent, corpus, chat, content


def configuration(cfg, gateway=None):
    values = {**dotenv_values(BACKEND_DIR / '.env'), **os.environ}
    # Inspect immutable adapter config only. Never serialize a client, URL or API key.
    allowed = {'generator','embedding','context','timeout_s','model','effort','max_tokens'}
    effective = {}
    for name in ('cfg','hosted'):
        value = getattr(gateway, name, None)
        if is_dataclass(value):
            effective[name] = {f.name: getattr(value, f.name) for f in fields(value) if f.name in allowed}
    retrieval_assets=None
    if values.get('PHASE_MULTI_RETRIEVAL_ENABLED','1' if settings().get('multi_retrieval',{}).get('enabled') else '0')=='1':
        from app.chat.query_normalization import DICTIONARY
        retrieval_assets={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (DICTIONARY,BACKEND_DIR/'config/embedding-tokenizer.json')}
    from app.chat import evidence_policy
    evidence_assets=None
    if evidence_policy.enabled():
        path=BACKEND_DIR/'app/prompts/aspect_rerank_v1.txt'
        evidence_assets={'prompt_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    from app.chat import coverage
    coverage_assets=None
    if coverage.enabled():
        from app.chat import coverage_witness
        paths=[coverage.PROMPT,coverage.SCOPE_PROMPT]
        if coverage_witness.enabled():paths += [coverage.PROMPT.with_name('evidence_coverage_witness_v1.txt'),BACKEND_DIR/'app/chat/coverage_witness.py']
        coverage_assets={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    from app.chat import grounded_answer
    answer_assets=None
    if grounded_answer.enabled():answer_assets={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (grounded_answer.PROMPT,grounded_answer.NLI_PROMPT,grounded_answer.REPAIR_PROMPT,BACKEND_DIR/'app/chat/numeric_guard.py')}
    revisions=gateway.revisions() if gateway is not None and callable(getattr(gateway,'revisions',None)) else {}
    from app.chat.production import runtime_inputs
    data = {"runtime_inputs":runtime_inputs(),"revisions":revisions,"policy_assets":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (BACKEND_DIR/"config/pregate.yaml",BACKEND_DIR/"app/chat/route_plan.py",BACKEND_DIR/"app/chat/evidence_policy.py",BACKEND_DIR/"app/chat/profile_cache.py")},"grounded_assets":answer_assets,"grounded_enabled":grounded_answer.enabled(),"coverage_assets":coverage_assets,"coverage_enabled":coverage.enabled(),"evidence_assets":evidence_assets,"aspect_rerank_enabled":values.get("PHASE_ASPECT_RERANK_ENABLED","0"),"retrieval_assets":retrieval_assets,"multi_retrieval_enabled": values.get("PHASE_MULTI_RETRIEVAL_ENABLED","0"), "router_enabled": values.get("PHASE_ROUTER_ENABLED", "0"), "provider": cfg.provider, "prompt_versions": settings()['prompt_versions'],
            "effective": effective,
            "policy": {k: settings().get(k) for k in ('chat', 'retrieval', 'postcheck', 'personalization', 'memory_context', 'router', 'multi_retrieval', 'aspect_rerank', 'evidence_coverage','grounded_answer','production_controls','release_gate')},
            "limits": {k: getattr(cfg,k) for k in ('active','model_limit','turn_s','queue_s')},
            "model": {k: values.get(k) for k in ('YHDP_LLM_MODEL', 'YHDP_EMBED_MODEL', 'YHDP_LLM_NUM_CTX',
                'YHDP_OLLAMA_TIMEOUT_SECONDS', 'YHDP_ANTHROPIC_MODEL', 'YHDP_ANTHROPIC_EFFORT',
                'YHDP_ANTHROPIC_MAX_TOKENS', 'YHDP_ANTHROPIC_TIMEOUT_SECONDS', 'YHDP_GOOGLE_MODEL',
                'YHDP_GOOGLE_MAX_TOKENS', 'YHDP_GOOGLE_TIMEOUT_SECONDS')}}
    if coverage.enabled() and coverage_witness.enabled():
        data['prompt_versions']={**data['prompt_versions'],'evidence_verify':coverage_witness.VERSION}
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return {"version": digest, "provider": cfg.provider, "models": data['model'],
            "effective_models": effective,"revisions":revisions, "prompt_versions": data['prompt_versions']}


def capture(conn, cfg, learner, session_id, version, kind='chat', configuration_snapshot=None):
    session = (chat.own_session(conn, learner['pseudonym_id'], session_id) if kind == 'chat' else
               conn.execute("select * from chat_session where id=%s and learner_pid=%s and kind='tutor'",
                            (session_id, learner['pseudonym_id'])).fetchone())
    if not session:
        raise ApiError(404, 'session_not_found', 'Không tìm thấy cuộc trò chuyện.')
    if session['module_id'] and content.module(conn, session['module_id']) is None:
        raise ApiError(404, 'module_not_found', 'Không tìm thấy học phần.')
    release = corpus.reference(conn, version)
    from app.repo.memory_control import revision
    return {"schema": "turn.context.v1", "trace_id": str(uuid4()),
            "session_id": session_id, "module_id": session['module_id'],
            "state_version": session['state_version'], "memory_revision":revision(conn,learner['id']), "corpus": release,
            "consent": consent.snapshot(conn, learner['id']),
            "configuration": configuration_snapshot or configuration(cfg)}


@dataclass(frozen=True)
class TurnContext:
    """Typed envelope read from a claimed durable turn (payload remains private)."""
    turn_id: str
    trace_id: str
    attempt: int
    fence: int
    state_version: int
    corpus_release_id: str | None
    consent_version: str
    configuration_version: str
    session_id: int
    module_id: str | None
    corpus_version: str
    deadline_at: datetime

    @classmethod
    def from_turn(cls, turn):
        c = turn['context']
        return cls(str(turn['id']), c['trace_id'], turn['attempt'], turn['fence'],
                   c['state_version'], c['corpus']['release_id'],
                   c['consent']['version'], c['configuration']['version'], turn['session_id'],
                   c['module_id'], c['corpus']['version'], turn['deadline_at'])


def recheck(conn, cfg, turn, gateway=None):
    """Live authorization, not permission granted forever by the snapshot."""
    c = turn.get('context') or {}
    if c.get('schema') != 'turn.context.v1':  # Old jobs cannot acquire invented provenance.
        raise ApiError(409, 'turn_context_missing', 'Lượt cũ thiếu thông tin quyền. Hãy gửi câu hỏi mới.')
    if configuration(cfg, gateway)['version'] != c['configuration']['version']:
        raise ApiError(409, 'turn_configuration_changed', 'Cấu hình AI đã thay đổi. Hãy gửi lại câu hỏi.')
    consent.recheck(conn, turn['learner_id'], c['consent'])
    from app.repo.memory_control import revision
    if c.get('memory_revision',0)!=revision(conn,turn['learner_id']):
        raise ApiError(409,'memory_changed','Bộ nhớ đã thay đổi. Lượt cũ đã dừng; hãy gửi yêu cầu mới.')
    session = conn.execute('select s.* from chat_session s join learner l on l.pseudonym_id=s.learner_pid '
                           'where s.id=%s and l.id=%s', (turn['session_id'], turn['learner_id'])).fetchone()
    if not session or session['module_id'] != c['module_id'] or session['state_version'] != c['state_version']:
        raise ApiError(409, 'turn_state_changed', 'Ngữ cảnh phiên đã thay đổi.')
    if session['module_id'] and content.module(conn, session['module_id']) is None:
        raise ApiError(404, 'module_not_found', 'Không tìm thấy học phần.')

"""L05-L09, R01-R08, F01-F05: Cross-session Long Memory Recall, Remember, and Forget."""
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from app.chat.compose import estimate_tokens
from app.chat.memory_scope import MemoryScope
from app.config import settings
from app.gateway import Gateway, GatewayError
from app.privacy import clean
from app.repo import consent as consent_repo
from app.repo import learners as learners_repo
from app.repo import memory as memory_repo

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
ALLOWED_MEMORY_TYPES = frozenset({"learning_open_question", "learning_goal", "learning_preference", "correction"})
ALLOWED_PURPOSES = frozenset({"cross_session_context", "personalization_preference"})
TYPE_TO_PURPOSE = {
    "learning_open_question": "cross_session_context",
    "learning_goal": "cross_session_context",
    "learning_preference": "personalization_preference",
    "correction": "cross_session_context",
}
VectorFn = Callable[[str], tuple[list[float], str]]


def _cfg() -> dict:
    return settings()["memory_management"]


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


def _parse_json(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def rrf_fuse(rank_lists: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """L08 / 20: Reciprocal Rank Fusion over ordered ID lists; never sums raw retrieval scores."""
    scores: dict[str, float] = {}
    for ranks in rank_lists:
        for rank, item_id in enumerate(ranks, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


@dataclass(frozen=True)
class ValidatedRecall:
    query: str
    purposes: list[str]
    memory_types: list[str]
    time_from: datetime | None
    time_to: datetime | None
    module_id: str | None


def _resolve_time_window(window: str | None, now: datetime) -> tuple[datetime | None, datetime | None]:
    if not window or window == "any":
        return (None, None)
    tz = ZoneInfo(settings()["local_timezone"])
    local_now = now.astimezone(tz)
    today_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    w = window.strip().casefold()
    if w in ("yesterday", "hôm qua", "hom qua"):
        return (today_start - timedelta(days=1), today_start)
    if w in ("last_week", "tuần trước", "tuan truoc"):
        return (today_start - timedelta(days=7), local_now)
    return (None, None)


def validate_recall_request(req: dict | None, scope: MemoryScope, now: datetime) -> ValidatedRecall | None:
    """L05: Enforce server-side MemoryScope, normalize time window, cap to 1 recall round."""
    if not scope.cross_session_allowed or not isinstance(req, dict):
        return None
    raw_query = str(req.get("query") or "").strip()[:300]
    if not raw_query:
        return None
    raw_types = req.get("memory_types") or list(ALLOWED_MEMORY_TYPES)
    mtypes = [t for t in raw_types if t in ALLOWED_MEMORY_TYPES]
    if not mtypes:
        mtypes = list(ALLOWED_MEMORY_TYPES)
    time_from, time_to = _resolve_time_window(req.get("time_window"), now)
    return ValidatedRecall(
        query=clean(raw_query),
        purposes=["cross_session_context", "personalization_preference"],
        memory_types=mtypes,
        time_from=time_from,
        time_to=time_to,
        module_id=scope.module_id,
    )


def recall_memories(
    conn,
    gw: Gateway | None,
    validated: ValidatedRecall,
    scope: MemoryScope,
    *,
    vector_fn: VectorFn | None = None,
) -> tuple[list[dict], bool]:
    """L06-L09: Scope-filtered metadata + FTS + optional pgvector recall with RRF & re-validation.

    Returns (selected_memories, embedding_failed). Database errors propagate rather than masquerading
    as empty results.
    """
    if not scope.cross_session_allowed:
        return ([], False)
    cfg = _cfg()
    eligible = memory_repo.search_eligible_memories(
        conn,
        scope.learner_id,
        module_id=validated.module_id,
        purposes=validated.purposes,
        memory_types=validated.memory_types,
        time_from=validated.time_from,
        time_to=validated.time_to,
        limit=50,
    )
    if not eligible:
        return ([], False)

    eligible_ids = [r["id"] for r in eligible]
    fts_ids = memory_repo.fts_rank_memories(conn, eligible_ids, validated.query, limit=cfg["fts_top_k"])

    vec_ids: list[str] = []
    embed_failed = False
    if vector_fn is not None:
        try:
            q_vec, model_id, *_ = vector_fn(validated.query)
            vec_ids = memory_repo.vector_rank_memories(conn, eligible_ids, q_vec, model_id, limit=cfg["vector_top_k"])
        except Exception:
            embed_failed = True
    elif gw is not None and hasattr(gw, "embed"):
        try:
            emb = gw.embed([validated.query])
            if emb and emb.vectors:
                vec_ids = memory_repo.vector_rank_memories(
                    conn, eligible_ids, emb.vectors[0], emb.model, limit=cfg["vector_top_k"]
                )
        except Exception:
            embed_failed = True

    rank_lists: list[list[str]] = []
    if fts_ids:
        rank_lists.append(fts_ids)
    if vec_ids:
        rank_lists.append(vec_ids)
    if not rank_lists:
        # Metadata/time-scoped fallback when query tokens don't match lexically.
        ordered_ids = [str(r["id"]) for r in eligible[:cfg["max_recall_items"]]]
    else:
        rrf_k = settings()["multiturn"]["rrf_k"]
        fused = rrf_fuse(rank_lists, k=rrf_k)
        by_id_meta = {str(r["id"]): r for r in eligible}
        # Tie-break equal RRF scores deterministically by recency descending, then ID.
        fused.sort(key=lambda kv: (-kv[1], -by_id_meta[kv[0]]["created_at"].timestamp(), kv[0]))
        ordered_ids = [mid for mid, _score in fused[:cfg["max_recall_items"]]]

    # L09: Hydrate and re-check active status, owner, suppression, and token budget.
    hydrated = memory_repo.hydrate_memories(conn, scope.learner_id, ordered_ids)
    selected: list[dict] = []
    seen_content: set[str] = set()
    used_tokens = 0
    for mem in hydrated:
        norm = mem["content"].strip().casefold()
        if norm in seen_content:
            continue
        cost = estimate_tokens(mem["content"]) + 20
        if len(selected) >= cfg["max_recall_items"] or used_tokens + cost > cfg["recall_token_budget"]:
            continue
        seen_content.add(norm)
        selected.append(mem)
        used_tokens += cost
    return (selected, embed_failed)


# ---- Remember (R01-R08) ------------------------------------------------------------------------

def process_remember_job(
    conn,
    gw: Gateway,
    job: dict,
    *,
    vector_fn: VectorFn | None = None,
) -> dict:
    """R02-R08: Extract, validate, dedupe, optionally embed, and atomically commit Long Memory."""
    learner_id = int(job["learner_id"])
    learner = learners_repo.get(conn, learner_id)
    if not learner or not learner["active"]:
        return {"status": "skipped", "reason": "learner_inactive"}
    if consent_repo.active(conn, learner_id, "personalization") is None:
        return {"status": "skipped", "reason": "no_consent"}
    current_epoch = memory_repo.get_memory_epoch(conn, learner_id)
    if int(job["expected_epoch"]) != current_epoch:
        return {"status": "skipped", "reason": "stale_epoch"}

    payload = job.get("payload") or {}
    session_id = job.get("session_id")
    module_id = payload.get("module_id")
    msg_ids = [int(i) for i in (payload.get("source_message_ids") or [])]
    if not msg_ids:
        return {"status": "skipped", "reason": "no_source_messages"}

    rows = conn.execute(
        """select cm.id, cm.role, cm.text from chat_message cm
           join chat_session cs on cs.id = cm.session_id
           where cs.learner_pid = %s and cm.id = any(%s) and cm.role = 'user'
             and not exists (select 1 from memory_suppression where source_message_id=cm.id)
           order by cm.id asc""",
        (learner["pseudonym_id"], msg_ids),
    ).fetchall()
    if not rows:
        return {"status": "skipped", "reason": "sources_missing"}

    allowed_ids = {int(r["id"]) for r in rows}
    existing = memory_repo.list_active_memories(conn, learner_id, limit=25)
    alias_to_uuid = {f"M{i + 1}": str(m["id"]) for i, m in enumerate(existing)}
    valid_uuids = set(alias_to_uuid.values())
    existing_view = [
        {
            "memory_id": f"M{i + 1}",
            "memory_type": m["memory_type"],
            "semantic_key": m["semantic_key"],
            "content": clean(m["content"]),
        }
        for i, m in enumerate(existing)
    ]
    user_block = "\n".join(f"[{r['id']}] {clean(r['text'])}" for r in rows)
    extract_prompt = (
        f"UserMessages:\n{user_block}\n\n"
        f"ExistingActiveMemories:\n{clean(json.dumps(existing_view, ensure_ascii=False))}"
    )
    try:
        res = gw.complete(
            "memory_extract",
            _prompt("memory_extract_v1"),
            [{"role": "user", "content": extract_prompt}],
            settings()["prompt_versions"]["memory_extract"],
        )
    except GatewayError:
        return {"status": "failed", "reason": "extractor_error"}

    parsed = _parse_json(res.text)
    if not parsed or not isinstance(parsed.get("candidates"), list):
        return {"status": "skipped", "reason": "no_candidates"}

    results = []
    for idx, cand in enumerate(parsed["candidates"]):
        if not isinstance(cand, dict):
            continue
        mtype = cand.get("memory_type")
        purpose = cand.get("purpose") or TYPE_TO_PURPOSE.get(mtype, "")
        sem_key = str(cand.get("semantic_key") or "").strip()[:120]
        content = str(cand.get("content") or "").strip()[:400]
        op = cand.get("operation", "create")
        raw_sup = cand.get("supersedes_id")
        if isinstance(raw_sup, str):
            raw_sup_s = raw_sup.strip()
            supersedes_id = alias_to_uuid.get(raw_sup_s) or (raw_sup_s if raw_sup_s in valid_uuids else None)
        else:
            supersedes_id = None
        src_ids = [int(i) for i in (cand.get("source_message_ids") or []) if isinstance(i, int) and i in allowed_ids]

        # R04: Strict schema, provenance, and PII validation.
        if mtype not in ALLOWED_MEMORY_TYPES or purpose not in ALLOWED_PURPOSES:
            continue
        if not sem_key or not content or not src_ids or clean(content) != content:
            continue
        if op == "noop":
            results.append({"operation": "noop", "semantic_key": sem_key})
            continue
        if op not in ("create", "supersede"):
            continue

        # R05/R06: Check existing active memories of same key to avoid duplicates.
        matches = memory_repo.find_matching_memories(conn, learner_id, memory_type=mtype, semantic_key=sem_key, limit=5)
        if op == "create" and any(m["content"].strip().casefold() == content.casefold() for m in matches):
            results.append({"operation": "noop", "semantic_key": sem_key})
            continue
        if op == "supersede" and not supersedes_id:
            if matches:
                supersedes_id = str(matches[0]["id"])
            else:
                op = "create"

        # R07: Optional embedding; failure degrades to pending_index without losing text.
        vec: list[float] | None = None
        model_id = "bge-m3"
        if vector_fn is not None:
            try:
                vec, model_id = vector_fn(content)
            except Exception:
                vec = None
        elif hasattr(gw, "embed"):
            try:
                emb = gw.embed([content])
                if emb and emb.vectors:
                    vec = emb.vectors[0]
                    model_id = emb.model
            except Exception:
                vec = None

        idem = f"{job['idempotency_key']}:{idx}"
        outcome, row = memory_repo.commit_memory_mutation(
            conn,
            learner_id=learner_id,
            learner_pid=learner["pseudonym_id"],
            expected_epoch=int(job["expected_epoch"]),
            memory_type=mtype,
            purpose=purpose,
            module_id=module_id,
            semantic_key=sem_key,
            content=content,
            source_session_id=session_id,
            source_message_ids=src_ids,
            operation=op,
            supersedes_id=supersedes_id,
            idempotency_key=idem,
            embedding=vec,
            model_id=model_id,
        )
        results.append({"operation": outcome, "memory_id": str(row["id"]) if row else None})

    return {"status": "done", "mutations": results}


# ---- Forget & Cleanup (F01-F05) ----------------------------------------------------------------

def forget_memory(
    conn,
    learner_id: int,
    learner_pid: str,
    *,
    memory_id: str | None = None,
    topic: str | None = None,
    all_memories: bool = False,
    mode: str = "revoked",
) -> dict:
    """F01-F03: Synchronously revoke/delete memory in requested scope and enqueue cleanup."""
    return memory_repo.revoke_memories(
        conn,
        learner_id,
        learner_pid,
        memory_id=memory_id,
        topic=topic,
        all_memories=all_memories,
        mode=mode,
    )


def process_cleanup_job(conn, gw: Gateway | None, job: dict) -> dict:
    """F04-F05: Remove derived vectors/indexes, skip stale jobs, rebuild summaries without deleted items."""
    from app.chat.session_summary import run_incremental_summary

    learner_id = int(job["learner_id"])
    learner = learners_repo.get(conn, learner_id)
    if not learner:
        return {"status": "skipped", "reason": "learner_missing"}
    cleaned_idx = memory_repo.cleanup_revoked_indexes(conn, learner_id)
    current_epoch = memory_repo.get_memory_epoch(conn, learner_id)
    skipped_jobs = memory_repo.skip_stale_outbox_jobs(conn, learner_id, current_epoch)

    payload = job.get("payload") or {}
    affected_sessions = [int(s) for s in (payload.get("affected_sessions") or [])]
    suppressed_msgs = {int(m) for m in (payload.get("suppressed_message_ids") or [])}
    rebuilt = 0
    if (gw is not None and affected_sessions and learner["active"]
            and consent_repo.has_current_service_consent(conn, learner_id, settings()["consent"]["version"])):
        for sid in affected_sessions:
            sess = conn.execute("select id, module_id from chat_session where id = %s", (sid,)).fetchone()
            if not sess:
                continue
            scope = MemoryScope(
                learner_id=learner_id,
                learner_pid=learner["pseudonym_id"],
                session_id=sid,
                module_id=sess["module_id"],
                corpus_version=settings()["corpus_version"],
                in_session_allowed=True,
                cross_session_allowed=False,
                personalization_allowed=False,
                consent_epoch=current_epoch,
            )
            if run_incremental_summary(conn, gw, scope, force=True, exclude_message_ids=suppressed_msgs):
                rebuilt += 1
    return {
        "status": "done",
        "cleaned_indexes": cleaned_idx,
        "skipped_jobs": skipped_jobs,
        "rebuilt_summaries": rebuilt,
    }

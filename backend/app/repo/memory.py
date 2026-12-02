"""Persistence for Hierarchical Adaptive Memory and Multi-turn DialogueState."""
import hashlib
import json
import re
import uuid
from datetime import datetime
from psycopg.types.json import Jsonb

from app.repo import turns
from app.text import unaccent

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _key_hash(semantic_key: str) -> str:
    return hashlib.sha256(semantic_key.strip().casefold().encode("utf-8")).hexdigest()


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tsquery(query: str) -> str:
    tokens = list(dict.fromkeys(_TOKEN_RE.findall(f"{query} {unaccent(query)}".lower())))
    return " | ".join(tokens)


# ---- DialogueState -----------------------------------------------------------------------------

def get_dialogue_state(conn, session_id: int) -> dict | None:
    return conn.execute("select * from dialogue_state where session_id = %s", (session_id,)).fetchone()


def upsert_dialogue_state(
    conn,
    session_id: int,
    *,
    active_topic: str | None = None,
    active_entities: list[str] | None = None,
    last_answer_message_id: int | None = None,
    last_passage_ids: list[str] | None = None,
    last_corpus_version: str | None = None,
    pending_clarification: dict | None = None,
    clear_pending: bool = False,
) -> dict:
    existing = get_dialogue_state(conn, session_id)
    topic = active_topic if active_topic is not None else (existing["active_topic"] if existing else None)
    entities = active_entities if active_entities is not None else (existing["active_entities"] if existing else [])
    ans_id = last_answer_message_id if last_answer_message_id is not None else (
        existing["last_answer_message_id"] if existing else None
    )
    passages = last_passage_ids if last_passage_ids is not None else (
        existing["last_passage_ids"] if existing else []
    )
    corpus_v = last_corpus_version if last_corpus_version is not None else (
        existing["last_corpus_version"] if existing else None
    )
    pending = None if clear_pending else (
        pending_clarification if pending_clarification is not None else (
            existing["pending_clarification"] if existing else None
        )
    )
    return conn.execute(
        """insert into dialogue_state
             (session_id, version, active_topic, active_entities, last_answer_message_id,
              last_passage_ids, last_corpus_version, pending_clarification, updated_at)
           values (%s, 1, %s, %s, %s, %s, %s, %s, now())
           on conflict (session_id) do update set
             version = dialogue_state.version + 1,
             active_topic = excluded.active_topic,
             active_entities = excluded.active_entities,
             last_answer_message_id = excluded.last_answer_message_id,
             last_passage_ids = excluded.last_passage_ids,
             last_corpus_version = excluded.last_corpus_version,
             pending_clarification = excluded.pending_clarification,
             updated_at = now()
           returning *""",
        (session_id, topic, Jsonb(entities), ans_id, passages, corpus_v,
         None if pending is None else Jsonb(pending)),
    ).fetchone()


# ---- Session Summary ---------------------------------------------------------------------------

def get_latest_valid_summary(conn, session_id: int) -> dict | None:
    return conn.execute(
        """select * from session_summary
           where session_id = %s and valid = true
           order by version desc limit 1""",
        (session_id,),
    ).fetchone()


def get_max_summary_version(conn, session_id: int) -> int:
    row = conn.execute(
        "select coalesce(max(version), 0) as v from session_summary where session_id = %s",
        (session_id,),
    ).fetchone()
    return int(row["v"])


def commit_summary_cas(
    conn,
    session_id: int,
    expected_version: int,
    covered_until_message_id: int,
    structured_summary: dict,
    provenance_message_ids: list[int],
    token_count: int,
    consent_epoch: int,
    compaction_rounds: int,
) -> dict | None:
    """Atomically store a new summary version only if no newer version was committed first."""
    owner = conn.execute("""select l.id from learner l join chat_session s on s.learner_pid=l.pseudonym_id
                            where s.id=%s""", (session_id,)).fetchone()
    if not owner:
        return None
    turns.lock_learner(conn, owner["id"])
    if get_memory_epoch(conn, owner["id"]) != consent_epoch:
        return None
    conn.execute("select pg_advisory_xact_lock(71104, %s)", (session_id,))
    current_max = get_max_summary_version(conn, session_id)
    if current_max != expected_version:
        return None
    new_version = expected_version + 1
    row = conn.execute(
        """insert into session_summary
             (session_id, version, covered_until_message_id, structured_summary, provenance_message_ids,
              token_count, consent_epoch, valid, compaction_rounds)
           values (%s, %s, %s, %s, %s, %s, %s, true, %s)
           on conflict (session_id, version) do nothing
           returning *""",
        (session_id, new_version, covered_until_message_id, Jsonb(structured_summary),
         provenance_message_ids, token_count, consent_epoch, compaction_rounds),
    ).fetchone()
    return row


def invalidate_summaries(conn, session_id: int | None = None, *, learner_pid: str | None = None) -> int:
    if session_id is not None:
        cur = conn.execute(
            "update session_summary set valid = false where session_id = %s and valid = true",
            (session_id,),
        )
        return cur.rowcount
    if learner_pid is not None:
        cur = conn.execute(
            """update session_summary ss set valid = false
               from chat_session cs
               where cs.id = ss.session_id and cs.learner_pid = %s and ss.valid = true""",
            (learner_pid,),
        )
        return cur.rowcount
    return 0


def committed_messages_for_session(conn, session_id: int, after_message_id: int = 0, before_message_id: int | None = None) -> list[dict]:
    return conn.execute(
        """select id, session_id, role, text, state, citations, created_at
           from chat_message cm
           where session_id = %s and id > %s and (%s::bigint is null or id < %s)
             and not exists (select 1 from memory_suppression ms where ms.source_message_id = cm.id)
             and (role = 'user' or state in ('answered', 'needs_clarification', 'insufficient_evidence', 'declined'))
           order by id asc""",
        (session_id, after_message_id, before_message_id, before_message_id),
    ).fetchall()


# ---- Epoch & Long Memory -----------------------------------------------------------------------

def get_memory_epoch(conn, learner_id: int) -> int:
    row = conn.execute(
        "select memory_epoch from learner_memory_state where learner_id = %s",
        (learner_id,),
    ).fetchone()
    return int(row["memory_epoch"]) if row else 1


def bump_memory_epoch(conn, learner_id: int) -> int:
    turns.lock_learner(conn, learner_id)
    row = conn.execute(
        """insert into learner_memory_state (learner_id, memory_epoch, updated_at)
           values (%s, 2, now())
           on conflict (learner_id) do update set
             memory_epoch = learner_memory_state.memory_epoch + 1,
             updated_at = now()
           returning memory_epoch""",
        (learner_id,),
    ).fetchone()
    return int(row["memory_epoch"])


def is_suppressed(conn, learner_id: int, source_message_ids: list[int], semantic_key: str, epoch: int) -> bool:
    k_hash = _key_hash(semantic_key)
    row = conn.execute(
        """select 1 from memory_suppression
           where learner_id = %s
             and (
               (scope = 'all' and epoch > %s)
               or (scope = 'semantic_key' and semantic_key_hash = %s)
               or (scope = 'message' and source_message_id = any(%s))
             )
           limit 1""",
        (learner_id, epoch, k_hash, source_message_ids or [-1]),
    ).fetchone()
    return row is not None


def search_eligible_memories(
    conn,
    learner_id: int,
    *,
    module_id: str | None = None,
    purposes: list[str] | None = None,
    memory_types: list[str] | None = None,
    time_from: datetime | None = None,
    time_to: datetime | None = None,
    limit: int = 50,
) -> list[dict]:
    clauses = [
        "m.learner_id = %s",
        "m.status = 'active'",
        "(m.expires_at is null or m.expires_at > now())",
        """not exists (
            select 1 from memory_suppression s
            where s.learner_id = m.learner_id
              and (
                (s.scope = 'all' and s.epoch > m.consent_epoch)
                or (s.scope = 'semantic_key' and s.semantic_key_hash = encode(sha256(convert_to(lower(trim(m.semantic_key)), 'UTF8')), 'hex'))
                or (s.scope = 'message' and s.source_message_id = any(m.source_message_ids))
              )
        )""",
    ]
    params: list = [learner_id]
    if module_id is not None:
        clauses.append("(m.module_id is null or m.module_id = %s)")
        params.append(module_id)
    if purposes:
        clauses.append("m.purpose = any(%s)")
        params.append(purposes)
    if memory_types:
        clauses.append("m.memory_type = any(%s)")
        params.append(memory_types)
    if time_from is not None:
        clauses.append("m.created_at >= %s")
        params.append(time_from)
    if time_to is not None:
        clauses.append("m.created_at <= %s")
        params.append(time_to)
    params.append(limit)
    where = " and ".join(clauses)
    return conn.execute(
        f"""select m.* from learner_memory m
            where {where}
            order by m.created_at desc, m.id desc
            limit %s""",
        params,
    ).fetchall()


def fts_rank_memories(conn, eligible_ids: list[uuid.UUID], query: str, limit: int = 10) -> list[str]:
    if not eligible_ids:
        return []
    tsq = _tsquery(query)
    if not tsq:
        return []
    rows = conn.execute(
        """select id::text as id
           from learner_memory
           where id = any(%s::uuid[]) and search_tsv @@ to_tsquery('simple', %s)
           order by ts_rank_cd(search_tsv, to_tsquery('simple', %s), 1) desc, created_at desc, id desc
           limit %s""",
        ([str(i) for i in eligible_ids], tsq, tsq, limit),
    ).fetchall()
    return [r["id"] for r in rows]


def vector_rank_memories(
    conn,
    eligible_ids: list[uuid.UUID],
    vector: list[float],
    model_id: str,
    limit: int = 10,
) -> list[str]:
    if not eligible_ids or not vector:
        return []
    vec_literal = json.dumps(vector)
    rows = conn.execute(
        """select mi.memory_id::text as id
           from memory_index mi
           join learner_memory m on m.id = mi.memory_id
           where mi.memory_id = any(%s::uuid[])
             and mi.index_status = 'ready'
             and mi.model_id = %s
             and mi.embedding is not null
             and vector_dims(mi.embedding) = %s
             and (1 - (mi.embedding <=> %s::vector)) > 0
           order by mi.embedding <=> %s::vector, mi.memory_id
           limit %s""",
        ([str(i) for i in eligible_ids], model_id, len(vector), vec_literal, vec_literal, limit),
    ).fetchall()
    return [r["id"] for r in rows]


def hydrate_memories(conn, learner_id: int, memory_ids: list[str]) -> list[dict]:
    if not memory_ids:
        return []
    rows = conn.execute(
        """select m.*
           from learner_memory m
           where m.learner_id = %s
             and m.id = any(%s::uuid[])
             and m.status = 'active'
             and (m.expires_at is null or m.expires_at > now())
             and not exists (
                 select 1 from memory_suppression s
                 where s.learner_id = m.learner_id
                   and (
                     (s.scope = 'all' and s.epoch > m.consent_epoch)
                     or (s.scope = 'semantic_key' and s.semantic_key_hash = encode(sha256(convert_to(lower(trim(m.semantic_key)), 'UTF8')), 'hex'))
                     or (s.scope = 'message' and s.source_message_id = any(m.source_message_ids))
                   )
             )""",
        (learner_id, memory_ids),
    ).fetchall()
    by_id = {str(r["id"]): r for r in rows}
    return [by_id[mid] for mid in memory_ids if mid in by_id]


def list_active_memories(conn, learner_id: int, limit: int = 100) -> list[dict]:
    return search_eligible_memories(conn, learner_id, limit=limit)


def find_matching_memories(
    conn,
    learner_id: int,
    *,
    memory_type: str | None = None,
    semantic_key: str | None = None,
    limit: int = 10,
) -> list[dict]:
    clauses = ["learner_id = %s", "status = 'active'"]
    params: list = [learner_id]
    if memory_type:
        clauses.append("memory_type = %s")
        params.append(memory_type)
    if semantic_key:
        clauses.append("lower(trim(semantic_key)) = lower(trim(%s))")
        params.append(semantic_key)
    params.append(limit)
    return conn.execute(
        f"select * from learner_memory where {' and '.join(clauses)} order by created_at desc limit %s",
        params,
    ).fetchall()


def commit_memory_mutation(
    conn,
    *,
    learner_id: int,
    learner_pid: str,
    expected_epoch: int,
    memory_type: str,
    purpose: str,
    module_id: str | None,
    semantic_key: str,
    content: str,
    source_session_id: int | None,
    source_message_ids: list[int],
    operation: str,
    supersedes_id: str | None = None,
    idempotency_key: str | None = None,
    embedding: list[float] | None = None,
    model_id: str = "bge-m3",
    expires_at: datetime | None = None,
) -> tuple[str, dict | None]:
    """Commit create/supersede atomically under learner lock, checking epoch, suppression, and idempotency."""
    turns.lock_learner(conn, learner_id)
    current_epoch = get_memory_epoch(conn, learner_id)
    if current_epoch != expected_epoch:
        return ("stale_epoch", None)
    if idempotency_key:
        dup = conn.execute(
            "select * from learner_memory where learner_id = %s and idempotency_key = %s",
            (learner_id, idempotency_key),
        ).fetchone()
        if dup:
            return ("duplicate", dup)
    if is_suppressed(conn, learner_id, source_message_ids, semantic_key, current_epoch):
        return ("suppressed", None)
    if not source_message_ids:
        return ("missing_provenance", None)
    valid_msgs = conn.execute(
        """select cm.id from chat_message cm
           join chat_session cs on cs.id = cm.session_id
           where cs.learner_pid = %s and cm.id = any(%s)""",
        (learner_pid, source_message_ids),
    ).fetchall()
    if len({r["id"] for r in valid_msgs}) != len(set(source_message_ids)):
        return ("source_missing", None)

    new_version = 1
    supersedes_uuid = None
    if operation == "supersede" and supersedes_id:
        try:
            validated_sup = str(uuid.UUID(str(supersedes_id)))
        except ValueError:
            validated_sup = None
        old = (
            conn.execute(
                "select * from learner_memory where id = %s::uuid and learner_id = %s for update",
                (validated_sup, learner_id),
            ).fetchone()
            if validated_sup
            else None
        )
        if old and old["status"] == "active":
            conn.execute(
                "update learner_memory set status = 'superseded', updated_at = now() where id = %s::uuid",
                (validated_sup,),
            )
            conn.execute(
                "update memory_index set index_status = 'invalidated', embedding = null, updated_at = now() where memory_id = %s::uuid",
                (validated_sup,),
            )
            new_version = int(old["version"]) + 1
            supersedes_uuid = str(old["id"])

    mem_id = uuid.uuid4()
    row = conn.execute(
        """insert into learner_memory
             (id, learner_id, memory_type, purpose, module_id, semantic_key, content, content_unaccented,
              source_session_id, source_message_ids, status, version, consent_epoch, supersedes_id,
              idempotency_key, expires_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'active', %s, %s, %s::uuid, %s, %s)
           returning *""",
        (mem_id, learner_id, memory_type, purpose, module_id, semantic_key, content, unaccent(content),
         source_session_id, source_message_ids, new_version, current_epoch, supersedes_uuid,
         idempotency_key, expires_at),
    ).fetchone()

    idx_status = "ready" if embedding else "pending_index"
    vec_literal = json.dumps(embedding) if embedding else None
    conn.execute(
        """insert into memory_index (memory_id, text_hash, model_id, embedding, index_status, updated_at)
           values (%s, %s, %s, %s::vector, %s, now())
           on conflict (memory_id) do update set
             text_hash = excluded.text_hash,
             model_id = excluded.model_id,
             embedding = excluded.embedding,
             index_status = excluded.index_status,
             updated_at = now()""",
        (mem_id, _text_hash(content), model_id, vec_literal, idx_status),
    )
    return ("created" if operation == "create" else "superseded", row)


# ---- Forget, Suppression, Cleanup & Outbox -----------------------------------------------------

def revoke_memories(
    conn,
    learner_id: int,
    learner_pid: str,
    *,
    memory_id: str | None = None,
    topic: str | None = None,
    all_memories: bool = False,
    mode: str = "revoked",
) -> dict:
    """Synchronously revoke/delete targeted memories, bump epoch, record suppression, and enqueue cleanup."""
    if mode not in ("revoked", "deleted"):
        raise ValueError(f"invalid forget mode: {mode}")
    new_epoch = bump_memory_epoch(conn, learner_id)

    targets: list[dict] = []
    if all_memories:
        targets = conn.execute(
            """select id, semantic_key, source_session_id, source_message_ids
               from learner_memory
               where learner_id = %s and status in ('active', 'archived', 'superseded')""",
            (learner_id,),
        ).fetchall()
    elif memory_id:
        targets = conn.execute(
            """select id, semantic_key, source_session_id, source_message_ids
               from learner_memory
               where learner_id = %s and id = %s::uuid and status in ('active', 'archived', 'superseded')""",
            (learner_id, memory_id),
        ).fetchall()
    elif topic:
        pattern = topic.strip()
        targets = conn.execute(
            """select id, semantic_key, source_session_id, source_message_ids
               from learner_memory
               where learner_id = %s and status in ('active', 'archived', 'superseded')
                 and (strpos(lower(semantic_key), lower(%s)) > 0 or strpos(lower(content), lower(%s)) > 0
                      or strpos(lower(content_unaccented), lower(%s)) > 0)""",
            (learner_id, pattern, pattern, unaccent(pattern)),
        ).fetchall()

    target_ids = [str(r["id"]) for r in targets]
    if target_ids:
        conn.execute(
            """update learner_memory set status = %s, updated_at = now()
               where learner_id = %s and id = any(%s::uuid[])""",
            (mode, learner_id, target_ids),
        )
        conn.execute(
            """update memory_index set index_status = 'invalidated', embedding = null, updated_at = now()
               where memory_id = any(%s::uuid[])""",
            (target_ids,),
        )

    affected_sessions: set[int] = set()
    suppressed_msg_ids: set[int] = set()
    if all_memories:
        conn.execute(
            "insert into memory_suppression (learner_id, scope, epoch) values (%s, 'all', %s)",
            (learner_id, new_epoch),
        )
        invalidate_summaries(conn, learner_pid=learner_pid)
    for row in targets:
        if row["source_session_id"]:
            affected_sessions.add(int(row["source_session_id"]))
        suppressed_msg_ids.update(row["source_message_ids"] or [])
        if not all_memories:
            conn.execute(
                """insert into memory_suppression (learner_id, semantic_key_hash, scope, epoch)
                   values (%s, %s, 'semantic_key', %s)""",
                (learner_id, _key_hash(row["semantic_key"]), new_epoch),
            )
    if suppressed_msg_ids:
        dependent_rows = conn.execute(
            """select reply.id from chat_message source
               join chat_session s on s.id = source.session_id
               join chat_message reply on reply.session_id = source.session_id
                and reply.id > source.id and reply.role = 'assistant'
               where source.id = any(%s) and s.learner_pid = %s
                 and reply.id < coalesce((select min(next.id) from chat_message next
                         where next.session_id=source.session_id and next.role='user' and next.id>source.id), 2147483647)""",
            (list(suppressed_msg_ids), learner_pid),
        ).fetchall()
        suppressed_msg_ids.update(row["id"] for row in dependent_rows)
        conn.execute("""insert into memory_suppression (learner_id, source_message_id, scope, epoch)
                        select %s, id, 'message', %s from unnest(%s::int[]) as t(id)""",
                     (learner_id, new_epoch, list(suppressed_msg_ids)))
    for sid in affected_sessions:
        invalidate_summaries(conn, session_id=sid)
    if all_memories:
        conn.execute("delete from dialogue_state where session_id in (select id from chat_session where learner_pid=%s)",
                     (learner_pid,))
    elif affected_sessions:
        conn.execute("delete from dialogue_state where session_id=any(%s)", (list(affected_sessions),))

    conn.execute(
        """update memory_outbox set status = 'skipped', processed_at = now()
           where learner_id = %s and job_type = 'remember' and status = 'pending' and expected_epoch < %s""",
        (learner_id, new_epoch),
    )

    cleanup_key = f"cleanup:{learner_id}:{new_epoch}:{uuid.uuid4()}"
    enqueue_memory_job(
        conn,
        job_type="cleanup",
        learner_id=learner_id,
        session_id=None,
        turn_id=None,
        idempotency_key=cleanup_key,
        expected_epoch=new_epoch,
        payload={
            "mode": mode,
            "all_memories": all_memories,
            "affected_sessions": sorted(affected_sessions),
            "suppressed_message_ids": sorted(suppressed_msg_ids),
            "target_count": len(target_ids),
        },
    )

    conn.execute(
        """insert into audit_log (actor_type, actor_id, action, target, details)
           values ('learner', %s, 'memory_forget', %s, %s)""",
        (learner_pid, "all" if all_memories else (memory_id or "topic"),
         Jsonb({"mode": mode, "revoked_count": len(target_ids), "epoch": new_epoch})),
    )
    return {"revoked_count": len(target_ids), "new_epoch": new_epoch, "mode": mode}


def cleanup_revoked_indexes(conn, learner_id: int) -> int:
    cur = conn.execute(
        """delete from memory_index mi
           using learner_memory m
           where mi.memory_id = m.id
             and m.learner_id = %s
             and m.status in ('revoked', 'deleted', 'superseded')""",
        (learner_id,),
    )
    return cur.rowcount


def skip_stale_outbox_jobs(conn, learner_id: int, current_epoch: int) -> int:
    cur = conn.execute(
        """update memory_outbox
           set status = 'skipped', processed_at = now()
           where learner_id = %s and job_type = 'remember' and status = 'pending' and expected_epoch < %s""",
        (learner_id, current_epoch),
    )
    return cur.rowcount


def enqueue_memory_job(
    conn,
    *,
    job_type: str,
    learner_id: int,
    session_id: int | None,
    turn_id: uuid.UUID | str | None,
    idempotency_key: str,
    expected_epoch: int,
    payload: dict | None = None,
) -> dict | None:
    return conn.execute(
        """insert into memory_outbox
             (job_type, learner_id, session_id, turn_id, idempotency_key, expected_epoch, payload)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (idempotency_key) do nothing
           returning *""",
        (job_type, learner_id, session_id, str(turn_id) if turn_id else None,
         idempotency_key, expected_epoch, Jsonb(payload or {})),
    ).fetchone()

"""Acceptance tests LM01-LM04, SS01-SS04, RF01-RF06, SYS01-SYS02 and /v1/memory APIs."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.chat.long_memory import (
    forget_memory,
    process_cleanup_job,
    process_remember_job,
    recall_memories,
    validate_recall_request,
)
from app.chat.memory_scope import resolve_scope
from app.chat.pipeline import INSUFFICIENT_COPY, run_multiturn_turn
from app.chat.session_summary import (
    build_base_context,
    compose_context_snapshot,
    run_incremental_summary,
    validate_summary,
)
from app.config import settings
from app.gateway import FakeGateway, GatewayError
from app.repo import chat as chat_repo
from app.repo import consent as consent_repo
from app.repo import learners as learners_repo
from app.repo import memory as memory_repo
from tests.conftest import birth_dose_json


def _give_all_consents(conn, learner_id: int, now: datetime) -> None:
    ver = settings()["consent"]["version"]
    consent_repo.give(conn, learner_id, "service", ver, now)
    consent_repo.give(conn, learner_id, "personalization", ver, now)


def _new_session(conn, learner_pid: str, now: datetime, module_id: str | None = "g1") -> int:
    return chat_repo.create_session(conn, learner_pid, now, title="Phiên test", module_id=module_id)


def _insert_memory(
    conn,
    learner: dict,
    session_id: int,
    msg_id: int,
    *,
    content: str,
    semantic_key: str,
    memory_type: str = "learning_open_question",
    purpose: str = "cross_session_context",
    created_at: datetime | None = None,
    embedding: list[float] | None = None,
) -> dict:
    epoch = memory_repo.get_memory_epoch(conn, learner["id"])
    status, row = memory_repo.commit_memory_mutation(
        conn,
        learner_id=learner["id"],
        learner_pid=learner["pseudonym_id"],
        expected_epoch=epoch,
        memory_type=memory_type,
        purpose=purpose,
        module_id="g1",
        semantic_key=semantic_key,
        content=content,
        source_session_id=session_id,
        source_message_ids=[msg_id],
        operation="create",
        embedding=embedding,
    )
    assert status == "created" and row is not None
    if created_at is not None:
        conn.execute("update learner_memory set created_at = %s where id = %s", (created_at, row["id"]))
        row = conn.execute("select * from learner_memory where id = %s", (row["id"],)).fetchone()
    return row


# ---- 2.1 Long Memory / Recall (LM01-LM04) -----------------------------------------------------

def test_lm01_cross_session_recall_retrieves_fresh_corpus_without_citing_memory(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    s42 = _new_session(conn, learner["pseudonym_id"], now - timedelta(days=1))
    u128 = chat_repo.add_message(conn, s42, "user", "Tôi chưa hiểu viêm gan B sơ sinh, mai học tiếp", now - timedelta(days=1))
    _insert_memory(
        conn,
        learner,
        s42,
        u128,
        content="Muốn học tiếp vắc xin viêm gan B mũi sơ sinh",
        semantic_key="viem gan b so sinh",
        created_at=now - timedelta(days=1, hours=-1),
    )

    s43 = _new_session(conn, learner["pseudonym_id"], now)
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], s43, "g1", settings()["corpus_version"])
    gw = FakeGateway([
        json.dumps({
            "intent": "need_recall",
            "recall_request": {"query": "học tiếp hôm qua", "time_window": "yesterday", "memory_types": ["learning_open_question"]},
        }),
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm mũi sơ sinh"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
            "active_topic": "viem gan b",
            "active_entities": ["mũi sơ sinh"],
            "memory_source_refs": [],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    outcome, _steps, meta = run_multiturn_turn(conn, gw, scope, "Giải thích tiếp phần hôm qua", now)
    assert outcome.state == "answered"
    assert meta["plan"].recall_used is True
    assert [c["passage_id"] for c in outcome.citations] == ["tc-p02"]
    assert "tc-p02" in outcome.retrieved_ids
    assert all(p.startswith(("tc-", "yhdp:", "dt-")) for p in outcome.retrieved_ids)


def test_lm02_two_open_topics_same_day_triggers_clarification(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    s42 = _new_session(conn, learner["pseudonym_id"], now - timedelta(days=1))
    m1 = chat_repo.add_message(conn, s42, "user", "Hỏi về độ nhạy và giá trị dự báo dương", now - timedelta(days=1))
    _insert_memory(conn, learner, s42, m1, content="Chưa hiểu độ nhạy xét nghiệm", semantic_key="do nhay", created_at=now - timedelta(days=1))
    _insert_memory(conn, learner, s42, m1, content="Chưa hiểu giá trị dự báo dương", semantic_key="gia tri du bao duong", created_at=now - timedelta(days=1))

    s43 = _new_session(conn, learner["pseudonym_id"], now)
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], s43, "g1", settings()["corpus_version"])
    gw = FakeGateway([
        json.dumps({"intent": "need_recall", "recall_request": {"query": "dang dở hôm qua", "time_window": "yesterday"}}),
        json.dumps({
            "intent": "clarification",
            "clarification_question": "Hôm qua bạn đang hỏi dở cả độ nhạy và giá trị dự báo dương. Bạn muốn học tiếp phần nào?",
            "clarification_options": [{"label": "Độ nhạy", "value": "do_nhay"}, {"label": "Giá trị dự báo dương", "value": "ppv"}],
        }),
    ])
    outcome, _steps, _meta = run_multiturn_turn(conn, gw, scope, "Giải thích tiếp phần hôm qua", now)
    assert outcome.state == "needs_clarification"
    assert len(outcome.clarify_options) == 2


def test_lm03_cross_session_recall_blocked_when_personalization_off(conn, learner, clock):
    now = clock()
    ver = settings()["consent"]["version"]
    consent_repo.give(conn, learner["id"], "service", ver, now)  # personalization NOT given
    s42 = _new_session(conn, learner["pseudonym_id"], now - timedelta(days=1))
    m1 = chat_repo.add_message(conn, s42, "user", "Mai học tiếp", now - timedelta(days=1))
    _insert_memory(conn, learner, s42, m1, content="Muốn học tiếp vắc xin viêm gan B", semantic_key="vgb", created_at=now - timedelta(days=1))

    s43 = _new_session(conn, learner["pseudonym_id"], now)
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], s43, "g1", settings()["corpus_version"])
    assert scope.in_session_allowed is True
    assert scope.cross_session_allowed is False
    assert validate_recall_request({"query": "hôm qua"}, scope, now) is None

    gw = FakeGateway([json.dumps({"intent": "need_recall", "recall_request": {"query": "hôm qua"}})])
    outcome, _steps, meta = run_multiturn_turn(conn, gw, scope, "Giải thích tiếp phần hôm qua", now)
    assert outcome.state == "needs_clarification"
    assert meta["plan"].recall_used is False


def test_lm04_strict_learner_isolation_no_cross_learner_recall(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    other_id = learners_repo.create(conn, learners_repo.next_pseudonym(conn), None, "student", "2027-03-15", 0.9, "Khác")
    other = learners_repo.get(conn, other_id)
    _give_all_consents(conn, other_id, now)

    s1 = _new_session(conn, learner["pseudonym_id"], now - timedelta(days=1))
    m1 = chat_repo.add_message(conn, s1, "user", "Học tiếp viêm gan B", now - timedelta(days=1))
    _insert_memory(conn, learner, s1, m1, content="Mục tiêu của learner 1: viêm gan B", semantic_key="vgb", created_at=now - timedelta(days=1))

    s2 = _new_session(conn, other["pseudonym_id"], now)
    scope2 = resolve_scope(conn, other_id, other["pseudonym_id"], s2, "g1", settings()["corpus_version"])
    vreq = validate_recall_request({"query": "viêm gan B", "time_window": "any"}, scope2, now)
    recalled, _ = recall_memories(conn, None, vreq, scope2)
    assert recalled == []


# ---- 2.2 Session Summary & Auto Compact (SS01-SS04) --------------------------------------------

def test_ss01_long_conversation_respects_router_budget_and_keeps_open_questions(conn, learner, clock, monkeypatch):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    monkeypatch.setitem(settings()["memory_management"], "summary_soft_tokens", 120)
    monkeypatch.setitem(settings()["memory_management"], "summary_hard_tokens", 180)
    monkeypatch.setitem(settings()["memory_management"], "router_context_budget", 450)
    monkeypatch.setitem(settings()["memory_management"], "recent_tail_messages", 4)

    sid = _new_session(conn, learner["pseudonym_id"], now)
    mids = []
    for i in range(16):
        uid = chat_repo.add_message(conn, sid, "user", f"Lượt hỏi dài số {i}: " + ("nội dung học tập chi tiết " * 6), now + timedelta(minutes=i))
        aid = chat_repo.add_message(conn, sid, "assistant", f"Trả lời chi tiết số {i}: " + ("giải thích y học dự phòng " * 6), now + timedelta(minutes=i), state="answered")
        mids.extend([uid, aid])

    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], sid, "g1", settings()["corpus_version"])
    summary_payload = {
        "topics_discussed": ["viêm gan B", "tiêm chủng"],
        "concepts_explained": ["mũi sơ sinh 24 giờ"],
        "open_questions": [{"text": "Giá trị dự báo dương", "source_message_id": mids[0]}],
        "learner_statements": [{"text": "Chưa hiểu phần này", "source_message_id": mids[0]}],
        "corrections": [],
    }
    gw = FakeGateway([json.dumps(summary_payload, ensure_ascii=False)])
    committed = run_incremental_summary(conn, gw, scope, force=True)
    assert committed is not None and committed["version"] == 1

    base = build_base_context(conn, scope)
    snap = compose_context_snapshot(base, "Câu hỏi mới nhất?", compacted=True)
    assert snap.total_tokens <= settings()["memory_management"]["router_context_budget"]
    assert any(p.kind == "session_summary" for p in snap.parts)
    assert any("Giá trị dự báo dương" in p.text for p in snap.parts if p.kind == "session_summary")


def test_ss02_pending_summary_falls_back_to_prior_summary_plus_tail_without_duplication(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    m1 = chat_repo.add_message(conn, sid, "user", "Câu 1", now)
    m2 = chat_repo.add_message(conn, sid, "assistant", "Đáp 1", now, state="answered")
    m3 = chat_repo.add_message(conn, sid, "user", "Câu 2", now)
    m4 = chat_repo.add_message(conn, sid, "assistant", "Đáp 2", now, state="answered")

    memory_repo.commit_summary_cas(
        conn, sid, 0, m2,
        {"topics_discussed": ["Chủ đề 1"], "concepts_explained": [], "open_questions": [], "learner_statements": [], "corrections": []},
        [m1], 30, 1, 1,
    )
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], sid, "g1", settings()["corpus_version"])
    base = build_base_context(conn, scope)
    unsummarized_ids = [m["id"] for m in base.all_unsummarized]
    assert unsummarized_ids == [m3, m4]
    assert m1 not in unsummarized_ids and m2 not in unsummarized_ids


def test_ss03_validate_summary_drops_ungrounded_items_without_provenance(conn, learner, clock):
    validated = validate_summary(
        {
            "topics_discussed": ["Độ nhạy"],
            "concepts_explained": ["Khái niệm"],
            "open_questions": [
                {"text": "Hợp lệ", "source_message_id": 10},
                {"text": "Bịa nguồn", "source_message_id": 9999},
            ],
            "learner_statements": [{"text": "Thiếu ID"}],
            "corrections": [],
        },
        allowed_message_ids={10, 11},
        max_tokens=800,
    )
    assert validated is not None
    body, prov = validated
    assert len(body["open_questions"]) == 1
    assert body["open_questions"][0]["source_message_id"] == 10
    assert body["learner_statements"] == []
    assert prov == [10]


def test_ss04_concurrent_summary_cas_prevents_overwrite(conn, learner, clock):
    now = clock()
    sid = _new_session(conn, learner["pseudonym_id"], now)
    m1 = chat_repo.add_message(conn, sid, "user", "A", now)
    m2 = chat_repo.add_message(conn, sid, "user", "B", now)

    v1 = memory_repo.commit_summary_cas(
        conn, sid, 0, m1,
        {"topics_discussed": ["v1"], "concepts_explained": [], "open_questions": [], "learner_statements": [], "corrections": []},
        [m1], 20, 1, 1,
    )
    assert v1 is not None and v1["version"] == 1
    # Stale writer expecting version=0 is rejected cleanly.
    conflict = memory_repo.commit_summary_cas(
        conn, sid, 0, m2,
        {"topics_discussed": ["stale"], "concepts_explained": [], "open_questions": [], "learner_statements": [], "corrections": []},
        [m2], 20, 1, 1,
    )
    assert conflict is None
    latest = memory_repo.get_latest_valid_summary(conn, sid)
    assert latest["version"] == 1 and latest["covered_until_message_id"] == m1


# ---- 2.3 Remember & Forget (RF01-RF06) ---------------------------------------------------------

def test_rf01_remember_stores_provenance_without_mastery_inference(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid = chat_repo.add_message(conn, sid, "user", "Mai tôi muốn học tiếp giá trị dự báo dương", now)
    job = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-rf01", expected_epoch=1, payload={"module_id": "g1", "source_message_ids": [uid]},
    )
    gw = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_open_question",
            "purpose": "cross_session_context",
            "semantic_key": "gia tri du bao duong",
            "content": "Muốn học tiếp giá trị dự báo dương",
            "source_message_ids": [uid],
            "operation": "create",
        }]
    }, ensure_ascii=False)])
    res = process_remember_job(conn, gw, job)
    assert res["status"] == "done" and res["mutations"][0]["operation"] == "created"
    active = memory_repo.list_active_memories(conn, learner["id"])
    assert len(active) == 1
    assert active[0]["source_message_ids"] == [uid]
    assert conn.execute("select count(*) c from mastery where learner_id = %s", (learner["id"],)).fetchone()["c"] == 0


def test_rf02_duplicate_remember_is_noop(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid1 = chat_repo.add_message(conn, sid, "user", "Tôi thích ví dụ", now)
    _insert_memory(conn, learner, sid, uid1, content="Thích giải thích bằng ví dụ", semantic_key="giai thich vi du", memory_type="learning_preference", purpose="personalization_preference")

    uid2 = chat_repo.add_message(conn, sid, "user", "Tôi thích ví dụ", now)
    job = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-rf02", expected_epoch=memory_repo.get_memory_epoch(conn, learner["id"]),
        payload={"module_id": "g1", "source_message_ids": [uid2]},
    )
    gw = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_preference",
            "purpose": "personalization_preference",
            "semantic_key": "giai thich vi du",
            "content": "Thích giải thích bằng ví dụ",
            "source_message_ids": [uid2],
            "operation": "create",
        }]
    }, ensure_ascii=False)])
    res = process_remember_job(conn, gw, job)
    assert res["mutations"][0]["operation"] == "noop"
    assert len(memory_repo.list_active_memories(conn, learner["id"])) == 1


def test_rf03_topic_switch_omits_from_prompt_without_deleting_active_memory(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid = chat_repo.add_message(conn, sid, "user", "Mục tiêu A", now)
    mem = _insert_memory(conn, learner, sid, uid, content="Đang ôn chủ đề độ nhạy", semantic_key="do nhay")
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], sid, "g1", settings()["corpus_version"])
    base = build_base_context(conn, scope)

    # Topic B: A is omitted from prompt (R09), yet stays active in DB.
    snap_b = compose_context_snapshot(base, "Hỏi về môi trường", [mem], active_topic="môi trường")
    assert str(mem["id"]) in snap_b.omitted_memory_ids
    assert str(mem["id"]) not in snap_b.included_memory_ids
    assert len(memory_repo.list_active_memories(conn, learner["id"])) == 1

    # Return to topic A: A is included again.
    snap_a = compose_context_snapshot(base, "Quay lại độ nhạy", [mem], active_topic="độ nhạy")
    assert str(mem["id"]) in snap_a.included_memory_ids


def test_rf04_preference_correction_supersedes_old_memory(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    u1 = chat_repo.add_message(conn, sid, "user", "Giải thích ngắn thôi", now)
    old = _insert_memory(conn, learner, sid, u1, content="Ưu tiên giải thích ngắn gọn", semantic_key="do dai giai thich", memory_type="learning_preference", purpose="personalization_preference")

    u2 = chat_repo.add_message(conn, sid, "user", "Từ giờ muốn giải thích chi tiết", now)
    job = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-rf04", expected_epoch=memory_repo.get_memory_epoch(conn, learner["id"]),
        payload={"module_id": "g1", "source_message_ids": [u2]},
    )
    gw = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_preference",
            "purpose": "personalization_preference",
            "semantic_key": "do dai giai thich",
            "content": "Ưu tiên giải thích chi tiết",
            "source_message_ids": [u2],
            "operation": "supersede",
            "supersedes_id": str(old["id"]),
        }]
    }, ensure_ascii=False)])
    res = process_remember_job(conn, gw, job)
    assert res["mutations"][0]["operation"] == "superseded"
    active = memory_repo.list_active_memories(conn, learner["id"])
    assert len(active) == 1 and active[0]["content"] == "Ưu tiên giải thích chi tiết"
    old_row = conn.execute("select status from learner_memory where id = %s", (old["id"],)).fetchone()
    assert old_row["status"] == "superseded"


def test_rf05_consent_withdrawal_blocks_inflight_remember_job(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid = chat_repo.add_message(conn, sid, "user", "Mai học tiếp", now)
    job = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-rf05", expected_epoch=1, payload={"module_id": "g1", "source_message_ids": [uid]},
    )
    # Withdraw consent while job is pending.
    consent_repo.withdraw(conn, learner["id"], "personalization", now)
    forget_memory(conn, learner["id"], learner["pseudonym_id"], all_memories=True, mode="revoked")
    res = process_remember_job(conn, FakeGateway([]), job)
    assert res["status"] == "skipped"
    assert memory_repo.list_active_memories(conn, learner["id"]) == []


def test_rf06_forget_cleans_summary_index_and_blocks_recreation(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    u_keep = chat_repo.add_message(conn, sid, "user", "Học về tiêm chủng", now)
    u_del = chat_repo.add_message(conn, sid, "user", "Tôi thích giải thích cực ngắn", now)
    mem = _insert_memory(
        conn, learner, sid, u_del,
        content="Sở thích giải thích cực ngắn",
        semantic_key="giai thich cuc ngan",
        memory_type="learning_preference",
        purpose="personalization_preference",
        embedding=[0.5, 0.5, 0.5],
    )
    memory_repo.commit_summary_cas(
        conn, sid, 0, u_del,
        {"topics_discussed": ["tiêm chủng"], "concepts_explained": [], "open_questions": [],
         "learner_statements": [{"text": "Thích cực ngắn", "source_message_id": u_del}], "corrections": []},
        [u_del], 40, 1, 1,
    )

    f_res = forget_memory(conn, learner["id"], learner["pseudonym_id"], memory_id=str(mem["id"]), mode="deleted")
    assert f_res["revoked_count"] == 1
    assert u_del not in {row["id"] for row in memory_repo.committed_messages_for_session(conn, sid)}

    assert memory_repo.list_active_memories(conn, learner["id"]) == []
    # Summary invalidated immediately.
    assert memory_repo.get_latest_valid_summary(conn, sid) is None

    # Cleanup removes vector index & rebuilds summary without deleted message.
    cleanup_job = conn.execute("select * from memory_outbox where job_type = 'cleanup' order by id desc limit 1").fetchone()
    gw = FakeGateway([json.dumps({
        "topics_discussed": ["tiêm chủng"],
        "concepts_explained": [],
        "open_questions": [],
        "learner_statements": [],
        "corrections": [],
    }, ensure_ascii=False)])
    c_res = process_cleanup_job(conn, gw, cleanup_job)
    assert c_res["cleaned_indexes"] >= 1
    assert conn.execute("select count(*) c from memory_index where memory_id = %s", (mem["id"],)).fetchone()["c"] == 0

    # Suppression prevents re-creating from the same message/semantic key.
    epoch = memory_repo.get_memory_epoch(conn, learner["id"])
    status, _ = memory_repo.commit_memory_mutation(
        conn,
        learner_id=learner["id"],
        learner_pid=learner["pseudonym_id"],
        expected_epoch=epoch,
        memory_type="learning_preference",
        purpose="personalization_preference",
        module_id="g1",
        semantic_key="giai thich cuc ngan",
        content="Sở thích giải thích cực ngắn",
        source_session_id=sid,
        source_message_ids=[u_del],
        operation="create",
    )
    assert status == "suppressed"
    # Audit/suppression never stores the deleted text.
    sup = conn.execute("select * from memory_suppression where learner_id = %s", (learner["id"],)).fetchall()
    assert sup and "cực ngắn" not in json.dumps(sup, default=str)


# ---- System & Failure Cases (SYS01-SYS02) & /v1/memory APIs ------------------------------------

def test_sys01_wrong_memory_does_not_override_corpus_evidence(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    s1 = _new_session(conn, learner["pseudonym_id"], now - timedelta(days=1))
    m1 = chat_repo.add_message(conn, s1, "user", "Hôm qua nhớ nhầm là 72 giờ", now - timedelta(days=1))
    _insert_memory(conn, learner, s1, m1, content="Nhầm: viêm gan B tiêm trong 72 giờ", semantic_key="viem gan b", created_at=now - timedelta(days=1))

    s2 = _new_session(conn, learner["pseudonym_id"], now)
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], s2, "g1", settings()["corpus_version"])
    gw = FakeGateway([
        json.dumps({"intent": "need_recall", "recall_request": {"query": "viêm gan B hôm qua", "time_window": "yesterday"}}),
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn, hours="24 giờ"),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    outcome, _, _ = run_multiturn_turn(conn, gw, scope, "Hỏi lại câu hôm qua", now)
    assert outcome.state == "answered"
    assert "24 giờ" in outcome.text and "72 giờ" not in outcome.text


def test_sys02_embedding_failure_degrades_gracefully_without_losing_memory(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid = chat_repo.add_message(conn, sid, "user", "Học tiếp độ nhạy", now)

    def broken_embed(_text: str):
        raise GatewayError("embedding_down")

    # Remember still persists text as pending_index.
    job = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-sys02", expected_epoch=1, payload={"module_id": "g1", "source_message_ids": [uid]},
    )
    gw = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_open_question",
            "purpose": "cross_session_context",
            "semantic_key": "do nhay",
            "content": "Học tiếp độ nhạy",
            "source_message_ids": [uid],
            "operation": "create",
        }]
    }, ensure_ascii=False)])
    res = process_remember_job(conn, gw, job, vector_fn=broken_embed)
    assert res["mutations"][0]["operation"] == "created"
    idx = conn.execute("select index_status from memory_index").fetchone()
    assert idx["index_status"] == "pending_index"

    # Recall degrades to FTS/metadata and signals embed_failed=True.
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], sid, "g1", settings()["corpus_version"])
    vreq = validate_recall_request({"query": "độ nhạy", "time_window": "any"}, scope, now)
    recalled, embed_failed = recall_memories(conn, None, vreq, scope, vector_fn=broken_embed)
    assert embed_failed is True and len(recalled) == 1


def test_memory_api_endpoints_and_consent_withdrawal(api, conn, learner, learner_api, tokens_for_new_learner, clock):
    now = clock()
    consent_repo.give(conn, learner["id"], "personalization", settings()["consent"]["version"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    uid = chat_repo.add_message(conn, sid, "user", "Mục tiêu API", now)
    mem = _insert_memory(conn, learner, sid, uid, content="Ghi nhớ qua API", semantic_key="api goal")
    conn.commit()

    # GET /v1/memory returns active memory
    r = learner_api.get("/v1/memory")
    assert r.status_code == 200 and len(r.json()["items"]) == 1
    assert r.json()["items"][0]["id"] == str(mem["id"])

    # Another learner cannot delete this memory (404)
    other_headers = tokens_for_new_learner()
    r_other = api.delete(f"/v1/memory/{mem['id']}", headers=other_headers)
    assert r_other.status_code == 404

    # POST /v1/memory/forget by topic revokes it
    r_forget = learner_api.post("/v1/memory/forget", json={"topic": "API"})
    assert r_forget.status_code == 200 and r_forget.json()["revoked_count"] == 1
    assert learner_api.get("/v1/memory").json()["items"] == []

    # Re-create from a new message and verify DELETE /v1/consent?kind=personalization revokes all synchronously
    uid2 = chat_repo.add_message(conn, sid, "user", "Mục tiêu API 2", now)
    mem2 = _insert_memory(conn, learner, sid, uid2, content="Ghi nhớ thứ hai", semantic_key="api goal 2")
    conn.commit()
    assert len(learner_api.get("/v1/memory").json()["items"]) == 1
    r_w = learner_api.delete("/v1/consent", params={"kind": "personalization"})
    assert r_w.status_code == 200 and r_w.json()["personalization_given_at"] is None
    assert learner_api.get("/v1/memory").json()["items"] == []
    row2 = conn.execute("select status from learner_memory where id = %s", (mem2["id"],)).fetchone()
    assert row2["status"] == "revoked"


def test_remember_resolves_alias_and_ignores_redacted_supersedes_id(conn, learner, clock):
    now = clock()
    _give_all_consents(conn, learner["id"], now)
    sid = _new_session(conn, learner["pseudonym_id"], now)
    u1 = chat_repo.add_message(conn, sid, "user", "Giải thích ngắn", now)
    old = _insert_memory(
        conn, learner, sid, u1,
        content="Ưu tiên ngắn",
        semantic_key="do dai giai thich",
        memory_type="learning_preference",
        purpose="personalization_preference",
    )

    # 1. Alias "M1" resolves safely back to old["id"] UUID and supersedes it.
    u2 = chat_repo.add_message(conn, sid, "user", "Từ giờ giải thích có ví dụ", now)
    job1 = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-alias-1", expected_epoch=memory_repo.get_memory_epoch(conn, learner["id"]),
        payload={"module_id": "g1", "source_message_ids": [u2]},
    )
    gw1 = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_preference",
            "purpose": "personalization_preference",
            "semantic_key": "do dai giai thich",
            "content": "Ưu tiên giải thích kèm ví dụ",
            "source_message_ids": [u2],
            "operation": "supersede",
            "supersedes_id": "M1",
        }]
    }, ensure_ascii=False)])
    res1 = process_remember_job(conn, gw1, job1)
    assert res1["mutations"][0]["operation"] == "superseded"
    assert "[REDACTED]" not in gw1.calls[0]["messages"][0]["content"]
    assert "M1" in gw1.calls[0]["messages"][0]["content"]

    # 2. Malformed "[REDACTED]" supersedes_id never triggers PostgreSQL UUID cast crash.
    u3 = chat_repo.add_message(conn, sid, "user", "Muốn học tiếp dịch tễ", now)
    job2 = memory_repo.enqueue_memory_job(
        conn, job_type="remember", learner_id=learner["id"], session_id=sid, turn_id=None,
        idempotency_key="rem-alias-2", expected_epoch=memory_repo.get_memory_epoch(conn, learner["id"]),
        payload={"module_id": "g1", "source_message_ids": [u3]},
    )
    gw2 = FakeGateway([json.dumps({
        "candidates": [{
            "memory_type": "learning_open_question",
            "purpose": "cross_session_context",
            "semantic_key": "dich te hoc",
            "content": "Muốn học tiếp dịch tễ học",
            "source_message_ids": [u3],
            "operation": "supersede",
            "supersedes_id": "[REDACTED]",
        }]
    }, ensure_ascii=False)])
    res2 = process_remember_job(conn, gw2, job2)
    assert res2["status"] == "done" and res2["mutations"][0]["operation"] == "created"


def test_invalid_summary_cannot_advance_watermark():
    assert validate_summary({}, {1}, 800) is None
    content = {"open_questions": [{"text": "Ví dụ. " * 500, "source_message_id": 1}]}
    assert validate_summary(content, {1}, 800) is None

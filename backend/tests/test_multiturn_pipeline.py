"""End-to-end tests for the 36-step Multi-turn RAG pipeline."""
import json

from app.chat import pipeline, rerank
from app.chat.long_memory import rrf_fuse
from app.chat.memory_scope import resolve_scope
from app.chat.retrieval import Found, expand_linked_chunks, multi_query_find
from app.config import settings
from app.gateway import FakeGateway
from app.privacy import validate_prompt
from app.repo import chat as chat_repo
from app.repo import consent as consent_repo
from app.repo import memory as memory_repo
from tests.conftest import birth_dose_json, glossary


def _setup_session(conn, learner, clock, *, personalization: bool = False):
    now = clock()
    ver = settings()["consent"]["version"]
    consent_repo.give(conn, learner["id"], "service", ver, now)
    if personalization:
        consent_repo.give(conn, learner["id"], "personalization", ver, now)
    sid = chat_repo.create_session(conn, learner["pseudonym_id"], now, title="Multi-turn", module_id="g1")
    scope = resolve_scope(conn, learner["id"], learner["pseudonym_id"], sid, "g1", settings()["corpus_version"])
    return sid, scope, now


def test_coreference_resolution_from_dialogue_state(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    m_prev = chat_repo.add_message(conn, sid, "assistant", "Vắc xin viêm gan B có mũi sơ sinh.", now, state="answered")
    memory_repo.upsert_dialogue_state(
        conn, sid,
        active_topic="tiêm chủng viêm gan B",
        active_entities=["vắc xin viêm gan B mũi sơ sinh"],
        last_answer_message_id=m_prev,
        last_passage_ids=["tc-p02"],
        last_corpus_version=scope.corpus_version,
    )
    gw = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm mũi sơ sinh"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
            "active_topic": "tiêm chủng viêm gan B",
            "active_entities": ["vắc xin viêm gan B mũi sơ sinh"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    outcome, _, meta = pipeline.run_multiturn_turn(conn, gw, scope, "Nó tiêm khi nào?", now)
    assert outcome.state == "answered" and "24 giờ" in outcome.text
    assert meta["plan"].resolved_question == "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?"


def test_ambiguous_two_entities_clarification_and_followup_resolution(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    memory_repo.upsert_dialogue_state(
        conn, sid,
        active_topic="Phụ lục 9",
        active_entities=["bảng trẻ em", "bảng người lớn"],
    )
    gw1 = FakeGateway([json.dumps({
        "intent": "clarification",
        "clarification_question": "Bạn đang hỏi bảng trẻ em hay bảng người lớn?",
        "clarification_options": [{"label": "Bảng trẻ em", "value": "bảng trẻ em"}, {"label": "Bảng người lớn", "value": "bảng người lớn"}],
        "active_topic": "Phụ lục 9",
        "active_entities": ["bảng trẻ em", "bảng người lớn"],
    })])
    u1 = chat_repo.add_message(conn, sid, "user", "Nó áp dụng cho ai?", now)
    out1, _, meta1 = pipeline.run_multiturn_turn(conn, gw1, scope, "Nó áp dụng cho ai?", now, user_message_id=u1)
    assert out1.state == "needs_clarification"
    a1 = chat_repo.add_message(conn, sid, "assistant", out1.text, now, state=out1.state, clarify_options=out1.clarify_options)
    from app.chat.session_summary import build_base_context
    pipeline.commit_multiturn_artifacts(
        conn, scope, turn_id="00000000-0000-4000-8000-000000000001",
        user_message_id=u1, assistant_message_id=a1, outcome=out1,
        plan=meta1["plan"], base_ctx=build_base_context(conn, scope),
    )

    state = memory_repo.get_dialogue_state(conn, sid)
    assert state["pending_clarification"]["original_user_message_id"] == u1
    assert state["pending_clarification"]["original_question"] == "Nó áp dụng cho ai?"
    assert gw1.calls[0]["messages"][0]["content"].count("Nó áp dụng cho ai?") == 1

    gw2 = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
            "active_topic": "tiêm chủng",
            "active_entities": ["bảng trẻ em"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out2, _, meta2 = pipeline.run_multiturn_turn(conn, gw2, scope, "Bảng trẻ em", now)
    assert out2.state == "answered"
    assert "pending_clarification" in gw2.calls[0]["messages"][0]["content"]
    pipeline.commit_multiturn_artifacts(
        conn, scope, turn_id="00000000-0000-4000-8000-000000000002",
        user_message_id=u1, assistant_message_id=a1, outcome=out2,
        plan=meta2["plan"], base_ctx=build_base_context(conn, scope),
    )
    assert memory_repo.get_dialogue_state(conn, sid)["pending_clarification"] is None


def test_entity_switch_updates_dialogue_state(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    memory_repo.upsert_dialogue_state(conn, sid, active_topic="tiêm chủng", active_entities=["bảng trẻ em"])
    gw = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
            "active_topic": "tiêm chủng",
            "active_entities": ["bảng người lớn dành cho nữ"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out, _, meta = pipeline.run_multiturn_turn(conn, gw, scope, "Còn bảng dành cho nữ ở mục người lớn?", now)
    assert out.state == "answered"
    a_id = chat_repo.add_message(conn, sid, "assistant", out.text, now, state="answered", citations=out.citations)
    from app.chat.session_summary import build_base_context
    pipeline.commit_multiturn_artifacts(
        conn, scope, turn_id="00000000-0000-4000-8000-000000000003",
        user_message_id=None, assistant_message_id=a_id, outcome=out,
        plan=meta["plan"], base_ctx=build_base_context(conn, scope),
    )
    st = memory_repo.get_dialogue_state(conn, sid)
    assert st["active_entities"] == ["bảng người lớn dành cho nữ"]


def test_rephrase_reuses_valid_passages_and_falls_back_when_release_missing(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    text_p02 = conn.execute("select text from passage where id='tc-p02'").fetchone()["text"]
    start = text_p02.index("Vắc xin viêm gan B mũi sơ sinh")
    quote = text_p02[start:text_p02.index(".", start)]
    m_ans = chat_repo.add_message(
        conn, sid, "assistant", "Vắc xin viêm gan B mũi sơ sinh tiêm trong 24 giờ [1].", now,
        state="answered", citations=[{"n": 1, "passage_id": "tc-p02"}],
    )
    gw_reuse = FakeGateway([
        json.dumps({"intent": "rephrase", "resolved_question": "Rút gọn câu trước", "target_message_id": m_ans}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out_reuse, _, _ = pipeline.run_multiturn_turn(conn, gw_reuse, scope, "Rút gọn câu trước", now)
    assert out_reuse.state == "answered" and len(gw_reuse.calls) == 3  # router + answer + conditional NLI, no rerank

    # Now cite a nonexistent/unreleased passage -> rephrase falls back to knowledge retrieval.
    m_old = chat_repo.add_message(
        conn, sid, "assistant", "Câu cũ từ release khác.", now,
        state="answered", citations=[{"n": 1, "passage_id": "missing-old-passage"}],
    )
    gw_fallback = FakeGateway([
        json.dumps({"intent": "rephrase", "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?", "target_message_id": m_old}),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out_fb, _, _ = pipeline.run_multiturn_turn(conn, gw_fallback, scope, "Rút gọn câu vừa rồi", now)
    assert out_fb.state == "answered" and out_fb.citations[0]["passage_id"] == "tc-p02"


def test_rrf_fuse_exact_k60_math():
    fused = dict(rrf_fuse([["P1", "P2", "P3"], ["P2", "P1", "P4"]], k=60))
    assert round(fused["P1"], 6) == round(1 / 61 + 1 / 62, 6)
    assert round(fused["P2"], 6) == round(1 / 62 + 1 / 61, 6)
    assert round(fused["P3"], 6) == round(1 / 63, 6)
    assert round(fused["P4"], 6) == round(1 / 63, 6)


def test_tag_aware_aspect_rerank_and_one_time_rescue(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    # 2 aspects: A1 covered on round 1, A2 missing on round 1 -> rescue succeeds on round 2.
    # Let's check both passages exist in seeded DB.
    pool, pmeta = multi_query_find(conn, ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"], glossary(conn))
    assert pool.passages

    # Text/heading overrides missing tag: P1 has no tags in pmeta, yet aspect_scores scores it 3 for A1.
    ar = rerank.apply_aspect_rerank(
        lambda s, u: {"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}, "A2": {"P1": 0}}},
        "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào và theo dõi gì?",
        ["Thời điểm tiêm mũi sơ sinh", "Theo dõi phản ứng sau tiêm"],
        pool,
        metadata=pmeta,
    )
    assert ar.missing_aspects == ["A2"]

    # Full run with 1 rescue that still leaves A2 missing -> stops at insufficient_evidence (never loops >1 rescue).
    gw_stop = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào và liều người lớn thế nào?",
            "required_aspects": ["Thời điểm tiêm mũi sơ sinh", "Ý không có trong tài liệu"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}, "A2": {"P1": 0}}}),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}, "A2": {"P1": 0}}}),
    ])
    out_stop, _, meta_stop = pipeline.run_multiturn_turn(
        conn, gw_stop, scope, "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào và ý không có?", now
    )
    assert meta_stop["rescue_used"] is True
    assert out_stop.state == "insufficient_evidence"
    assert len(gw_stop.calls) == 3  # 1 router + 1 initial rerank + 1 rescue rerank, stopped before answer


def test_conditional_nli_triggers_on_numeric_claim_and_stage_b_fallbacks_to_a(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock, personalization=True)
    # Seed 6 responses so personalization Stage B activates.
    q = conn.execute("select id, version, options from question where competency_code='TC' and status='approved' limit 1").fetchone()
    if q:
        chosen = next(o["key"] for o in q["options"] if o["is_correct"])
        for _ in range(6):
            conn.execute(
                """insert into item_response(learner_id, question_id, question_version, context, chosen, correct)
                   values (%s, %s, %s, 'unit', %s, true)""",
                (learner["id"], q["id"], q["version"], chosen),
            )

    gw = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),                          # Stage A answer (contains "24 giờ" -> triggers NLI)
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),  # Conditional NLI check_v1
        "not json for stage B",                         # Stage B malformed -> fallback to Stage A
        "still not json",
    ])
    out, _, _ = pipeline.run_multiturn_turn(conn, gw, scope, "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?", now)
    assert out.state == "answered" and "24 giờ" in out.text
    assert any(c["task"] == "check" for c in gw.calls)


def test_router_prompt_passes_privacy_validate_prompt(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock, personalization=True)
    # Put raw PII/UUID/pseudonym into history; composer must sanitize before sending to router.
    chat_repo.add_message(
        conn, sid, "user",
        f"Tôi là {learner['pseudonym_id']} email test@example.com đt 0912345678 id 123e4567-e89b-12d3-a456-426614174000",
        now,
    )
    gw = FakeGateway([
        json.dumps({"intent": "clarification", "clarification_question": "Bạn cần hỏi về nội dung học tập nào?"})
    ])
    out, _, _ = pipeline.run_multiturn_turn(conn, gw, scope, "Giải thích tiếp giúp tôi", now)
    assert out.state == "needs_clarification"
    call = gw.calls[0]
    validate_prompt(call["system"], call["messages"])
    user_text = call["messages"][0]["content"]
    assert learner["pseudonym_id"] not in user_text
    assert "test@example.com" not in user_text
    assert "0912345678" not in user_text


def test_rerank_malformed_gets_one_rescue_and_requires_verified_coverage(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    gw = FakeGateway([
        json.dumps({
            "intent": "knowledge",
            "resolved_question": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
        }),
        "not json from reranker",
        "still not json",
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out, steps, meta = pipeline.run_multiturn_turn(conn, gw, scope, "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?", now)
    assert out.state == "insufficient_evidence"
    assert meta["rescue_used"] and meta["missing_aspects"] == ["A1"]
    assert not out.citations
    assert all(call["task"] != "answer" for call in gw.calls)


def test_router_clarify_options_validate_against_contract_and_first_turn_coerces(conn, learner, clock):
    from app.schemas.chat import FinalEvent

    sid, scope, now = _setup_session(conn, learner, clock)
    # 1. First turn mislabeled as clarification with queries -> coerces to knowledge.
    gw1 = FakeGateway([
        json.dumps({
            "intent": "clarification",
            "resolved_question": "",
            "required_aspects": ["Thời điểm tiêm"],
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"],
            "clarification_question": "Bạn hỏi khi nào?",
        }),
        json.dumps({"scores": {"P1": 3}, "aspect_scores": {"A1": {"P1": 3}}}),
        birth_dose_json(conn),
        json.dumps({"verdicts": [{"i": 0, "verdict": "yes"}]}),
    ])
    out1, _, meta1 = pipeline.run_multiturn_turn(conn, gw1, scope, "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?", now)
    assert meta1["plan"].intent == "knowledge"
    assert out1.state == "answered"

    # 2. Genuine clarification with {label, value} normalizes to ClarifyOption schema for FinalEvent.
    gw2 = FakeGateway([json.dumps({
        "intent": "clarification",
        "clarification_question": "Bạn hỏi bảng nào?",
        "clarification_options": [{"label": "Bảng trẻ em", "value": "bảng trẻ em"}],
    })])
    out2, _, _ = pipeline.run_multiturn_turn(conn, gw2, scope, "Nó áp dụng cho ai?", now)
    assert out2.state == "needs_clarification"
    ev = FinalEvent(state=out2.state, message_id=1, clarify_options=out2.clarify_options)
    assert ev.clarify_options[0].term == "bảng trẻ em"
    assert ev.clarify_options[0].label_vi == "Bảng trẻ em"
    assert ev.clarify_options[0].query == "Bảng trẻ em"


def test_greeting_and_ambiguous_forget_stop_before_retrieval(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    for plan, query, expected in [
        ({"intent": "greeting"}, "Hi chào bạn", "answered"),
        ({"intent": "forget_request", "forget_target": {}}, "Quên phần đó", "needs_clarification"),
    ]:
        gw = FakeGateway([json.dumps(plan)])
        out, _, meta = pipeline.run_multiturn_turn(conn, gw, scope, query, now)
        assert out.state == expected and not out.retrieved_ids
        assert not meta["rescue_used"] and len(gw.calls) == 1
    assert memory_repo.get_memory_epoch(conn, learner["id"]) == scope.consent_epoch


def test_missing_example_is_repaired_even_when_every_claim_is_supported(conn, learner, clock):
    _, scope, now = _setup_session(conn, learner, clock)
    plan = {"intent": "knowledge",
            "queries": ["Vắc xin viêm gan B mũi sơ sinh tiêm khi nào"], "required_aspects": ["Thời điểm"]}
    gw = FakeGateway([json.dumps(plan), '{"scores":{"P1":3},"aspect_scores":{"A1":{"P1":3}}}',
                      birth_dose_json(conn), '{"verdicts":[{"i":0,"verdict":"yes"}]}',
                      '{"example":false,"compare":true}', birth_dose_json(conn),
                      '{"verdicts":[{"i":0,"verdict":"yes"}]}', '{"example":false,"compare":true}'])
    out, _, _ = pipeline.run_multiturn_turn(conn, gw, scope, "Cho ví dụ và so sánh", now)
    assert out.state == "insufficient_evidence"
    assert out.validation_report["failure_stage"] == "answer_validation"
    assert out.validation_report["completion"] == {"example": False, "compare": True}
    assert sum(c["task"] == "answer" for c in gw.calls) == 2


def test_example_in_a_cited_source_survives_final_completion_check(conn, learner, clock):
    sid, scope, now = _setup_session(conn, learner, clock)
    passage = conn.execute("select text from passage where id='dt-p13'").fetchone()["text"]
    sentence = "Độ nhạy là khả năng của test phát hiện đúng người có bệnh"
    previous_id = chat_repo.add_message(
        conn, sid, "assistant", sentence, now, state="answered", citations=[{"passage_id": "dt-p13"}],
    )
    gw = FakeGateway([
        json.dumps({"intent": "rephrase", "target_message_id": previous_id}),
        json.dumps({"evidence": [{"passage_id": "dt-p13", "quote": sentence}],
                    "claims": [{"text": sentence, "passage_ids": ["dt-p13"]}]}),
        '{"example":true}',
    ])
    outcome, _, _ = pipeline.run_multiturn_turn(conn, gw, scope, "Cho ví dụ", now)
    assert outcome.state == "answered"
    assert passage[passage.index("Ví dụ"):].strip() in outcome.text
    assert outcome.citations[0]["passage_id"] == "dt-p13"
    assert outcome.validation_report["completion"] == {"example": True}

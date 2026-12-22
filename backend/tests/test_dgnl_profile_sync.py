"""End-to-end tests for T4: real item_response evidence -> DGNL engine -> learner_teaching_profile."""
from datetime import datetime, timedelta
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.chat import teaching
from app.config import settings
from app.repo import chat as chat_repo
from app.repo import consent, teaching_profiles
from app.services import dgnl_sync, exams, practice, units


def _seed_questions(conn, prefix: str, code: str, count: int, *, bloom6: int | None = 2, via_label_table: bool = False):
    """Create approved MCQ questions on a real competency_code with optional B1-B5 labels."""
    passage = conn.execute("select id from passage limit 1").fetchone()["id"]
    issue_id = conn.execute("select core_issue_id from competency_node where code=%s", (code,)).fetchone()["core_issue_id"]
    qids = []
    for i in range(1, count + 1):
        qid = f"{prefix}-{i:02d}"
        opts = [
            {"key": "A", "text": "Đáp án đúng", "is_correct": True, "rationale": "Đúng theo nguồn."},
            {"key": "B", "text": "Phương án nhiễu", "is_correct": False, "rationale": "Sai."},
        ]
        conn.execute(
            """insert into question(id, version, type, stem, options, explanation, competency_code,
                 core_issue_id, bloom_level, bloom_level_6, difficulty_label, difficulty_b,
                 source_passage_ids, status, is_synthetic)
               values (%s, 1, 'mcq', %s, %s, 'Giải thích mẫu', %s, %s, 1, %s, 'trung_binh', 0.0, %s, 'in_review_r2', false)""",
            (qid, f"Câu hỏi {qid}", Jsonb(opts), code, issue_id, None if via_label_table else bloom6, [passage]),
        )
        for rnd, reviewer in ((1, "r1@test.local"), (2, "r2@test.local")):
            staff = conn.execute("select id from staff_user where email=%s", (reviewer,)).fetchone()
            if not staff:
                sid = conn.execute(
                    "insert into staff_user(email, password_hash, display_name, role, active) values (%s, 'hash', %s, 'reviewer', true) returning id",
                    (reviewer, reviewer),
                ).fetchone()["id"]
            else:
                sid = staff["id"]
            conn.execute(
                "insert into review_decision(target_type, target_id, version, round, reviewer_id, decision) "
                "values ('question', %s, 1, %s, %s, 'pass')",
                (qid, rnd, sid),
            )
        conn.execute("update question set status='approved' where id=%s and version=1", (qid,))
        if via_label_table and bloom6 is not None:
            conn.execute(
                "insert into question_bloom_label(question_id, question_version, level, source) values (%s, 1, %s, 'machine')",
                (qid, bloom6),
            )
        qids.append(qid)
    return qids


def _make_practice_set(conn, learner_id: int, code: str, qids: list[str], created_at: datetime) -> int:
    versions = {qid: 1 for qid in qids}
    return conn.execute(
        """insert into practice_set(learner_id, source, competency_code, question_ids, reasons, created_at, question_versions)
           values (%s, 'session', %s, %s, '{}'::jsonb, %s, %s) returning id""",
        (learner_id, code, qids, created_at, Jsonb(versions)),
    ).fetchone()["id"]


def test_practice_and_exam_automatically_build_business_profile_and_feed_chatbot(conn, learner, clock, monkeypatch):
    now = clock()
    consent.give(conn, learner["id"], "personalization", settings()["consent"]["version"], now)
    code = "CI-22"
    q_learn = _seed_questions(conn, "t4-lrn", code, 6, bloom6=3, via_label_table=True)
    q_exam = _seed_questions(conn, "t4-exm", code, 6, bloom6=1, via_label_table=False)

    # 2 independent practice sets (3 questions each = 6 independent tasks across 2 runs -> B3 in learningProfile)
    set1 = _make_practice_set(conn, learner["id"], code, q_learn[:3], now)
    for i, qid in enumerate(q_learn[:3], start=1):
        practice.answer(conn, learner, set1, qid, "A", now + timedelta(seconds=i * 10))
    practice.complete(conn, learner, set1, now + timedelta(seconds=60))

    set2 = _make_practice_set(conn, learner["id"], code, q_learn[3:], now + timedelta(minutes=5))
    for i, qid in enumerate(q_learn[3:], start=1):
        practice.answer(conn, learner, set2, qid, "A", now + timedelta(minutes=5, seconds=i * 10))
    practice.complete(conn, learner, set2, now + timedelta(minutes=6))

    # 2 submitted mock exams (3 questions each = 6 independent B1 tasks across 2 runs -> B1 in mockExamProfile)
    form_id = "form-t4-ci22"
    conn.execute(
        "insert into exam_form(id, kind, title, seconds_per_question, status, question_ids, n_questions) "
        "values (%s, 'mock', 'Đề thử T4', 60, 'approved', %s, %s)",
        (form_id, q_exam, len(q_exam)),
    )
    for run_idx, slice_qs in enumerate((q_exam[:3], q_exam[3:])):
        started = now + timedelta(minutes=20 + run_idx * 10)
        aid = conn.execute(
            """insert into exam_attempt(learner_id, form_id, question_order, option_orders, started_at, deadline_at, question_versions)
               values (%s, %s, %s, '{}'::jsonb, %s, %s, %s) returning id""",
            (learner["id"], form_id, slice_qs, started, started + timedelta(minutes=30), Jsonb({q: 1 for q in slice_qs})),
        ).fetchone()["id"]
        for qid in slice_qs:
            conn.execute(
                "insert into attempt_answer(attempt_id, question_id, chosen, updated_at) values (%s, %s, 'A', %s)",
                (aid, qid, started + timedelta(seconds=15)),
            )
        exams.submit(conn, learner, aid, started + timedelta(seconds=60))

    row = teaching_profiles.get(conn, learner["id"])
    assert row is not None and row["source"] == "business"
    lp = next(t for t in row["profiles"]["learningProfile"]["topics"] if t["topicId"] == code)
    mp = next(t for t in row["profiles"]["mockExamProfile"]["topics"] if t["topicId"] == code)
    assert lp["estimatedBloomLevel"] == "B3" and lp["status"] == "estimated_demo"
    assert mp["estimatedBloomLevel"] == "B1" and mp["status"] == "estimated_demo"

    # Chatbot reads the live business profile even in production mode and selects lower (Test B1)
    monkeypatch.setenv("APP_ENV", "production")
    routing, policy, _ = teaching.for_turn(conn, learner["id"], "Sốt xuất huyết dengue có dấu hiệu gì?")
    assert routing["id"] == code
    assert policy.source == "business"
    assert policy.bloom == "B1" and policy.profile_kind == "mock_exam"


def test_hint_and_repeat_responses_are_recorded_without_duplicate_phase1_hint_events(conn, learner, clock):
    now = clock()
    code = "CI-39"
    qids = _seed_questions(conn, "t4-hint", code, 5, bloom6=2)

    # Simulate a Phase 1 hint turn on qids[0] BEFORE answering it: both ai_turn (completed) AND
    # chat_message (with ai_turn_id pointing to that ai_turn) exist, just like worker.py produces.
    sid = chat_repo.create_session(conn, learner["pseudonym_id"], now, title=f"Gia sư · {qids[0]}", kind="tutor", question_id=qids[0])
    tid = uuid4()
    hint_at = now + timedelta(seconds=5)
    conn.execute(
        """insert into ai_turn(id, learner_id, session_id, kind, route, idempotency_key, payload_hash, payload,
             status, created_at, heartbeat_at, queue_deadline, deadline_at, finished_at)
           values (%s, %s, %s, 'hint', %s, %s, 'hash', %s, 'completed', %s, %s, %s, %s, %s)""",
        (tid, learner["id"], sid, f"/items/{qids[0]}/hint", str(tid), Jsonb({"question_id": qids[0]}),
         now, hint_at, hint_at + timedelta(minutes=1), hint_at + timedelta(minutes=5), hint_at),
    )
    mid = chat_repo.add_message(conn, sid, "assistant", "Gợi ý đọc lại định nghĩa.", hint_at, state="answered")
    conn.execute("update chat_message set ai_turn_id = %s where id = %s", (tid, mid))

    set1 = _make_practice_set(conn, learner["id"], code, qids[:3], now)
    for i, qid in enumerate(qids[:3], start=1):
        practice.answer(conn, learner, set1, qid, "A", now + timedelta(seconds=10 * i))

    # Answer qids[1] a SECOND time in set2 (repeat!) + qids[3], qids[4]
    set2 = _make_practice_set(conn, learner["id"], code, [qids[1], qids[3], qids[4]], now + timedelta(minutes=2))
    for i, qid in enumerate([qids[1], qids[3], qids[4]], start=1):
        practice.answer(conn, learner, set2, qid, "A", now + timedelta(minutes=2, seconds=10 * i))

    # Verify DB trigger populated prior_exposure, support_log_status, and deduplicated support_events to 1 entry
    hinted = conn.execute(
        "select assistance, prior_exposure, support_log_status, support_events from item_response where learner_id=%s and question_id=%s",
        (learner["id"], qids[0]),
    ).fetchone()
    assert hinted["assistance"] == "assisted"
    assert hinted["prior_exposure"] == "none_known"
    assert hinted["support_log_status"] == "complete"
    assert len(hinted["support_events"]) == 1 and hinted["support_events"][0]["kind"] == "hint"

    repeats = conn.execute(
        "select prior_exposure from item_response where learner_id=%s and question_id=%s order by id",
        (learner["id"], qids[1]),
    ).fetchall()
    assert [r["prior_exposure"] for r in repeats] == ["none_known", "known"]

    # Only 4 independent new questions remain (qids[1], qids[2], qids[3], qids[4]) -> below min 5 -> bloom is None!
    row = teaching_profiles.get(conn, learner["id"])
    assert row is not None and row["source"] == "business"
    lp = next(t for t in row["profiles"]["learningProfile"]["topics"] if t["topicId"] == code)
    assert lp["estimatedBloomLevel"] is None
    assert lp["status"] == "insufficient_evidence"


def test_unlabelled_questions_remain_neutral_without_guessing_from_legacy_band(conn, learner, clock):
    now = clock()
    code = "CI-38"
    qids = _seed_questions(conn, "t4-unlab", code, 6, bloom6=None)

    set1 = _make_practice_set(conn, learner["id"], code, qids[:3], now)
    for i, qid in enumerate(qids[:3], start=1):
        practice.answer(conn, learner, set1, qid, "A", now + timedelta(seconds=10 * i))

    set2 = _make_practice_set(conn, learner["id"], code, qids[3:], now + timedelta(minutes=2))
    for i, qid in enumerate(qids[3:], start=1):
        practice.answer(conn, learner, set2, qid, "A", now + timedelta(minutes=2, seconds=10 * i))

    row = teaching_profiles.get(conn, learner["id"])
    assert row is not None and row["source"] == "business"
    lp = next(t for t in row["profiles"]["learningProfile"]["topics"] if t["topicId"] == code)
    assert lp["estimatedBloomLevel"] is None
    assert lp["status"] == "unclassified_evidence"


def test_exam_blank_items_and_expired_auto_hand_in_preserve_chronology_and_monotonic_timestamp(conn, learner, clock):
    now = clock()
    code = "CI-06"
    qids = _seed_questions(conn, "t4-blk", code, 2, bloom6=1)
    form_id = "form-t4-blank"
    conn.execute(
        "insert into exam_form(id, kind, title, seconds_per_question, status, question_ids, n_questions) "
        "values (%s, 'mock', 'Đề bỏ trống', 60, 'approved', %s, 2)",
        (form_id, qids),
    )
    # Exam starts at T+0, deadline at T+10m; learner saves qids[0] and leaves without clicking submit.
    deadline = now + timedelta(minutes=10)
    aid = conn.execute(
        """insert into exam_attempt(learner_id, form_id, question_order, option_orders, started_at, deadline_at, question_versions)
           values (%s, %s, %s, '{}'::jsonb, %s, %s, %s) returning id""",
        (learner["id"], form_id, qids, now, deadline, Jsonb({q: 1 for q in qids})),
    ).fetchone()["id"]
    conn.execute(
        "insert into attempt_answer(attempt_id, question_id, chosen, updated_at) values (%s, %s, 'A', %s)",
        (aid, qids[0], now + timedelta(minutes=2)),
    )

    # After deadline (at T+20m), learner practices qids[0] in a practice set -> profile updated_at = T+20m10s
    practice_time = now + timedelta(minutes=20)
    pset = _make_practice_set(conn, learner["id"], code, [qids[0]], practice_time)
    practice.answer(conn, learner, pset, qids[0], "A", practice_time + timedelta(seconds=10))
    ts_after_practice = teaching_profiles.get(conn, learner["id"])["updated_at"]

    # At T+30m, learner opens /exams -> close_expired hands in the T+10m exam out-of-order!
    exams.list_forms(conn, learner, now + timedelta(minutes=30))

    # 1) The T+10m exam response must keep prior_exposure = 'none_known' (NOT poisoned by T+20m practice row)
    exam_resp = conn.execute(
        "select prior_exposure, created_at from item_response where attempt_id=%s and question_id=%s",
        (aid, qids[0]),
    ).fetchone()
    assert exam_resp["prior_exposure"] == "none_known"

    # 2) updated_at on learner_teaching_profile must NOT regress backward to T+10m
    assert teaching_profiles.get(conn, learner["id"])["updated_at"] >= ts_after_practice

    # 3) DGNL counts the exam item as "new" (selected) and the later T+20m practice answer as "repeat",
    #    while qids[1] in the exam is counted as blank (0 missing).
    req = dgnl_sync.build_assessment_request(conn, learner["id"], now + timedelta(minutes=31))
    assessed = dgnl_sync._assess_profiles(req)
    exam_report = next(r for r in assessed["activityReports"] if r["activityId"] == f"exam:{aid}")
    assert exam_report["completion"]["submitted"] == 1
    assert exam_report["completion"]["blank"] == 1
    assert exam_report["completion"]["missing"] == 0
    ev_by_act = {e["activityId"]: e for e in assessed["evidence"] if e["questionId"] == qids[0]}
    assert ev_by_act[f"exam:{aid}"]["exposure"] == "new"
    assert ev_by_act[f"practice:{pset}"]["exposure"] == "repeat"


def test_activity_window_truncation_keeps_whole_activities_and_complete_history_coverage(conn, learner, clock, monkeypatch):
    now = clock()
    code = "NB-58"
    qids = _seed_questions(conn, "t4-win", code, 9, bloom6=2)

    # 3 practice sets x 3 questions = 9 responses
    for idx in range(3):
        slice_qs = qids[idx * 3 : (idx + 1) * 3]
        t0 = now + timedelta(minutes=idx * 10)
        pset = _make_practice_set(conn, learner["id"], code, slice_qs, t0)
        for j, qid in enumerate(slice_qs, start=1):
            practice.answer(conn, learner, pset, qid, "A", t0 + timedelta(seconds=j * 10))
        practice.complete(conn, learner, pset, t0 + timedelta(seconds=60))

    # Cap _MAX_RESPONSES to 6 -> drops oldest set whole, keeps newest 2 sets (6 responses) with historyCoverage='complete'
    monkeypatch.setattr(dgnl_sync, "_MAX_RESPONSES", 6)
    normalized = dgnl_sync.refresh_teaching_profile(conn, learner["id"], now + timedelta(minutes=40))
    lp = next(t for t in normalized["learningProfile"]["topics"] if t["topicId"] == code)
    assert lp["estimatedBloomLevel"] == "B2"
    assert lp["status"] == "estimated_demo"


def test_unit_quiz_updates_profile_and_preserves_under_threshold_conflicts(conn, learner, clock):
    now = clock()
    # Answer a seeded unit quiz item and confirm unit flow also triggers profile creation
    view = units.next_item(conn, learner, "u-dt-01", now)
    while not view["done"] and view["item"]["kind"] != "quiz":
        view = units.advance(conn, learner, "u-dt-01", view["item"]["unit_item_id"], now)
    assert view["item"]["kind"] == "quiz"
    first_key = view["item"]["question"]["options"][0]["key"]
    units.answer(conn, learner, "u-dt-01", view["item"]["unit_item_id"], first_key, now + timedelta(seconds=5))
    assert teaching_profiles.get(conn, learner["id"])["source"] == "business"

    # Also verify underThresholdLevels -> conflicts propagation (fail 5 B1 items, pass 5 B2 items across 2 runs)
    code = "NB-55"
    q_b1 = _seed_questions(conn, "t4-cfb1", code, 5, bloom6=1)
    q_b2 = _seed_questions(conn, "t4-cfb2", code, 5, bloom6=2)
    set1 = _make_practice_set(conn, learner["id"], code, q_b1[:3] + q_b2[:3], now + timedelta(minutes=2))
    for i, qid in enumerate(q_b1[:3], start=1):
        practice.answer(conn, learner, set1, qid, "B", now + timedelta(minutes=2, seconds=i * 5))  # wrong B1
    for i, qid in enumerate(q_b2[:3], start=1):
        practice.answer(conn, learner, set1, qid, "A", now + timedelta(minutes=2, seconds=20 + i * 5))  # right B2

    set2 = _make_practice_set(conn, learner["id"], code, q_b1[3:] + q_b2[3:], now + timedelta(minutes=5))
    for i, qid in enumerate(q_b1[3:], start=1):
        practice.answer(conn, learner, set2, qid, "B", now + timedelta(minutes=5, seconds=i * 5))  # wrong B1
    for i, qid in enumerate(q_b2[3:], start=1):
        practice.answer(conn, learner, set2, qid, "A", now + timedelta(minutes=5, seconds=20 + i * 5))  # right B2

    row = teaching_profiles.get(conn, learner["id"])
    lp = next(t for t in row["profiles"]["learningProfile"]["topics"] if t["topicId"] == code)
    assert lp["estimatedBloomLevel"] == "B2"
    assert lp["conflicts"] == ["B1"]

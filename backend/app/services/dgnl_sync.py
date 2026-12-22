"""Bridge real learner assessment records in PostgreSQL -> DGNL engine -> learner_teaching_profile.

Runs exclusively on the Business side (which owns learner_teaching_profile with source='business').
Never converts legacy 3-band bloom_level into B1-B5 and never includes chat/AI turns as evidence.
"""
from collections import defaultdict
from datetime import datetime, timezone
import logging
from pathlib import Path
import sys

from app.chat.teaching import normalize_profiles
from app.repo import teaching_profiles

log = logging.getLogger(__name__)

_DIFFICULTY_MAP = {
    "de": "easy",
    "trung_binh": "medium",
    "kho": "hard",
}
_VALID_SUPPORT_KINDS = {"hint", "solution", "accessibility"}
# Keep strict headroom beneath DGNL's hard caps (5000 responses, 1000 activities, 2500 questions).
_MAX_RESPONSES = 4500
_MAX_ACTIVITIES = 900
_MAX_QUESTIONS = 2400


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _clean_support_events(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        at = item.get("at")
        if kind in _VALID_SUPPORT_KINDS and isinstance(at, str) and at:
            out.append({"kind": kind, "at": at})
    return out


def _bloom_label(bloom_level_6, label_level) -> str | None:
    lvl = bloom_level_6 if bloom_level_6 is not None else label_level
    return f"B{lvl}" if isinstance(lvl, int) and 1 <= lvl <= 5 else None


def _assess_profiles(request: dict) -> dict:
    try:
        from dgnl import assess_profiles
    except ModuleNotFoundError:
        root = Path(__file__).resolve().parents[3]
        if (root / "dgnl").is_dir() and str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from dgnl import assess_profiles
    return assess_profiles(request)


def build_assessment_request(conn, learner_id: int, now: datetime | None = None) -> dict | None:
    """Build a schemaVersion 3.0 DGNL AssessmentRequest from the learner's real DB history.

    Returns None when the learner has no scored responses or submitted exams yet.
    """
    now = now or datetime.now(timezone.utc)
    learner = conn.execute(
        "select id, pseudonym_id from learner where id = %s",
        (learner_id,),
    ).fetchone()
    if not learner:
        return None

    all_responses = conn.execute(
        """select id, question_id, question_version, context, attempt_id, unit_session_id,
                  practice_set_id, chosen, created_at, assistance, prior_exposure,
                  history_coverage, support_log_status, support_events
             from item_response
            where learner_id = %s
            order by created_at asc, id asc""",
        (learner_id,),
    ).fetchall()

    submitted_exams = conn.execute(
        """select a.id, a.form_id, a.question_order, a.question_versions,
                  a.started_at, a.submitted_at, f.title, f.kind
             from exam_attempt a
             join exam_form f on f.id = a.form_id
            where a.learner_id = %s and a.submitted_at is not null
            order by a.submitted_at asc, a.id asc""",
        (learner_id,),
    ).fetchall()

    if not all_responses and not submitted_exams:
        return None

    # Record earliest lifetime encounter per question_id across full DB history before any windowing,
    # so synthesized blank exam items know whether the learner had already seen that question earlier.
    first_seen_at: dict[str, datetime] = {}
    for r in all_responses:
        qid = r["question_id"]
        ts = r["created_at"]
        if qid not in first_seen_at or ts < first_seen_at[qid]:
            first_seen_at[qid] = ts
    for ex in submitted_exams:
        ts = ex["submitted_at"] or ex["started_at"]
        for qid in ex["question_order"] or []:
            if qid not in first_seen_at or ts < first_seen_at[qid]:
                first_seen_at[qid] = ts

    attempt_ids = {r["attempt_id"] for r in all_responses if r["attempt_id"] is not None} | {
        e["id"] for e in submitted_exams
    }
    practice_ids = {r["practice_set_id"] for r in all_responses if r["practice_set_id"] is not None}
    unit_ids = {r["unit_session_id"] for r in all_responses if r["unit_session_id"] is not None}

    exams_by_id = {e["id"]: e for e in submitted_exams}
    missing_attempt_ids = attempt_ids - set(exams_by_id)
    if missing_attempt_ids:
        for row in conn.execute(
            """select a.id, a.form_id, a.question_order, a.question_versions,
                      a.started_at, a.submitted_at, f.title, f.kind
                 from exam_attempt a join exam_form f on f.id = a.form_id
                where a.id = any(%s)""",
            (list(missing_attempt_ids),),
        ).fetchall():
            exams_by_id[row["id"]] = row

    practices_by_id = (
        {
            row["id"]: row
            for row in conn.execute(
                """select id, source, competency_code, question_ids, question_versions, created_at, completed_at
                     from practice_set where id = any(%s)""",
                (list(practice_ids),),
            ).fetchall()
        }
        if practice_ids
        else {}
    )

    units_by_id = (
        {
            row["id"]: row
            for row in conn.execute(
                """select s.id, s.unit_id, s.started_at, s.updated_at, s.done, u.topic
                     from unit_session s join unit u on u.id = s.unit_id
                    where s.id = any(%s)""",
                (list(unit_ids),),
            ).fetchall()
        }
        if unit_ids
        else {}
    )

    # Group responses by deterministic activity key before trimming so an activity is never cut in half.
    resp_by_activity: dict[str, list[dict]] = defaultdict(list)
    for r in all_responses:
        if r["attempt_id"] is not None and r["attempt_id"] in exams_by_id:
            akey = f"exam:{r['attempt_id']}"
        elif r["practice_set_id"] is not None and r["practice_set_id"] in practices_by_id:
            akey = f"practice:{r['practice_set_id']}"
        elif r["unit_session_id"] is not None and r["unit_session_id"] in units_by_id:
            akey = f"unit:{r['unit_session_id']}"
        else:
            akey = f"legacy:{r['id']}"
        resp_by_activity[akey].append(r)

    for eid in exams_by_id:
        resp_by_activity.setdefault(f"exam:{eid}", [])

    def _activity_sort_ts(akey: str) -> datetime:
        rows = resp_by_activity[akey]
        if akey.startswith("exam:"):
            ex = exams_by_id[int(akey.split(":", 1)[1])]
            return ex["submitted_at"] or ex["started_at"]
        if akey.startswith("practice:"):
            pr = practices_by_id[int(akey.split(":", 1)[1])]
            return pr["completed_at"] or (max(r["created_at"] for r in rows) if rows else pr["created_at"])
        if akey.startswith("unit:"):
            un = units_by_id[int(akey.split(":", 1)[1])]
            return max([un["updated_at"], *(r["created_at"] for r in rows)])
        return rows[-1]["created_at"]

    def _activity_footprint(akey: str) -> tuple[set[tuple[str, int]], int]:
        rows = resp_by_activity[akey]
        pairs = {(r["question_id"], int(r["question_version"])) for r in rows}
        if akey.startswith("exam:"):
            ex = exams_by_id[int(akey.split(":", 1)[1])]
            versions = ex["question_versions"] or {}
            exam_pairs = {(qid, int(versions.get(qid, 1))) for qid in (ex["question_order"] or [])}
            answered = pairs
            total_resps = len(rows) + len(exam_pairs - answered)
            return pairs | exam_pairs, total_resps
        return pairs, len(rows)

    all_ordered_keys = sorted(resp_by_activity.keys(), key=_activity_sort_ts)
    kept_reversed: list[str] = []
    q_pairs: set[tuple[str, int]] = set()
    kept_responses = 0
    for akey in reversed(all_ordered_keys):
        act_pairs, act_resps = _activity_footprint(akey)
        if not act_pairs:
            continue
        merged_pairs = q_pairs | act_pairs
        if kept_reversed and (
            len(kept_reversed) >= _MAX_ACTIVITIES
            or kept_responses + act_resps > _MAX_RESPONSES
            or len(merged_pairs) > _MAX_QUESTIONS
        ):
            break
        kept_reversed.append(akey)
        q_pairs = merged_pairs
        kept_responses += act_resps

    ordered_keys = list(reversed(kept_reversed))
    if not q_pairs:
        return None

    q_ids = list({qid for qid, _ in q_pairs})
    q_rows = conn.execute(
        """select q.id, q.version, q.type, q.stem, q.options, q.competency_code,
                  q.difficulty_label, q.status, q.bloom_level_6, l.level as label_level
             from question q
             left join question_bloom_label l
               on l.question_id = q.id and l.question_version = q.version
            where q.id = any(%s)""",
        (q_ids,),
    ).fetchall()
    questions_map = {(r["id"], int(r["version"])): r for r in q_rows}

    bank_questions = []
    pres_questions = []
    topic_ids: set[str] = set()
    seen_q: set[tuple[str, int]] = set()

    for qid, qver in sorted(q_pairs):
        q = questions_map.get((qid, qver))
        if not q or (qid, qver) in seen_q:
            continue
        seen_q.add((qid, qver))
        topic_ids.add(q["competency_code"])
        opts = q["options"] or []
        opt_ids = []
        pres_opts = []
        seen_opt_keys: set[str] = set()
        correct_id = None
        for o in opts:
            if not isinstance(o, dict) or o.get("key") is None:
                continue
            okey = str(o["key"])
            if not okey or okey in seen_opt_keys:
                continue
            seen_opt_keys.add(okey)
            opt_ids.append({"id": okey})
            pres_opts.append({"id": okey, "text": str(o.get("text") or okey)})
            if correct_id is None and o.get("is_correct"):
                correct_id = okey
        bank_questions.append({
            "id": q["id"],
            "version": int(q["version"]),
            "topicId": q["competency_code"],
            "bloomLevel": _bloom_label(q["bloom_level_6"], q["label_level"]),
            "difficultyLabel": _DIFFICULTY_MAP.get(q["difficulty_label"], "unknown"),
            "familyId": q["id"],
            "validity": q["status"],
            "format": "single_choice" if q["type"] == "mcq" else str(q["type"]),
            "options": opt_ids,
            "correctOptionId": correct_id,
        })
        pres_questions.append({
            "id": q["id"],
            "version": int(q["version"]),
            "text": str(q["stem"] or q["id"]),
            "options": pres_opts,
        })

    if not bank_questions:
        return None

    node_names = {
        r["code"]: r["name"]
        for r in conn.execute(
            "select code, name from competency_node where code = any(%s)",
            (list(topic_ids),),
        ).fetchall()
    }

    learner_ref = str(learner["pseudonym_id"] or f"learner-{learner['id']}")
    activities = []
    pres_activities = []
    responses_out = []
    max_ts = now

    for akey in ordered_keys:
        rows = [r for r in resp_by_activity[akey] if (r["question_id"], int(r["question_version"])) in seen_q]
        if akey.startswith("exam:"):
            eid = int(akey.split(":", 1)[1])
            ex = exams_by_id[eid]
            versions = ex["question_versions"] or {}
            qrefs_pairs = []
            seen_ref: set[tuple[str, int]] = set()
            for qid in ex["question_order"] or []:
                pair = (qid, int(versions.get(qid, 1)))
                if pair in seen_q and pair not in seen_ref:
                    seen_ref.add(pair)
                    qrefs_pairs.append(pair)
            for r in rows:
                pair = (r["question_id"], int(r["question_version"]))
                if pair not in seen_ref:
                    seen_ref.add(pair)
                    qrefs_pairs.append(pair)
            if not qrefs_pairs:
                continue
            ts_candidates = [ex["started_at"], *(r["created_at"] for r in rows)]
            if ex["submitted_at"]:
                ts_candidates.append(ex["submitted_at"])
            started_at = min(ts_candidates)
            submitted_at = max(ts_candidates)
            mode = "mock_exam"
            label = ex["title"] or akey
        elif akey.startswith("practice:"):
            pid = int(akey.split(":", 1)[1])
            pr = practices_by_id[pid]
            if not rows:
                continue
            # Unanswered items in an early-stopped practice set remain eligible for future sets
            # (practice.seen checks item_response only), so only answered items are emitted here.
            seen_ref = set()
            qrefs_pairs = []
            for r in rows:
                pair = (r["question_id"], int(r["question_version"]))
                if pair not in seen_ref:
                    seen_ref.add(pair)
                    qrefs_pairs.append(pair)
            ts_candidates = [pr["created_at"], *(r["created_at"] for r in rows)]
            if pr["completed_at"]:
                ts_candidates.append(pr["completed_at"])
            started_at = min(ts_candidates)
            submitted_at = max(ts_candidates)
            mode = "quiz"
            label = f"Luyện tập {pr['competency_code']}"
        elif akey.startswith("unit:"):
            uid = int(akey.split(":", 1)[1])
            un = units_by_id[uid]
            if not rows:
                continue
            seen_ref = set()
            qrefs_pairs = []
            for r in rows:
                pair = (r["question_id"], int(r["question_version"]))
                if pair not in seen_ref:
                    seen_ref.add(pair)
                    qrefs_pairs.append(pair)
            ts_candidates = [un["started_at"], un["updated_at"], *(r["created_at"] for r in rows)]
            started_at = min(ts_candidates)
            submitted_at = max(ts_candidates)
            mode = "quiz"
            label = un["topic"] or akey
        else:
            if not rows:
                continue
            r0 = rows[0]
            qrefs_pairs = [(r0["question_id"], int(r0["question_version"]))]
            started_at = r0["created_at"]
            submitted_at = r0["created_at"]
            mode = "mock_exam" if r0["context"] in ("mock", "diagnostic") else "quiz"
            label = akey

        if submitted_at > max_ts:
            max_ts = submitted_at

        activities.append({
            "id": akey,
            "learnerId": learner_ref,
            "mode": mode,
            "origin": "business",
            "sourceVerified": True,
            "runId": akey,
            "startedAt": _iso(started_at),
            "submittedAt": _iso(submitted_at),
            "questionRefs": [{"id": qid, "version": qver} for qid, qver in qrefs_pairs],
        })
        pres_activities.append({"id": akey, "label": label})

        answered_pairs: set[tuple[str, int]] = set()
        for r in rows:
            pair = (r["question_id"], int(r["question_version"]))
            answered_pairs.add(pair)
            # prior_exposure was verified against the full lifetime item_response table by
            # observe_response_assistance(), so trimming older activities does not degrade it.
            hist_cov = r["history_coverage"]
            support_events = _clean_support_events(r["support_events"])
            support_status = r["support_log_status"]
            if r["assistance"] == "assisted" and not support_events:
                support_events = [{"kind": "hint", "at": _iso(r["created_at"])}]
                if support_status == "unknown":
                    support_status = "complete"
            elif support_status == "unknown" and r["assistance"] == "no_platform_hint":
                support_status = "complete"
            responses_out.append({
                "id": f"resp:{r['id']}",
                "eventId": f"ev:resp:{r['id']}",
                "revision": 1,
                "activityId": akey,
                "questionId": r["question_id"],
                "questionVersion": int(r["question_version"]),
                "submittedAt": _iso(r["created_at"]),
                "status": "submitted" if r["chosen"] is not None else "blank",
                "selectedOptionId": r["chosen"],
                "historyCoverage": hist_cov,
                "priorExposure": r["prior_exposure"],
                "supportLogStatus": support_status,
                "supportEvents": support_events,
                "gradingOrigin": "business",
            })

        # Synthesize explicit blank responses for unanswered items in submitted exams.
        if akey.startswith("exam:"):
            for qid, qver in qrefs_pairs:
                if (qid, qver) not in answered_pairs:
                    seen_ts = first_seen_at.get(qid)
                    prior = "known" if (seen_ts is not None and seen_ts < started_at) else "none_known"
                    responses_out.append({
                        "id": f"blank:{akey}:{qid}:{qver}",
                        "eventId": f"ev:blank:{akey}:{qid}:{qver}",
                        "revision": 1,
                        "activityId": akey,
                        "questionId": qid,
                        "questionVersion": qver,
                        "submittedAt": _iso(submitted_at),
                        "status": "blank",
                        "selectedOptionId": None,
                        "historyCoverage": "complete",
                        "priorExposure": prior,
                        "supportLogStatus": "complete",
                        "supportEvents": [],
                        "gradingOrigin": "business",
                    })

    if not activities:
        return None

    sorted_topics = sorted(topic_ids)
    return {
        "schemaVersion": "3.0",
        "learner": {"id": learner_ref},
        "asOf": _iso(max_ts),
        "bank": {
            "topics": [{"id": tid} for tid in sorted_topics],
            "questions": bank_questions,
        },
        "activities": activities,
        "responses": responses_out,
        "presentation": {
            "learnerName": learner_ref,
            "topics": [{"id": tid, "label": node_names.get(tid, tid)} for tid in sorted_topics],
            "questions": pres_questions,
            "activities": pres_activities,
        },
    }


def refresh_teaching_profile(conn, learner_id: int, now: datetime | None = None) -> dict | None:
    """Recompute DGNL profiles from real DB history and persist into learner_teaching_profile."""
    now = now or datetime.now(timezone.utc)
    # Serialize with PUT /me/teaching-profile and concurrent submissions.
    locked = conn.execute("select id from learner where id = %s for update", (learner_id,)).fetchone()
    if not locked:
        return None
    request = build_assessment_request(conn, learner_id, now)
    if request is None:
        return None

    assessed = _assess_profiles(request)
    normalized = normalize_profiles(assessed)
    existing = teaching_profiles.get(conn, learner_id)
    as_of_dt = datetime.fromisoformat(request["asOf"].replace("Z", "+00:00"))
    stamped_at = max(
        ts for ts in (now, as_of_dt, existing["updated_at"] if existing else None) if ts is not None
    )
    teaching_profiles.put(conn, learner_id, normalized, stamped_at, source="business")
    return normalized


def safe_refresh_teaching_profile(conn, learner_id: int, now: datetime | None = None) -> dict | None:
    """Best-effort refresh using a savepoint so a DGNL error never breaks exam/practice hand-in."""
    try:
        with conn.transaction():
            return refresh_teaching_profile(conn, learner_id, now)
    except Exception:
        log.exception("dgnl_profile_refresh_failed", extra={"learner_id": learner_id})
        return None

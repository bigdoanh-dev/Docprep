"""Deterministic Python engine. No subprocess, Node.js, filesystem, DB or LLM."""
from collections import defaultdict
from math import isfinite

from . import bloom, structured
from .policy import FRAMEWORK, POLICY, POLICY_VERSION, policy_dict
from .utils import fingerprint, ratio, ref, stamp
from .validation import prepare

REASONS = {
    "selected": "Được chọn: câu mới, tự làm và nằm trong cửa sổ.",
    "repeat": "Đã gặp câu hoặc nhóm câu này; giữ ở lịch sử luyện lại.",
    "hint": "Có gợi ý trước lúc nộp; giữ ở nhóm có trợ giúp.",
    "solution": "Đã xem lời giải trước lúc nộp; không dùng như tự làm mới.",
    "unknown": "Nhật ký hỗ trợ hoặc lịch sử chưa đầy đủ.",
    "chat": "Nguồn Chat hoặc Quiz chatbot; không dùng đánh giá.",
    "source": "Chưa xác minh được nguồn nghiệp vụ hoặc chuỗi nguồn không hợp lệ.",
    "ai": "Kết quả có nguồn chấm AI; giữ ngoài đánh giá.",
    "invalid_question": "Câu chưa được duyệt hoặc đáp án không hợp lệ.",
    "format": "Bộ chấm hiện chưa hỗ trợ định dạng này.",
    "no_answer": "Chưa có câu trả lời chấm được; không tự coi là sai kiến thức.",
    "invalid_option": "Phương án đã chọn không thuộc phiên bản câu được giao.",
    "dependent": "Cùng nhóm phụ thuộc đã có đại diện.",
    "outside_window": "Đại diện cũ nằm ngoài cửa sổ gần nhất.",
}


def dependency_groups(questions):
    parent = {}

    def find(key):
        parent.setdefault(key, key)
        node = key
        while parent[node] != node:
            node = parent[node]
        while parent[key] != key:
            next_key = parent[key]
            parent[key] = node
            key = next_key
        return node

    for q in questions:
        family = "family:" + q["familyId"]
        find(family)
        if q.get("caseGroupId"):
            parent[find(family)] = find("case:" + q["caseGroupId"])
    return {ref(q["id"], q["version"]): find("family:" + q["familyId"]) for q in questions}


def route(activity, activities):
    seen = set()
    current = activity
    while current:
        if current["id"] in seen:
            return {"reason": "source"}
        seen.add(current["id"])
        if current["mode"] in ("chat", "chat_quiz") or current["origin"] == "chatbot":
            return {"reason": "chat"}
        if current.get("sourceVerified") is not True or current["origin"] != "business":
            return {"reason": "source"}
        if not current.get("parentActivityId"):
            break
        current = activities.get(current["parentActivityId"])
        if not current:
            return {"reason": "source"}
    if activity["mode"] in ("quiz", "review"):
        return {"kind": "learning"}
    return {"kind": "mock_exam"} if activity["mode"] == "mock_exam" else {"reason": "source"}


def ordered(e):
    return stamp(e["performedAt"]), e["id"]


def calculate(x, cutoff):
    acts = {a["id"]: a for a in x["activities"]}
    qs = {ref(q["id"], q["version"]): q for q in x["bank"]["questions"]}
    groups = dependency_groups(x["bank"]["questions"])
    qview = {ref(q["id"], q["version"]): q for q in x["presentation"].get("questions", [])}
    aview = {a["id"]: a for a in x["presentation"].get("activities", [])}
    current, received = {}, 0
    for r in x["responses"]:
        if stamp(r["submittedAt"]) > cutoff or stamp(acts[r["activityId"]]["submittedAt"]) > cutoff:
            continue
        received += 1
        if r["id"] not in current or current[r["id"]]["revision"] < r["revision"]:
            current[r["id"]] = r
    rows = sorted(current.values(), key=lambda r: (stamp(r["submittedAt"]), r["id"]))
    support = defaultdict(list)
    for r in rows:
        support[(r["activityId"], groups[ref(r["questionId"], r["questionVersion"])])].extend(r.get("supportEvents", []))
    exposure, evidence = set(), []
    for r in rows:
        a, q = acts[r["activityId"]], qs[ref(r["questionId"], r["questionVersion"])]
        group = groups[ref(q["id"], q["version"])]
        source, view = route(a, acts), qview.get(ref(q["id"], q["version"]), {})
        e = {key: r[key] for key in ("id", "revision", "activityId", "questionId", "questionVersion", "status", "selectedOptionId") if key in r}
        e.update(performedAt=r["submittedAt"], runId=a["runId"], sourceMode=a["mode"], profileKind=source.get("kind"),
                 topicId=q["topicId"], difficulty=q["difficultyLabel"], bloomLevel=q.get("bloomLevel"), dependencyUnitId=group,
                 questionText=view.get("text", f"Câu {q['id']}"), activityLabel=aview.get(a["id"], {}).get("label", a["id"]),
                 optionText=next((o.get("text") for o in view.get("options", []) if o.get("id") == r.get("selectedOptionId")), None) or r.get("selectedOptionId") or "Chưa có lựa chọn",
                 grade="ungraded", gradeable=False, condition="unknown", exposure="unknown", candidate=False, representative=False, selected=False, reasons=[])
        option_ids = {o["id"] for o in q["options"]}
        reason = source.get("reason")
        if not reason:
            if r.get("gradingOrigin") == "ai":
                reason = "ai"
            elif q["validity"] != "approved" or q.get("correctOptionId") not in option_ids:
                reason = "invalid_question"
            elif q["format"] != "single_choice":
                reason = "format"
            elif r["status"] != "submitted":
                reason = "no_answer"
            elif r.get("selectedOptionId") not in option_ids:
                reason = "invalid_option"
        if reason:
            e["reasons"].append(reason)
        else:
            e["gradeable"] = True
            e["grade"] = "correct" if r["selectedOptionId"] == q["correctOptionId"] else "incorrect"
        if "reason" not in source:
            kinds = {z["kind"] for z in support[(a["id"], group)] if stamp(z["at"]) <= stamp(r["submittedAt"])}
            e["condition"] = "solution" if "solution" in kinds else "assisted" if "hint" in kinds else "independent" if r.get("supportLogStatus") == "complete" else "unknown"
            e["exposure"] = "repeat" if r.get("priorExposure") == "known" or group in exposure else "new" if r.get("historyCoverage") == "complete" and r.get("priorExposure") == "none_known" else "unknown"
            e["candidate"] = e["gradeable"] and e["condition"] == "independent" and e["exposure"] == "new"
            if e["gradeable"] and not e["candidate"]:
                e["reasons"].append("solution" if e["condition"] == "solution" else "hint" if e["condition"] == "assisted" else "unknown" if e["condition"] == "unknown" or e["exposure"] == "unknown" else "repeat")
            if r["status"] != "not_presented":
                exposure.add(group)
        evidence.append(e)
    for kind in ("learning", "mock_exam"):
        for t in x["bank"]["topics"]:
            candidates = sorted((e for e in evidence if e["profileKind"] == kind and e["topicId"] == t["id"] and e["candidate"]), key=ordered)
            seen = set()
            for e in candidates:
                if e["dependencyUnitId"] in seen:
                    e["reasons"].append("dependent")
                else:
                    seen.add(e["dependencyUnitId"])
                    e["representative"] = True
            for i, e in enumerate(reversed([e for e in candidates if e["representative"]])):
                e["selected"] = i < POLICY.maxIndependentUnits
                e["reasons"].append("selected" if e["selected"] else "outside_window")
    for e in evidence:
        e["explanation"] = " ".join(REASONS[key] for key in e["reasons"])
    return {"evidence": evidence, "received": received, "acts": acts, "qs": qs}


def metrics(rows):
    selected = [e for e in rows if e["selected"]]
    n, m, k = len(selected), sum(e["grade"] == "correct" for e in selected), len({e["runId"] for e in selected})
    bands = []
    for difficulty in ("easy", "medium", "hard", "unknown"):
        es = [e for e in selected if e["difficulty"] == difficulty]
        correct = sum(e["grade"] == "correct" for e in es)
        bands.append({"difficulty": difficulty, "count": len(es), "correct": correct, "incorrect": len(es) - correct,
                      "rate": ratio(correct, len(es)), "evidenceRefs": [e["id"] for e in es]})
    enough = n >= POLICY.minIndependentUnitsForDisplay and k >= POLICY.minMeasurementRunsForDisplay
    return {"independentUnitCount": n, "metCount": m, "notMetCount": n - m, "measurementRunCount": k,
            "observedRate": ratio(m, n), "dataStatus": "no_evidence" if not n else "sufficient_for_description" if enough else "insufficient_evidence",
            "difficultyKnownCount": sum(e["difficulty"] != "unknown" for e in selected), "difficultyBreakdown": bands,
            "evidenceRefs": [e["id"] for e in selected], "gradeableCount": sum(e["gradeable"] for e in rows),
            "practice": {"repeatedCount": sum(e["gradeable"] and e["exposure"] == "repeat" for e in rows),
                         "assistedCount": sum(e["gradeable"] and e["condition"] in ("assisted", "solution") for e in rows),
                         "unknownCount": sum(e["gradeable"] and (e["condition"] == "unknown" or e["exposure"] == "unknown") for e in rows)}}


def positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def reports(x, calc):
    points = {ref(q["id"], q["version"]): q.get("points") for q in x["reporting"].get("questions", [])}
    limits = {a["id"]: a.get("timeLimitSeconds") for a in x["reporting"].get("activities", [])}
    labels = {a["id"]: a.get("label") for a in x["presentation"].get("activities", [])}
    result = []
    for a in x["activities"]:
        source = route(a, calc["acts"])
        if stamp(a["submittedAt"]) > stamp(x["asOf"]) or not source.get("kind"):
            continue
        rows = [e for e in calc["evidence"] if e["activityId"] == a["id"]]
        eligible = correct = incorrect = score = maximum = 0
        weighted = True
        completion = dict.fromkeys(("submitted", "blank", "technical_error", "not_presented", "missing", "invalid"), 0)
        by_topic = {}
        for qr in a["questionRefs"]:
            q = calc["qs"][ref(qr["id"], qr["version"])]
            if q["validity"] != "approved" or q["format"] != "single_choice" or q.get("correctOptionId") not in {o["id"] for o in q["options"]}:
                continue
            eligible += 1
            by_topic.setdefault(q["topicId"], {"topicId": q["topicId"], "total": 0, "correct": 0})["total"] += 1
            matching = sorted((e for e in rows if e["questionId"] == q["id"] and e["questionVersion"] == q["version"]), key=ordered)
            e = matching[-1] if matching else None
            p = points.get(ref(q["id"], q["version"]))
            if positive(p):
                maximum += p
            else:
                weighted = False
            if e is None:
                completion["missing"] += 1
            elif e["gradeable"]:
                completion["submitted"] += 1
                if e["grade"] == "correct":
                    correct += 1
                    by_topic[q["topicId"]]["correct"] += 1
                    if positive(p):
                        score += p
                else:
                    incorrect += 1
            elif e["status"] in ("blank", "technical_error", "not_presented"):
                completion[e["status"]] += 1
            else:
                completion["invalid"] += 1
        elapsed = stamp(a["submittedAt"]) - stamp(a["startedAt"])
        limit = limits.get(a["id"]) if positive(limits.get(a["id"])) else None
        result.append({"activityId": a["id"], "runId": a["runId"], "profileKind": source["kind"], "label": labels.get(a["id"]) or a["id"],
                       "submittedAt": a["submittedAt"], "eligibleCount": eligible, "correctCount": correct, "incorrectCount": incorrect,
                       "rate": ratio(correct, eligible), "score": score if weighted and eligible else None,
                       "maxScore": maximum if weighted and eligible else None, "completion": completion, "elapsedSeconds": elapsed,
                       "timeLimitSeconds": limit, "withinTimeLimit": elapsed <= limit if limit is not None else None,
                       "byTopic": list(by_topic.values()), "requiresDataReview": completion["technical_error"] + completion["invalid"] > 0})
    return result


def compare(a, b):
    ma, mb = a["metrics"], b["metrics"]
    ba, bb = a["bloomEvidence"], b["bloomEvidence"]
    enough = all(m["dataStatus"] == "sufficient_for_description" for m in (ma, mb))
    known = all(m["independentUnitCount"] > 0 and m["difficultyKnownCount"] == m["independentUnitCount"] for m in (ma, mb))
    mix = known and all(abs(da["count"] / ma["independentUnitCount"] - db["count"] / mb["independentUnitCount"]) <= POLICY.mixTolerance for da, db in zip(ma["difficultyBreakdown"][:3], mb["difficultyBreakdown"][:3]))
    bloom_known = all(be["selectedTaskCount"] > 0 and not be["unlabelledTaskCount"] for be in (ba, bb))
    bloom_mix = bloom_known and all(abs(la["independentTaskCount"] / ba["selectedTaskCount"] - lb["independentTaskCount"] / bb["selectedTaskCount"]) <= POLICY.mixTolerance for la, lb in zip(ba["levels"], bb["levels"]))
    comparable = bool(enough and known and mix and bloom_mix)
    gap = ma["observedRate"] - mb["observedRate"] if comparable else None
    if not enough:
        title, advice = "Bổ sung dữ liệu ở phía còn thiếu", "Làm thêm câu mới, tự trả lời trước gợi ý ở nhiều lượt. Chưa dùng tỷ lệ ít mẫu để kết luận trình độ."
    elif not known:
        title, advice = "Cần bổ sung độ khó trước khi đối chiếu", "Giữ nhóm chưa rõ độ khó riêng; không tự đổi từ tên câu hoặc Bloom cũ."
    elif not bloom_known:
        title, advice = "Cần bổ sung Bloom của câu trước khi đối chiếu", "Gắn nhãn B1–B5 cho các câu chưa được phân loại; không tự suy từ độ khó."
    elif not mix:
        title, advice = "Hai phía đang dùng cơ cấu độ khó khác nhau", "Chọn các lượt có cơ cấu dễ/trung bình/khó tương đồng trước khi diễn giải chênh lệch."
    elif not bloom_mix:
        title, advice = "Hai phía đang kiểm tra cơ cấu Bloom khác nhau", "Đối chiếu theo cùng mức Bloom của câu hoặc chọn các lượt có cơ cấu Bloom tương đồng; chưa diễn giải chênh lệch tổng."
    else:
        title = "Ưu tiên luyện trong điều kiện kiểm tra" if gap >= POLICY.adviceGapThreshold else "Đối chiếu lại các lượt ôn tập" if gap <= -POLICY.adviceGapThreshold else "Tiếp tục luyện đều theo chủ đề"
        advice = "Chọn câu mới ở cùng chủ đề và nhóm độ khó còn thấp trong Test; sau đó thử một bài tổng hợp. Dữ liệu chưa xác định nguyên nhân của chênh lệch." if gap >= POLICY.adviceGapThreshold else "Xem nhóm độ khó có kết quả thấp, bổ sung nhiệm vụ mới rồi đối chiếu lại ở điều kiện tương đồng."
    return {"topicId": a["topicId"], "comparable": comparable, "gapPercentagePoints": gap * 100 if gap is not None else None,
            "title": title, "advice": advice, "mixTolerance": POLICY.mixTolerance, "bloomMixComparable": bool(bloom_mix),
            "interpretation": "Chênh lệch mô tả mẫu; không phải phép đo Bloom hoặc kết luận nguyên nhân."}


def assess_profiles(raw: dict) -> dict:
    x, warnings = prepare(raw)
    calc = calculate(x, stamp(x["asOf"]))
    old = calculate(x, stamp(x["baselineAsOf"])) if x.get("baselineAsOf") else None
    structured.attach(x, calc["evidence"])
    labels = {t["id"]: t.get("label", t["id"]) for t in x["presentation"].get("topics", [])}

    def build(kind):
        topics = []
        for t in x["bank"]["topics"]:
            rows = [e for e in calc["evidence"] if e["profileKind"] == kind and e["topicId"] == t["id"]]
            m, be = metrics(rows), bloom.observations(rows)
            baseline = metrics([e for e in old["evidence"] if e["profileKind"] == kind and e["topicId"] == t["id"]]) if old else None
            topics.append({"topicId": t["id"], "topicLabel": labels.get(t["id"], t["id"]), "metrics": m, "bloomEvidence": be,
                           "structuredEvidence": structured.summarize(x, rows, t["id"]), "bloomEstimate": bloom.summarize(be),
                           "baseline": {"observedRate": baseline["observedRate"], "independentUnitCount": baseline["independentUnitCount"],
                                        "deltaRate": m["observedRate"] - baseline["observedRate"] if m["observedRate"] is not None and baseline["observedRate"] is not None else None} if baseline else None})
        return {"schemaVersion": "3.0", "learnerId": x["learner"]["id"], "profileKind": kind, "asOf": x["asOf"], "topics": topics,
                "profileVersion": fingerprint({"kind": kind, "asOf": x["asOf"], "policy": policy_dict(), "topics": topics})}

    profiles = {"schemaVersion": "3.0", "learnerId": x["learner"]["id"], "learnerName": x["presentation"].get("learnerName", x["learner"]["id"]),
                "bloomFrameworkVersion": FRAMEWORK, "learningProfile": build("learning"), "mockExamProfile": build("mock_exam")}
    activity_reports = reports(x, calc)
    profiles["mockExamProfile"]["examPerformance"] = {"scope": "whole_exam_execution_only", "recentExamSummaries": sorted(
        (a for a in activity_reports if a["profileKind"] == "mock_exam"), key=lambda a: stamp(a["submittedAt"]), reverse=True)[:POLICY.maxRecentExamReports]}
    profiles["mockExamProfile"]["profileVersion"] = fingerprint({"version": profiles["mockExamProfile"]["profileVersion"], "examPerformance": profiles["mockExamProfile"]["examPerformance"]})
    es = calc["evidence"]
    diagnostics = {"inputCount": len(x["responses"]), "receivedCount": calc["received"], "effectiveCount": len(es),
                   "mergedCount": calc["received"] - len(es), "afterCutoffCount": len(x["responses"]) - calc["received"],
                   "sourceExcludedCount": sum(not e["profileKind"] or "ai" in e["reasons"] for e in es),
                   "gradedCount": sum(e["gradeable"] for e in es), "candidateCount": sum(e["candidate"] for e in es),
                   "representativeCount": sum(e["representative"] for e in es), "selectedCount": sum(e["selected"] for e in es)}
    stages = [("input", "Nhận dữ liệu", len(es)), ("source", "Chấm đúng nguồn", diagnostics["gradedCount"]),
              ("conditions", "Chọn tự làm mới", diagnostics["candidateCount"]), ("window", "Lọc phụ thuộc", diagnostics["selectedCount"]),
              ("metrics", "Tính chỉ số", 2 * len(x["bank"]["topics"])),
              ("structured", "Chấm lý do và bước giải", sum(e["structuredEvidence"]["status"] == "scored_components" for e in es)),
              ("output", "Xuất hai hồ sơ", 2)]
    return {"schemaVersion": "3.0", "meta": {"asOf": x["asOf"], "learnerName": profiles["learnerName"], "policy": policy_dict(),
            "warnings": warnings, "mode": "deterministic-experimental-bloom-rules", "structuredEvidenceVersion": "1.0",
            "questionBloomVersion": "1.0", "bloomValidationStatus": "experimental_not_validated", "policyVersion": POLICY_VERSION,
            "policySource": "hardcoded", "implementation": "python-fastapi"}, "profiles": profiles,
            "comparisons": [compare(a, b) for a, b in zip(profiles["learningProfile"]["topics"], profiles["mockExamProfile"]["topics"])],
            "activityReports": activity_reports, "evidence": es, "diagnostics": diagnostics,
            "steps": [{"id": key, "title": title, "count": count} for key, title, count in stages]}

from .policy import FRAMEWORK, LABELS, POLICY
from .utils import percent, ratio

METHOD_VERSION = "bloom-question-rules-demo-v1"


def observations(rows):
    selected = [e for e in rows if e["selected"]]
    unlabelled = [e for e in selected if not e["bloomLevel"]]
    levels = []
    for index, label in enumerate(LABELS, 1):
        level = f"B{index}"
        es = [e for e in selected if e["bloomLevel"] == level]
        correct = sum(e["grade"] == "correct" for e in es)
        levels.append({"bloomLevel": level, "label": label, "independentTaskCount": len(es),
                       "correctCount": correct, "incorrectCount": len(es) - correct,
                       "measurementRunCount": len({e["runId"] for e in es}), "observedRate": ratio(correct, len(es)),
                       "evidenceRefs": [e["id"] for e in es]})
    return {"frameworkVersion": FRAMEWORK, "meaning": "Cấp độ yêu cầu của câu hỏi; không phải mức thành thạo của người học.",
            "selectedTaskCount": len(selected), "unlabelledTaskCount": len(unlabelled),
            "unlabelledEvidenceRefs": [e["id"] for e in unlabelled], "levels": levels}


def summarize(evidence):
    rule = POLICY.bloomSummary
    levels = []
    for item in evidence["levels"]:
        n, m, k, rate = (item[key] for key in ("independentTaskCount", "correctCount", "measurementRunCount", "observedRate"))
        checks = {"sampleCountMet": n >= rule.minIndependentTasks, "runCountMet": k >= rule.minMeasurementRuns,
                  "rateMet": rate is not None and rate >= rule.minCorrectRate}
        status = "no_evidence" if not n else "insufficient_evidence" if not checks["sampleCountMet"] or not checks["runCountMet"] else "meets_demo_rule" if checks["rateMet"] else "threshold_not_met"
        facts = f"{m}/{n} câu đúng" + (f" = {percent(rate)}" if rate is not None else "") + f"; {k} lượt"
        level = item["bloomLevel"]
        if status == "no_evidence":
            reason = f"{level}: chưa có mẫu tự làm mới được chọn."
        elif status == "insufficient_evidence":
            reason = f"{level}: {facts}. Cần ít nhất {rule.minIndependentTasks} câu và {rule.minMeasurementRuns} lượt ở chính mức này."
        elif status == "threshold_not_met":
            reason = f"{level}: {facts}, dưới ngưỡng {percent(rule.minCorrectRate)}."
        else:
            reason = f"{level}: {facts}. Đáp ứng quy tắc thử nghiệm."
        levels.append({"level": level, "label": item["label"], **{key: item[key] for key in (
            "independentTaskCount", "correctCount", "incorrectCount", "measurementRunCount", "observedRate", "evidenceRefs")},
            "checks": checks, "status": status, "reason": reason})
    supported = [l for l in levels if l["status"] == "meets_demo_rule"]
    under = [l for l in levels if l["status"] == "threshold_not_met"]
    insufficient = [l for l in levels if l["status"] == "insufficient_evidence"]
    unobserved = [l["level"] for l in levels if l["status"] == "no_evidence"]
    selected = supported[-1] if supported else None
    status = "estimated_demo" if selected else "threshold_not_met" if under else "insufficient_evidence" if insufficient else "unclassified_evidence" if evidence["unlabelledTaskCount"] else "no_evidence"
    if selected:
        reason = selected["reason"] + " Chọn mức cao nhất trong các mức đáp ứng quy tắc, không suy các mức chưa kiểm tra."
        if under:
            reason += " Các mức " + ", ".join(l["level"] for l in under) + " chưa đạt ngưỡng; vẫn giữ riêng để kiểm tra lại."
        if insufficient:
            reason += " Các mức " + ", ".join(l["level"] for l in insufficient) + " còn thiếu mẫu/lượt."
    elif under:
        reason = "Chưa đạt ngưỡng xác nhận " + ", ".join(l["level"] for l in under) + ". " + " ".join(l["reason"] for l in under) + " Không tự gán xuống B1 hoặc B2."
    elif insufficient:
        reason = "Chưa đủ mẫu hoặc lượt ở từng mức đã kiểm tra. " + " ".join(l["reason"] for l in insufficient)
    elif status == "unclassified_evidence":
        reason = "Có mẫu bài làm nhưng chưa có nhãn B1–B5; cần phân loại câu trước khi tổng kết."
    else:
        reason = "Chưa có mẫu tự làm mới đủ điều kiện trong chủ đề và hồ sơ này."
    if evidence["unlabelledTaskCount"]:
        reason += f" Có {evidence['unlabelledTaskCount']} mẫu chưa có nhãn, chưa được dùng để xác nhận mức."
    next_level = levels[levels.index(selected) + 1] if selected and levels.index(selected) < 4 else None
    target = None
    if next_level:
        text = f"{next_level['level']} · {next_level['label']}"
        target = {"level": next_level["level"], "label": next_level["label"], "status": next_level["status"],
                  "reason": f"Củng cố {text}: {next_level['correctCount']}/{next_level['independentTaskCount']} câu đúng, cần từ {percent(rule.minCorrectRate)}." if next_level["status"] == "threshold_not_met" else f"Bổ sung câu mới ở {text}: cần đủ {rule.minIndependentTasks} câu qua {rule.minMeasurementRuns} lượt trước khi kết luận."}
    display = f"{selected['level']} · {selected['label']}" if selected else {
        "no_evidence": "Chưa có dữ liệu", "unclassified_evidence": "Chưa có nhãn câu",
        "insufficient_evidence": "Chưa đủ mẫu/lượt", "threshold_not_met": "Chưa đạt ngưỡng " + ", ".join(l["level"] for l in under)}[status]
    message = f"{selected['correctCount']}/{selected['independentTaskCount']} câu đúng ở {selected['level']}, qua {selected['measurementRunCount']} lượt. " + (target["reason"] if target else "Đáp ứng mức cao nhất B5 trong khung demo.") if selected else reason
    sufficient = [l["level"] for l in levels if l["checks"]["sampleCountMet"] and l["checks"]["runCountMet"]]
    return {"estimatedBloomLevel": selected["level"] if selected else None, "status": status, "reason": reason,
            "displayLabel": display, "summaryMessage": message, "nextTarget": target,
            "coverage": {"observedLevels": [l["level"] for l in levels if l["independentTaskCount"]], "sufficientLevels": sufficient,
                         "unobservedLevels": unobserved, "allLevelsSufficient": len(sufficient) == 5},
            "methodVersion": METHOD_VERSION, "validationStatus": "experimental_not_validated",
            "basis": "independent_answer_correctness_by_question_bloom",
            "thresholds": {"minIndependentTasks": rule.minIndependentTasks, "minMeasurementRuns": rule.minMeasurementRuns, "minCorrectRate": rule.minCorrectRate},
            "probabilities": None, "selectedEvidenceRefs": list(selected["evidenceRefs"]) if selected else [],
            "supportedLevels": [l["level"] for l in supported], "underThresholdLevels": [l["level"] for l in under],
            "insufficientLevels": [l["level"] for l in insufficient], "unobservedLevels": unobserved, "levels": levels,
            "interpretation": "Mức tổng kết theo quy tắc demo trên kết luận đúng/sai. Điểm lý do và bước giải giữ riêng; không xác nhận toàn bộ năng lực nhận thức."}

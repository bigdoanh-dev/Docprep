from collections import defaultdict

from .utils import fingerprint, ratio, ref


def attach(x: dict, evidence: list[dict]) -> None:
    questions = {ref(q["id"], q["version"]): q for q in x["bank"]["questions"]}
    rules = {ref(r["id"], r["version"]): r for r in x["bank"].get("scoringRules", [])}
    components = {c["id"]: c for c in x["bank"].get("knowledgeComponents", [])}
    answers = {ref(r["id"], r["revision"]): r for r in x["responses"]}
    for e in evidence:
        q = questions[ref(e["questionId"], e["questionVersion"])]
        e["knowledgeComponents"] = [{"id": cid, "label": components[cid]["label"]} for cid in q.get("knowledgeComponentIds", [])]
        rr = q.get("scoringRuleRef")
        if not rr:
            e["structuredEvidence"] = {"status": "not_collected", "reason": "Câu gốc chưa thu thập lý do và bước giải."}
            continue
        rule = rules[ref(rr["id"], rr["version"])]
        allowed = bool(e["gradeable"] and e["profileKind"] and "ai" not in e["reasons"] and rule["status"] == "approved")
        answer = answers[ref(e["id"], e["revision"])].get("structuredAnswer") or {}

        def make(definition, selected, correct):
            supplied = bool(selected)
            valid = supplied and len(selected) == len(correct) and set(selected) == set(correct)
            return {"prompt": definition["prompt"], "options": definition["options"], "selectedIds": selected,
                    "correctIds": correct, "maxPoints": definition["maxPoints"],
                    "status": "ungraded" if not allowed else "missing" if not supplied else "correct" if valid else "incorrect",
                    "earnedPoints": None if not allowed or not supplied else definition["maxPoints"] if valid else 0}

        steps = {s["stepId"]: s["selectedOptionId"] for s in answer.get("stepResponses", [])}
        e["structuredEvidence"] = {
            "status": "scored_components" if allowed else "ungraded",
            "reason": "Chấm từng phần riêng; phần thiếu giữ null. Không dùng tổng điểm để gán Bloom." if allowed else "Nguồn/câu/kết quả chưa hợp lệ hoặc quy tắc chưa được duyệt.",
            "ruleRef": dict(rr), "ruleLabel": rule["label"], "definitionHash": fingerprint(rule, 64),
            "method": rule["method"], "includedInProfile": allowed and e["selected"],
            "conclusionCorrect": e["grade"] == "correct" if e["gradeable"] else None,
            "reasonSelection": make(rule["reason"], answer.get("selectedReasonIds", []), rule["reason"]["correctOptionIds"]),
            "steps": [{"stepId": s["id"], **make(s, [steps[s["id"]]] if s["id"] in steps else [], [s["correctOptionId"]])} for s in rule["steps"]],
        }


def totals(parts):
    scored = [p for p in parts if p["status"] in ("correct", "incorrect")]
    earned = sum(p["earnedPoints"] for p in scored)
    maximum = sum(p["maxPoints"] for p in scored)
    return {"offeredCount": len(parts), "answeredCount": len(scored), "missingCount": len(parts) - len(scored),
            "earnedPoints": earned, "answeredMaxPoints": maximum, "offeredMaxPoints": sum(p["maxPoints"] for p in parts),
            "observedRate": ratio(earned, maximum), "completionRate": ratio(len(scored), len(parts))}


def summarize(x, rows, topic_id):
    selected = [e for e in rows if e["selected"]]
    scored = [e for e in selected if e["structuredEvidence"]["status"] == "scored_components"]
    groups = defaultdict(list)
    for e in scored:
        rr = e["structuredEvidence"]["ruleRef"]
        groups[ref(rr["id"], rr["version"])].append(e)
    coverage = []
    for c in x["bank"].get("knowledgeComponents", []):
        if c["topicId"] != topic_id:
            continue
        matched = [e for e in selected if any(k["id"] == c["id"] for k in e["knowledgeComponents"])]
        coverage.append({"id": c["id"], "label": c["label"], "selectedTaskCount": len(matched),
                         "correctConclusionCount": sum(e["grade"] == "correct" for e in matched),
                         "tasksWithApprovedRule": sum(e["structuredEvidence"]["status"] == "scored_components" for e in matched),
                         "evidenceRefs": [e["id"] for e in matched]})
    by_rule = []
    for es in groups.values():
        s = es[0]["structuredEvidence"]
        by_rule.append({"ruleRef": s["ruleRef"], "ruleLabel": s["ruleLabel"], "definitionHash": s["definitionHash"],
                        "selectedTaskCount": len(es), "reasonSelection": totals([e["structuredEvidence"]["reasonSelection"] for e in es]),
                        "steps": totals([p for e in es for p in e["structuredEvidence"]["steps"]]), "evidenceRefs": [e["id"] for e in es]})
    return {"method": "structured-observations-v1", "selectedTaskCount": len(selected), "tasksWithApprovedRule": len(scored),
            "knowledgeComponents": coverage, "byRuleVersion": by_rule,
            "interpretation": "Chỉ mô tả phần đã kiểm tra. Không cộng các nội dung chồng nhau; không trộn điểm khác phiên bản quy tắc; chưa suy ra Bloom."}

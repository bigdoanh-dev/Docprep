from pydantic import ValidationError

from .errors import InputError
from .policy import FRAMEWORK
from .schemas import AssessmentRequest
from .utils import canonical, ref, stamp


def prepare(raw) -> tuple[dict, list[str]]:
    try:
        model = AssessmentRequest.model_validate(raw)
    except ValidationError as error:
        raise InputError([
            {"path": ".".join(map(str, e["loc"])) or "$", "message": e["msg"]}
            for e in error.errors(include_url=False, include_context=False, include_input=False)
        ]) from error
    x = model.model_dump(mode="json", exclude_unset=True)
    issues = []

    def add(path, message):
        issues.append({"path": path, "message": message})

    def unique(rows, path, key=lambda row: row["id"]):
        seen = set()
        for row in rows:
            item = key(row)
            if item in seen:
                add(path, "Trùng ID hoặc phiên bản")
            seen.add(item)

    def choices(part, path, many=False):
        ids = [v["id"] for v in part["options"]]
        if len(ids) != len(set(ids)):
            add(path, "Phương án cần ID không trùng")
        correct = part["correctOptionIds"] if many else [part["correctOptionId"]]
        if len(correct) != len(set(correct)) or any(v not in ids for v in correct):
            add(path, "Đáp án quy tắc phải thuộc lựa chọn và không trùng")

    bank = x["bank"]
    for key in ("topics", "questions", "knowledgeComponents", "scoringRules"):
        bank.setdefault(key, [])
    unique(bank["topics"], "bank.topics")
    unique(bank["questions"], "bank.questions", lambda q: ref(q["id"], q["version"]))
    unique(bank["knowledgeComponents"], "bank.knowledgeComponents")
    unique(bank["scoringRules"], "bank.scoringRules", lambda r: ref(r["id"], r["version"]))
    unique(x["activities"], "activities")
    unique(x["activities"], "activities.runId", lambda a: a["runId"])
    topics = {t["id"] for t in bank["topics"]}
    questions = {ref(q["id"], q["version"]): q for q in bank["questions"]}
    activities = {a["id"]: a for a in x["activities"]}
    components = {c["id"]: c for c in bank["knowledgeComponents"]}
    rules = {ref(r["id"], r["version"]): r for r in bank["scoringRules"]}
    if x.get("baselineAsOf") and stamp(x["baselineAsOf"]) >= stamp(x["asOf"]):
        add("baselineAsOf", "Mốc cũ phải trước mốc hiện tại")
    for c in components.values():
        if c["topicId"] not in topics:
            add("bank.knowledgeComponents", "Nội dung phải thuộc chủ đề đã khai báo")
    for rule in rules.values():
        if rule["topicId"] not in topics:
            add("bank.scoringRules", "Quy tắc không thuộc chủ đề đã khai báo")
        unique(rule["steps"], "bank.scoringRules.steps")
        choices(rule["reason"], "bank.scoringRules.reason", True)
        for step in rule["steps"]:
            choices(step, "bank.scoringRules.steps")
    for q in bank["questions"]:
        if q["topicId"] not in topics:
            add("bank.questions.topicId", "Chủ đề không thuộc danh mục")
        if bank.get("bloomFrameworkVersion") == FRAMEWORK and not q.get("bloomLevel"):
            add("bank.questions.bloomLevel", "Khung B1–B5 yêu cầu nhãn trên từng câu")
        unique(q["options"], "bank.questions.options")
        component_ids = q.get("knowledgeComponentIds", [])
        if len(component_ids) != len(set(component_ids)) or any(
            components.get(cid, {}).get("topicId") != q["topicId"] for cid in component_ids
        ):
            add("bank.questions.knowledgeComponentIds", "Nội dung cần tồn tại, cùng chủ đề và không trùng")
        if q.get("scoringRuleRef"):
            rr = q["scoringRuleRef"]
            rule = rules.get(ref(rr["id"], rr["version"]))
            if not rule or rule["topicId"] != q["topicId"] or not component_ids:
                add("bank.questions.scoringRuleRef", "Cần quy tắc đúng phiên bản/chủ đề và nội dung kiến thức")
    for a in x["activities"]:
        if a["learnerId"] != x["learner"]["id"]:
            add("activities.learnerId", "Bài làm không thuộc người học của snapshot")
        if stamp(a["startedAt"]) > stamp(a["submittedAt"]):
            add("activities", "Bắt đầu không được sau nộp bài")
        refs = [ref(q["id"], q["version"]) for q in a["questionRefs"]]
        if len(refs) != len(set(refs)) or any(q not in questions for q in refs):
            add("activities.questionRefs", "Câu phải tồn tại đúng phiên bản và không giao trùng")
    events, revisions = {}, {}
    for r in x["responses"]:
        a = activities.get(r["activityId"])
        q = questions.get(ref(r["questionId"], r["questionVersion"]))
        if not a or not q or not any(
            z["id"] == r["questionId"] and z["version"] == r["questionVersion"] for z in a["questionRefs"]
        ):
            add("responses", "Phản hồi phải thuộc đúng bài và câu đã giao")
        if a and not stamp(a["startedAt"]) <= stamp(r["submittedAt"]) <= stamp(a["submittedAt"]):
            add("responses.submittedAt", "Thời điểm phản hồi phải nằm trong bài")
        value = canonical({k: v for k, v in r.items() if k != "eventId"})
        for cache, key in ((events, r["eventId"]), (revisions, ref(r["id"], r["revision"]))):
            if key in cache and cache[key] != value:
                add("responses", "Cùng sự kiện hoặc ID/revision có nội dung mâu thuẫn")
            cache[key] = value
        answer = r.get("structuredAnswer")
        if answer is None:
            continue
        rr = q.get("scoringRuleRef") if q else None
        rule = rules.get(ref(rr["id"], rr["version"])) if rr else None
        if not rule or r["status"] != "submitted":
            add("responses.structuredAnswer", "Phần giải cần bản nộp và quy tắc hợp lệ")
            continue
        selected = answer.get("selectedReasonIds", [])
        if len(selected) != len(set(selected)) or any(v not in {o["id"] for o in rule["reason"]["options"]} for v in selected):
            add("responses.structuredAnswer", "Lựa chọn lý do không hợp lệ hoặc trùng")
        steps = {s["id"]: s for s in rule["steps"]}
        seen = set()
        for step in answer.get("stepResponses", []):
            definition = steps.get(step["stepId"])
            if not definition or step["stepId"] in seen or step["selectedOptionId"] not in {o["id"] for o in definition["options"]}:
                add("responses.structuredAnswer", "Bước giải hoặc lựa chọn không hợp lệ/trùng")
            seen.add(step["stepId"])
    # Presentation/reporting are metadata, but shape errors must never turn into engine exceptions.
    for block in ("presentation", "reporting"):
        x.setdefault(block, {})
        for name in ("topics", "questions", "activities"):
            rows = x[block].get(name, [])
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                add(f"{block}.{name}", "Cần mảng object")
                continue
            for row in rows:
                if not isinstance(row.get("id"), str):
                    add(f"{block}.{name}", "Cần ID chuỗi")
                if name == "questions" and type(row.get("version")) is not int:
                    add(f"{block}.{name}", "Cần phiên bản câu")
                if block == "presentation" and "options" in row and (
                    not isinstance(row["options"], list) or any(not isinstance(o, dict) for o in row["options"])
                ):
                    add(f"{block}.{name}.options", "Cần mảng phương án")
    if issues:
        raise InputError(issues)
    warnings = []
    if any(not q.get("bloomLevel") for q in bank["questions"]):
        warnings.append("Có câu chưa được phân loại Bloom B1–B5; giữ riêng, không suy từ độ khó.")
    unknown = sum(q["difficultyLabel"] == "unknown" for q in bank["questions"])
    if unknown:
        warnings.append(f"{unknown} câu chưa có độ khó xác định; giữ riêng, không mặc định là trung bình.")
    return x, warnings

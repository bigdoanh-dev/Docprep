import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name="hai-ho-so-bloom-ro-rang.json"):
    return json.loads((ROOT / "mock" / name).read_text(encoding="utf-8"))


def topic(result, kind="learning", identifier="sang-loc"):
    key = "learningProfile" if kind == "learning" else "mockExamProfile"
    return next(t for t in result["profiles"][key]["topics"] if t["topicId"] == identifier)


def sample(n=6, correct=5, runs=2, level="B3"):
    x = {"schemaVersion": "3.0", "learner": {"id": "u"}, "asOf": "2026-11-30T23:59:00Z",
         "bank": {"topics": [{"id": "sang-loc"}], "questions": []}, "activities": [], "responses": []}
    for k in range(runs):
        x["activities"].append({"id": f"a{k}", "learnerId": "u", "mode": "quiz", "origin": "business",
                                "sourceVerified": True, "runId": f"run{k}",
                                "startedAt": f"2026-11-{k + 1:02}T08:00:00Z", "submittedAt": f"2026-11-{k + 1:02}T09:00:00Z",
                                "questionRefs": []})
    for i in range(n):
        identifier, a = f"q{i:03}", x["activities"][i % runs]
        q = {"id": identifier, "version": 1, "topicId": "sang-loc", "bloomLevel": level, "difficultyLabel": "medium",
             "familyId": identifier, "validity": "approved", "format": "single_choice",
             "options": [{"id": "a"}, {"id": "b"}], "correctOptionId": "a"}
        x["bank"]["questions"].append(q)
        a["questionRefs"].append({"id": identifier, "version": 1})
        moment = datetime.fromisoformat(a["startedAt"].replace("Z", "+00:00")) + timedelta(seconds=i + 1)
        x["responses"].append({"id": "r" + identifier, "eventId": "e" + identifier, "revision": 1,
                                "activityId": a["id"], "questionId": identifier, "questionVersion": 1,
                                "submittedAt": moment.isoformat().replace("+00:00", "Z"), "status": "submitted",
                                "selectedOptionId": "a" if i < correct else "b", "supportEvents": [],
                                "supportLogStatus": "complete", "historyCoverage": "complete", "priorExposure": "none_known"})
    return x

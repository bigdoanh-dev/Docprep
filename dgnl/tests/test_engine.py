from copy import deepcopy
from dataclasses import FrozenInstanceError

import pytest

from dgnl import InputError, assess_profiles
from dgnl.policy import POLICY
from .helpers import load, sample, topic


def test_default_outputs_and_no_mutation():
    x = load()
    before = deepcopy(x)
    result = assess_profiles(x)
    for identifier, learning, exam in (("sang-loc", "B4", "B2"), ("dich-te", "B3", "B1"), ("moi-truong", "B5", "B3")):
        assert topic(result, "learning", identifier)["bloomEstimate"]["estimatedBloomLevel"] == learning
        assert topic(result, "mock_exam", identifier)["bloomEstimate"]["estimatedBloomLevel"] == exam
    assert result["diagnostics"]["selectedCount"] == 180
    assert x == before
    assert result == assess_profiles(x)


def test_fixed_policy_is_immutable_and_output_is_detached():
    with pytest.raises(FrozenInstanceError):
        POLICY.bloomSummary.minCorrectRate = 0.1
    result = assess_profiles(sample())
    result["meta"]["policy"]["bloomSummary"]["minCorrectRate"] = 0.1
    assert assess_profiles(sample())["meta"]["policy"]["bloomSummary"]["minCorrectRate"] == 0.8


@pytest.mark.parametrize("override", [{}, None, {"maxIndependentUnits": 100}, {"bloomSummary": {"minCorrectRate": 0.1}}])
def test_policy_overrides_rejected(override):
    x = sample()
    x["policy"] = override
    with pytest.raises(InputError):
        assess_profiles(x)


@pytest.mark.parametrize("n,m,runs,status,level", [
    (5, 4, 2, "estimated_demo", "B3"), (4, 4, 2, "insufficient_evidence", None),
    (8, 8, 1, "insufficient_evidence", None), (5, 3, 2, "threshold_not_met", None),
    (0, 0, 2, "no_evidence", None),
])
def test_threshold_boundaries(n, m, runs, status, level):
    b = topic(assess_profiles(sample(n, m, runs)))["bloomEstimate"]
    assert b["status"] == status
    assert b["estimatedBloomLevel"] == level
    assert b["probabilities"] is None


def test_no_invented_lower_level_and_window():
    b = topic(assess_profiles(sample(12, 6)))["bloomEstimate"]
    assert b["estimatedBloomLevel"] is None
    assert b["unobservedLevels"] == ["B1", "B2", "B4", "B5"]
    result = assess_profiles(sample(45, 45))
    assert topic(result)["metrics"]["independentUnitCount"] == 40
    assert sum("outside_window" in e["reasons"] for e in result["evidence"]) == 5


def test_exam_is_two_whole_multitopic_exams_not_extra_evidence():
    result = assess_profiles(load())
    reports = result["profiles"]["mockExamProfile"]["examPerformance"]["recentExamSummaries"]
    assert len(reports) == 2
    assert all(len(r["byTopic"]) == 3 for r in reports)
    assert all(t["metrics"]["measurementRunCount"] == 2 for t in result["profiles"]["mockExamProfile"]["topics"])


def test_ai_and_chat_are_excluded():
    x = load("on-tot-thi-thap.json")
    x["responses"][0]["gradingOrigin"] = "ai"
    r = assess_profiles(x)
    assert r["diagnostics"]["sourceExcludedCount"] == 3
    assert not next(e for e in r["evidence"] if e["id"] == x["responses"][0]["id"])["selected"]


@pytest.mark.parametrize("file", ["dung-sau-goi-y.json", "thieu-nhat-ky.json"])
def test_hint_or_unknown_log_cannot_inflate(file):
    r = assess_profiles(load(file))
    assert r["diagnostics"]["selectedCount"] == 0
    assert topic(r)["bloomEstimate"]["estimatedBloomLevel"] is None


def test_shared_exposure_between_profiles():
    x = load()
    q = next(q for q in x["bank"]["questions"] if q["id"].startswith("mock_exam-sang-loc-"))
    q["familyId"] = x["bank"]["questions"][0]["familyId"]
    e = next(e for e in assess_profiles(x)["evidence"] if e["questionId"] == q["id"])
    assert e["exposure"] == "repeat"
    assert not e["selected"]


def test_duplicate_revision_conflict_and_replacement():
    x = sample(6, 6)
    x["responses"].append(deepcopy(x["responses"][0]))
    assert assess_profiles(x)["diagnostics"]["mergedCount"] == 1
    x["responses"][-1]["selectedOptionId"] = "b"
    with pytest.raises(InputError):
        assess_profiles(x)
    x["responses"][-1].update(revision=2, eventId="replacement")
    r = assess_profiles(x)
    assert topic(r)["metrics"]["independentUnitCount"] == 6
    assert topic(r)["metrics"]["metCount"] == 5


def test_cutoff_baseline_and_nonanswers():
    r = assess_profiles(load("sai-mot-cau-co-ban.json"))
    assert topic(r)["metrics"]["independentUnitCount"] == 13
    assert topic(r)["baseline"]["observedRate"] == 1
    x = sample(6, 6)
    x["asOf"] = "2026-11-01T08:30:00Z"
    assert assess_profiles(x)["diagnostics"]["effectiveCount"] == 0
    x = sample(6, 6)
    for r, status in zip(x["responses"], ("blank", "technical_error", "not_presented")):
        r["status"] = status
    result = assess_profiles(x)
    assert result["diagnostics"]["gradedCount"] == 3
    assert topic(result)["metrics"]["notMetCount"] == 0


def test_difficulty_does_not_relabel_bloom():
    x = sample()
    before = topic(assess_profiles(x))["bloomEstimate"]
    for q in x["bank"]["questions"]:
        q["difficultyLabel"] = "hard"
    assert topic(assess_profiles(x))["bloomEstimate"] == before


@pytest.mark.parametrize("bad", [None, [], {}, {"schemaVersion": "3.0", "bank": {"topics": None}}])
def test_malformed_input_returns_input_error(bad):
    with pytest.raises(InputError):
        assess_profiles(bad)


@pytest.mark.parametrize("field,value", [("estimatedBloomLevel", "B5"), ("score", 1), ("correct", True)])
def test_self_declared_results_rejected(field, value):
    x = sample()
    x["responses"][0][field] = value
    with pytest.raises(InputError):
        assess_profiles(x)


def test_bad_refs_dates_and_metadata_rejected():
    for change in (
        lambda x: x["responses"][0].update(questionVersion=99),
        lambda x: x["activities"][0].update(learnerId="other"),
        lambda x: x.update(asOf="2026-11-30T12:00:00"),
        lambda x: x.update(presentation={"questions": "wrong"}),
        lambda x: x["bank"]["questions"][0].update(version=True),
    ):
        x = sample()
        change(x)
        with pytest.raises(InputError):
            assess_profiles(x)


def test_source_ancestry_and_cycles_fail_closed():
    x = sample()
    x["activities"][0]["parentActivityId"] = "a1"
    x["activities"][1]["origin"] = "chatbot"
    assert assess_profiles(x)["diagnostics"]["selectedCount"] == 0
    x["activities"][1].update(origin="business", parentActivityId="a0")
    assert assess_profiles(x)["diagnostics"]["selectedCount"] == 0


def test_new_learner_has_two_profiles_without_fabricated_b1():
    r = assess_profiles(load("nguoi-hoc-moi.json"))
    for key in ("learningProfile", "mockExamProfile"):
        for t in r["profiles"][key]["topics"]:
            assert t["metrics"]["observedRate"] is None
            assert t["bloomEstimate"]["estimatedBloomLevel"] is None


def test_structured_wrong_reason_partial_steps_and_missing():
    x = load("on-tot-thi-thap.json")
    r = assess_profiles(x)
    e = next(e for e in r["evidence"] if e["selected"] and e["topicId"] == "sang-loc" and e["profileKind"] == "learning")
    s = e["structuredEvidence"]
    assert e["grade"] == "correct"
    assert s["reasonSelection"]["earnedPoints"] == 0
    assert [p["earnedPoints"] for p in s["steps"]] == [0, 1, 1]
    assert len(s["definitionHash"]) == 64
    assert topic(r)["bloomEstimate"]["estimatedBloomLevel"] == "B3"
    for a in x["responses"]:
        a.pop("structuredAnswer", None)
    for g in topic(assess_profiles(x))["structuredEvidence"]["byRuleVersion"]:
        assert g["reasonSelection"]["observedRate"] is None
        assert g["steps"]["answeredMaxPoints"] == 0
        assert g["steps"]["offeredMaxPoints"] > 0


def test_structured_assisted_scores_are_not_aggregated():
    x = load("dung-sau-goi-y.json")
    r = assess_profiles(x)
    assert topic(r)["structuredEvidence"]["byRuleVersion"] == []
    assert all(not e["structuredEvidence"].get("includedInProfile") for e in r["evidence"])

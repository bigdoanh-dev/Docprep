"""Strict JSON input contract. Camel-case field names preserve the 14 mocks."""
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from .policy import FRAMEWORK, MAX_ACTIVITIES, MAX_QUESTIONS, MAX_RESPONSES

Identifier = Annotated[StrictStr, Field(min_length=1)]
Version = Annotated[StrictInt, Field(ge=1)]
Points = Annotated[StrictInt | StrictFloat, Field(gt=0, le=100)]
Bloom = Literal["B1", "B2", "B3", "B4", "B5"]


def valid_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("missing timezone")
    except ValueError as error:
        raise ValueError("Cần ngày giờ ISO 8601 có múi giờ") from error
    return value


Timestamp = Annotated[StrictStr, AfterValidator(valid_timestamp)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Ref(StrictModel):
    id: Identifier
    version: Version


class Topic(StrictModel):
    id: Identifier


class Option(StrictModel):
    id: Identifier


class DisplayOption(Option):
    text: Identifier


class Question(Ref):
    topicId: Identifier
    bloomLevel: Bloom | None = None
    difficultyLabel: Literal["easy", "medium", "hard", "unknown"]
    familyId: Identifier
    caseGroupId: Identifier | None = None
    validity: StrictStr
    format: Identifier
    options: list[Option]
    correctOptionId: Identifier | None = None
    knowledgeComponentIds: list[Identifier] = Field(default_factory=list)
    scoringRuleRef: Ref | None = None


class KnowledgeComponent(StrictModel):
    id: Identifier
    topicId: Identifier
    label: Identifier


class ReasonRule(StrictModel):
    prompt: Identifier
    options: Annotated[list[DisplayOption], Field(min_length=2, max_length=20)]
    correctOptionIds: Annotated[list[Identifier], Field(min_length=1)]
    maxPoints: Points


class StepRule(StrictModel):
    id: Identifier
    prompt: Identifier
    options: Annotated[list[DisplayOption], Field(min_length=2, max_length=20)]
    correctOptionId: Identifier
    maxPoints: Points


class ScoringRule(Ref):
    topicId: Identifier
    label: Identifier
    status: Literal["approved", "draft", "retired"]
    method: Literal["exact-choice-v1"]
    reason: ReasonRule
    steps: Annotated[list[StepRule], Field(min_length=1, max_length=20)]


class Bank(StrictModel):
    bloomFrameworkVersion: Literal[FRAMEWORK] | None = None
    topics: list[Topic]
    questions: Annotated[list[Question], Field(max_length=MAX_QUESTIONS)]
    knowledgeComponents: Annotated[list[KnowledgeComponent], Field(max_length=1000)] = Field(default_factory=list)
    scoringRules: Annotated[list[ScoringRule], Field(max_length=2500)] = Field(default_factory=list)


class Activity(StrictModel):
    id: Identifier
    learnerId: Identifier
    mode: Identifier
    origin: Identifier
    sourceVerified: StrictBool
    parentActivityId: Identifier | None = None
    runId: Identifier
    startedAt: Timestamp
    submittedAt: Timestamp
    questionRefs: list[Ref]


class SupportEvent(StrictModel):
    kind: Literal["hint", "solution", "accessibility"]
    at: Timestamp


class StepResponse(StrictModel):
    stepId: Identifier
    selectedOptionId: Identifier


class StructuredAnswer(StrictModel):
    selectedReasonIds: list[Identifier] = Field(default_factory=list)
    stepResponses: list[StepResponse] = Field(default_factory=list)


class Response(StrictModel):
    id: Identifier
    eventId: Identifier
    revision: Version
    activityId: Identifier
    questionId: Identifier
    questionVersion: Version
    submittedAt: Timestamp
    status: Literal["submitted", "blank", "technical_error", "not_presented"]
    selectedOptionId: Identifier | None = None
    historyCoverage: StrictStr = "unknown"
    priorExposure: StrictStr = "unknown"
    supportLogStatus: StrictStr = "unknown"
    supportEvents: list[SupportEvent] = Field(default_factory=list)
    gradingOrigin: StrictStr | None = None
    structuredAnswer: StructuredAnswer | None = None


class Learner(StrictModel):
    id: Identifier


class AssessmentRequest(StrictModel):
    schemaVersion: Literal["3.0"]
    learner: Learner
    asOf: Timestamp
    baselineAsOf: Timestamp | None = None
    bank: Bank
    activities: Annotated[list[Activity], Field(max_length=MAX_ACTIVITIES)]
    responses: Annotated[list[Response], Field(max_length=MAX_RESPONSES)]
    presentation: dict[str, Any] = Field(default_factory=dict)
    reporting: dict[str, Any] = Field(default_factory=dict)


class AssessmentResult(StrictModel):
    schemaVersion: Literal["3.0"]
    meta: dict[str, Any]
    profiles: dict[str, Any]
    comparisons: list[dict[str, Any]]
    activityReports: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    diagnostics: dict[str, int]
    steps: list[dict[str, Any]]

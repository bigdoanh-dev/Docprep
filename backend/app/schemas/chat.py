"""Hỏi đáp: sessions, the answer stream and its events, sources, suggestions."""
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.schemas.base import RequestSchema, Schema, with_example
from app.schemas.common import Citation

ChatState = Literal["answered", "insufficient_evidence", "declined", "needs_clarification"]
TutorMode = Literal['auto','giai_thich','so_sanh','vi_du','tom_tat','kiem_tra','cham','ngan_gon','don_gian']
SessionLimit = Literal['history_trimmed','many_turns']
# "table" and "calc" are reserved: R1.0 only ever sends "text".
AnswerFormat = Literal["text", "table", "calc"]

_CITATION = {
    "n": 1, "passage_id": "tc-p02", "document": "Lịch tiêm chủng mở rộng",
    "chapter": "Phần 2. Lịch tiêm chủng cho trẻ em", "section": "2.1 Vắc xin tiêm cho trẻ sơ sinh",
    "page": 8, "article": None,
}
_ANSWER_TEXT = "Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 giờ đầu sau sinh. [1]"
_SUGGESTION_REASON = "Bạn từng trả lời sai một câu về lịch tiêm chủng trong Đề thi thử số 1."
_SUGGESTIONS = [
    {"id": 7, "kind": "practise", "label_vi": "Luyện 3 câu đã duyệt", "reason_vi": _SUGGESTION_REASON, "n_items": 3},
    {"id": 8, "kind": "add_to_tomorrow", "label_vi": "Thêm vào phiên ngày mai", "reason_vi": _SUGGESTION_REASON,
     "n_items": None},
]
_TRACE = {"sources": 1, "claims_checked": 1, "claims_removed": 0}


class NewChatSession(RequestSchema):
    title: str | None = Field(default=None, max_length=200)
    module_id: str | None = Field(default=None, min_length=1, max_length=80, description="Limit retrieval to one học phần.")
    question_id: str | None = Field(default=None, min_length=1, max_length=120, description="Open the chat from a quiz item.")

    model_config = with_example({"title": None, "module_id": None, "question_id": None})


class ChatSessionRef(Schema):
    id: int

    model_config = with_example({"id": 12})


class ChatSessionSummary(Schema):
    id: int
    title: str
    updated_at: datetime


class ChatSessionList(Schema):
    items: list[ChatSessionSummary]
    next_cursor: str | None = None

    model_config = with_example({
        "items": [{"id": 12, "title": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
                   "updated_at": "2026-10-09T08:12:00Z"}],
        "next_cursor": None,
    })


class NewChatMessage(RequestSchema):
    text: str = Field(min_length=1, max_length=8000)
    topic_id: str | None = Field(default=None, min_length=1, max_length=160, description='Manual topic override; omitted/auto uses keyword routing.')
    profile_kind: Literal['lower', 'learning', 'mock_exam'] = 'lower'
    client_message_id: UUID | None = Field(default=None, description='Stable UUID per logical message; reuse on network retry.')
    mode: TutorMode = 'auto'
    detail: bool = Field(default=False, description='"Giải thích thêm": the same question, asked for more detail.')
    clarifies_message_id: int | None = Field(
        default=None, gt=0, description="Set when this message answers a needs_clarification message.")

    model_config = with_example({
        "text": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?", "detail": False, "clarifies_message_id": None})

    @field_validator("text")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("text must not be blank")
        return v.strip()


class TraceSummary(Schema):
    sources: int
    claims_checked: int
    claims_removed: int


class ClarifyOption(Schema):
    term: str
    label_vi: str
    query: str = Field(description="The clarified question to send when the learner taps this option.")
    topic_id: str | None = Field(default=None, exclude_if=lambda v: v is None,
                                description='Topic choice for keyword-routing clarification; absent for glossary senses.')


class SearchedSource(Schema):
    document: str
    range: str


class NearestChapter(Schema):
    passage_id: str
    label_vi: str


class ChatSuggestion(Schema):
    id: int
    kind: Literal["practise", "add_to_tomorrow"]
    label_vi: str
    reason_vi: str
    n_items: int | None = None


class StatusEvent(Schema):
    """SSE event `status`."""
    status: Literal["queued", "accepted", "context_resolving", "retrieving", "reranking", "evidence_checking", "generating", "verifying", "answering", "checking_sources"]
    turn_id: str | None = None
    position: int | None = Field(default=None, description="Place in the queue; only with status queued.")

    model_config = with_example({"status": "answering", "position": None})


class StepEvent(Schema):
    """SSE event `step`: one real pipeline stage. Sent once as running and once as done, with the same id."""
    id: str
    kind: Literal["search", "read", "lookup_table", "lookup_glossary", "get_item", "check"]
    label_vi: str
    status: Literal["running", "done"]

    model_config = with_example(
        {"id": "s2", "kind": "read", "label_vi": "Đã đọc: Lịch tiêm chủng mở rộng tr. 8", "status": "done"})


class AnswerEvent(Schema):
    """SSE event `answer`: the text, released only after post-check and durable terminal commit."""
    text: str
    format: AnswerFormat = "text"
    citations: list[Citation] = []
    notice: str | None = None

    model_config = with_example({"text": _ANSWER_TEXT, "format": "text", "citations": [_CITATION], "notice": None})


class EvidenceAspectCoverage(Schema):
    aspect_id: str
    status: Literal['supported','partially_supported','missing','conflicting','unusable']
    evidence_ids: list[str]
    reason: str
    independent: bool


class FinalEvent(Schema):
    """SSE event `final`: always the last event of the stream."""
    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        schema=handler.resolve_ref_schema(super().__get_pydantic_json_schema__(core_schema,handler))
        schema['required']=[k for k in schema.get('required',[]) if k not in ('evidence_status','evidence_coverage','answer_verification','session_limit')]
        return schema

    state: ChatState | None
    mode: TutorMode | None = None
    message_id: int | None
    turn_id: str | None = None
    turn_status: Literal['completed', 'failed', 'cancelled', 'interrupted'] | None = None
    error: dict | None = None
    trace_id: str | None = None
    session_limit: SessionLimit | None = Field(default=None, description='Why the learner should continue in a new conversation: earlier turns no longer fit the context, or there are many turns.')
    answer_verification: dict | None = Field(default=None, description='Checked-answer summary; draft medical text is never streamed.')
    evidence_status: Literal['full','partial','insufficient','conflicting'] | None = None
    evidence_coverage: list[EvidenceAspectCoverage] = Field(default_factory=list, description='Per-aspect published evidence verdict; conversation memory is not corpus evidence.')
    source_references: list[dict] = Field(default_factory=list, description='Pinned release, document revision and section anchor for checked citations.')
    format: AnswerFormat = "text"
    trace_summary: TraceSummary | None = None
    clarify_options: list[ClarifyOption] = []
    searched: list[SearchedSource] = []
    nearest_chapter: NearestChapter | None = None
    suggestions: list[ChatSuggestion] = []

    model_config = with_example({
        "state": "answered", "message_id": 58, "format": "text", "trace_summary": _TRACE, "clarify_options": [],
        "searched": [], "nearest_chapter": None, "suggestions": _SUGGESTIONS,
    })


class ChatMessage(Schema):
    id: int
    mode: TutorMode | None = None
    session_limit: SessionLimit | None = None
    role: Literal["user", "assistant"]
    text: str
    created_at: datetime
    state: ChatState | None = None
    format: AnswerFormat | None = None
    citations: list[Citation] = []
    notice: str | None = None
    trace_summary: TraceSummary | None = None
    clarify_options: list[ClarifyOption] = []
    searched: list[SearchedSource] = []
    nearest_chapter: NearestChapter | None = None
    suggestions: list[ChatSuggestion] = []
    helpful: bool | None = None
    understood: bool | None = None
    trace: list[StepEvent] = Field(default=[], description="The steps of an answer, as sent when it was made, in their done form.")


class ChatMessageList(Schema):
    items: list[ChatMessage]
    next_cursor: str | None = None

    model_config = with_example({
        "items": [
            {"id": 57, "role": "user", "text": "Vắc xin viêm gan B mũi sơ sinh tiêm khi nào?",
             "created_at": "2026-10-09T08:11:40Z", "state": None, "format": None, "citations": [], "notice": None,
             "trace_summary": None, "clarify_options": [], "searched": [], "nearest_chapter": None,
             "suggestions": [], "helpful": None, "understood": None, "trace": []},
            {"id": 58, "role": "assistant", "text": _ANSWER_TEXT, "created_at": "2026-10-09T08:12:00Z",
             "state": "answered", "format": "text", "citations": [_CITATION], "notice": None,
             "trace_summary": _TRACE, "clarify_options": [], "searched": [], "nearest_chapter": None,
             "suggestions": _SUGGESTIONS, "helpful": True, "understood": None,
             "trace": [{"id": "s1", "kind": "search", "label_vi": "Đã tìm trong 9 tài liệu", "status": "done"},
                       {"id": "s2", "kind": "read", "label_vi": "Đã đọc: Lịch tiêm chủng mở rộng tr. 8", "status": "done"},
                       {"id": "s3", "kind": "check", "label_vi": "Đã kiểm tra 1 nhận định", "status": "done"}]},
        ],
        "next_cursor": None,
    })


class SuggestionAccepted(Schema):
    kind: Literal["practise", "add_to_tomorrow"]
    practice_set_id: int | None = Field(default=None, description="Set for kind practise.")
    for_date: date | None = Field(default=None, description="Set for kind add_to_tomorrow.")

    model_config = with_example({"kind": "practise", "practice_set_id": 31, "for_date": None})


class RatingRequest(RequestSchema):
    helpful: bool | None = Field(default=None, description='"Hữu ích".')
    understood: bool | None = Field(default=None, description='"Tôi đã hiểu" (true) or "Tôi chưa hiểu" (false).')

    model_config = with_example({"helpful": True})

    @model_validator(mode="after")
    def says_something(self):
        if self.helpful is None and self.understood is None:
            raise ValueError("send helpful or understood")
        return self


class PassageView(Schema):
    id: str
    document: str
    chapter: str | None = None
    section: str | None = None
    page: int | None = None
    article: str | None = None
    excerpt: str
    demo_label: str
    validity_note: str | None = None

    model_config = with_example({
        "id": "tc-p02", "document": "Lịch tiêm chủng mở rộng", "chapter": "Phần 2. Lịch tiêm chủng cho trẻ em",
        "section": "2.1 Vắc xin tiêm cho trẻ sơ sinh", "page": 8, "article": None,
        "excerpt": "Trẻ sơ sinh được tiêm hai loại vắc xin. Vắc xin viêm gan B mũi sơ sinh được tiêm trong vòng 24 "
                   "giờ đầu sau sinh.",
        "demo_label": "Tài liệu demo – chưa thẩm định", "validity_note": None,
    })

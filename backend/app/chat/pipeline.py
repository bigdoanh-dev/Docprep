"""Chat pipeline (handover/04-agentic-core.md).

pre-gate (code) → normalise → retrieve (code, always) → one model call → post-check tier 1
(code) → optional tier 2 (model) → one of answered / insufficient_evidence / declined /
needs_clarification. The answer text is released only after the post-check; nothing partial is
ever shown.

A turn runs in two parts. `prepare_*` does what code decides, on the database, and reports each stage
as a step while it runs; it ends with what the model is to be asked, or with the outcome when no
model call is needed. `generate` asks the model and checks its answer; it needs no database, so the
caller holds no connection while it waits.
"""
import json
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Literal

from app.chat import adapt, clarify, personalize, trace
from app.chat.personalize import Policy
from app.chat.compose import Part, compose
from app.chat.normalise import normalise
from app.chat.postcheck import Claim, Evidence, check_tier1, resolve_ids
from app.chat.pregate import PREGATE_PATH, is_patient_specific, load_patterns
from app.chat.retrieval import Found, Passage, find, get_passages, with_section_context
from app.chat.trace import Step
from app.config import settings
from app.gateway import Gateway, GatewayError, ModelResult
from app.repo import content, corpus

DECLINED_COPY = "Mình không tư vấn cho một ca bệnh cụ thể. Hãy liên hệ bác sĩ hoặc cơ sở y tế gần nhất."
INSUFFICIENT_COPY = "Tài liệu hiện có chưa đủ nội dung để trả lời câu này. Mình không đoán."
MODEL_DOWN_NOTICE = "Không kết nối được mô hình, vui lòng thử lại."
# For a turn that ended before the documents were weighed (model unreachable, system busy, a failure):
# it must not say the documents lack the answer. Its notice says why.
UNANSWERED_COPY = "Chưa trả lời được câu hỏi này lúc này."
REMOVED_NOTICE = "Đã bỏ {k} ý vì không tìm được nguồn trong giáo trình."
CLARIFY_COPY = 'Bạn muốn hỏi về nghĩa nào của "{term}"?'
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
Event = tuple[str, object]
# No screen or answer may predict an exam outcome (FR-LRN-26); such claims are removed in code.
_PREDICTION = re.compile(r"(dự đoán điểm|xác suất đỗ|khả năng đỗ|khả năng đậu|điểm dự kiến|chắc chắn đỗ)", re.IGNORECASE)
_NLI_TRIGGER = re.compile(
    r"(\d|%|>=|<=|không\b|chưa\b|trừ khi\b|nếu\b|chỉ khi\b|ngoại trừ\b|chống chỉ định\b|tối đa\b|tối thiểu\b)",
    re.IGNORECASE,
)


@dataclass
class ChatOutcome:
    state: Literal["answered", "insufficient_evidence", "declined", "needs_clarification"]
    text: str
    citations: list[dict]
    retrieved_ids: list[str]
    model: ModelResult | None = None
    notice: str | None = None
    claims_checked: int | None = None      # claims the model produced; None when it produced no answer to check
    claims_removed: int | None = None      # of those, the ones the post-check dropped
    clarify_options: list[dict] = field(default_factory=list)
    searched: list[dict] = field(default_factory=list)
    nearest_chapter: dict | None = None
    cited_competencies: list[str] = field(default_factory=list)
    validation_report: dict = field(default_factory=dict)
    adapted: bool | None = None            # None: no learner policy; False: the layout stage failed, stage A shown
    adapt_failure: str | None = None       # why the layout stage failed (app/chat/adapt.py)
    base_text: str | None = None           # stage A's answer, when a learner policy applied: what the layout must keep


@dataclass
class Prepared:
    """What code decided before any model call. `outcome` is set when the turn ends here; otherwise
    the rest says what to ask the model. `steps` are the stages that ran, in order; `generate` adds
    the post-check to them."""
    outcome: ChatOutcome | None
    steps: list[Step]
    task: str = ""
    system: str = ""
    user: str = ""
    passages: list[Passage] = field(default_factory=list)
    check_text: dict[str, str] = field(default_factory=dict)
    question: str = ""                  # the learner's question, for the layout stage
    policy: Policy | None = None        # the learner's layout; None: shown as stage A wrote it
    paragraph_answers: bool = False


@lru_cache
def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


@lru_cache
def _pregate_rules():
    return load_patterns(PREGATE_PATH)


def parse_model_json(text: str) -> dict | None:
    """Accepts bare JSON, a ```json fence, or JSON embedded in prose; None when there is no object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _insufficient(retrieved_ids: list[str], model: ModelResult | None = None, notice: str | None = None,
                  **more) -> ChatOutcome:
    return ChatOutcome("insufficient_evidence", INSUFFICIENT_COPY, [], retrieved_ids, model, notice, **more)


# ---- where the system looked, for an answer it could not give ---------------------------------------

def _scope_searched(documents: list[dict]) -> list[dict]:
    """Every document retrieval looked in, with the pages its passages span."""
    def pages(d: dict) -> str:
        if d["first_page"] is None:
            return "toàn văn"
        return f"tr. {d['first_page']}" if d["first_page"] == d["last_page"] else f"tr. {d['first_page']}–{d['last_page']}"

    return [{"document": d["title"], "range": pages(d)} for d in documents]


def _read_searched(passages: list[Passage]) -> list[dict]:
    """The documents of the passages that were read, with the pages (or articles) read."""
    places: dict[str, list[str]] = {}
    for p in passages:
        place = str(p.page_start) if p.page_start else (p.article or "")
        seen = places.setdefault(p.document_title, [])
        if place and place not in seen:
            seen.append(place)
    return [{"document": title, "range": ("tr. " + ", ".join(where)) if where and where[0].isdigit() else (", ".join(where) or "toàn văn")}
            for title, where in places.items()]


def _nearest(passage: Passage | None) -> dict | None:
    """The chapter that came nearest, when anything shared a word with the question."""
    if passage is None:
        return None
    label = f"{passage.document_title} · {passage.chapter}" if passage.chapter else passage.document_title
    return {"passage_id": passage.id, "label_vi": label}


# ---- steps: a stage says when it starts and when it is done ----------------------------------------

def _begin(steps: list[Step], step: Step) -> Iterator[Event]:
    """Start a stage: it gets the next id and is announced as running. A turn shows at most
    `chat.max_steps` steps; a stage beyond that still runs, unannounced."""
    if len(steps) < settings()["chat"]["max_steps"]:
        steps.append(Step(f"s{len(steps) + 1}", step.kind, step.running_vi, step.done_vi))
        yield ("step", trace.event(steps[-1], "running"))


def _end(steps: list[Step], kind: str, done: Step | None = None) -> Iterator[Event]:
    """Finish the stage of that kind, if it was announced; `done` carries labels known only now."""
    for i, step in enumerate(steps):
        if step.kind == kind:
            if done is not None:
                steps[i] = Step(step.id, step.kind, step.running_vi, done.done_vi)
            yield ("step", trace.event(steps[i], "done"))


def _ask_model(gw: Gateway, task: str, system: str, user: str) -> tuple[dict | None, ModelResult]:
    """One call, plus one retry with the same prompt when the reply is not a JSON object."""
    version = settings()["prompt_versions"][task]
    messages = [{"role": "user", "content": user}]
    result = gw.complete(task, system, messages, version)
    data = parse_model_json(result.text)
    if data is None:
        result = gw.complete(task, system, messages, version)
        data = parse_model_json(result.text)
    return data, result


def _read_answer(data: dict) -> tuple[list[Claim], list[Evidence]]:
    """Read claims and evidence defensively: anything not shaped as asked is ignored, never an error."""
    def items(key: str) -> list:
        value = data.get(key)
        return value if isinstance(value, list) else []

    claims, evidence = [], []
    for e in items("evidence"):
        if isinstance(e, dict) and isinstance(e.get("passage_id"), str) and isinstance(e.get("quote"), str):
            evidence.append(Evidence(e["passage_id"], e["quote"]))
    for c in items("claims"):
        if isinstance(c, dict) and isinstance(c.get("text"), str) and c["text"].strip():
            ids = c.get("passage_ids")
            claims.append(Claim(c["text"].strip(), [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []))
    return claims, evidence


def _check_tier2(gw: Gateway, claims: list[Claim], passages: dict[str, Passage]) -> list[Claim]:
    """One fixed model call: does the cited passage state the claim? Drops "no". Fails closed."""
    source_ids = list(dict.fromkeys(pid for claim in claims for pid in claim.passage_ids))
    source_text = "\n".join(f"[{pid}] {passages[pid].text}" for pid in source_ids)
    claim_text = "\n".join(
        f"Claim {index} [cites {', '.join(claim.passage_ids)}]: {claim.text}"
        for index, claim in enumerate(claims)
    )
    data, _result = _ask_model(gw, "check", _prompt("check_v1"), f"Sources:\n{source_text}\n\nClaims:\n{claim_text}")
    if data is None:
        return []
    raw = data.get("verdicts")
    verdicts = {v.get("i"): v.get("verdict") for v in (raw if isinstance(raw, list) else []) if isinstance(v, dict)}
    return [c for i, c in enumerate(claims) if verdicts.get(i) in ("yes", "partial")]


def _assemble(claims: list[Claim], passages: dict[str, Passage], *, separate: bool = False) -> tuple[str, list[dict]]:
    order: list[str] = []
    parts = []
    for claim in claims:
        for pid in claim.passage_ids:
            if pid not in order:
                order.append(pid)
        markers = "".join(f"[{order.index(pid) + 1}]" for pid in dict.fromkeys(claim.passage_ids))
        parts.append(f"{claim.text} {markers}")
    citations = [{"n": n, "passage_id": pid, "document": passages[pid].document_title,
                  "chapter": passages[pid].chapter, "section": passages[pid].section,
                  "page": passages[pid].page_start, "article": passages[pid].article}
                 for n, pid in enumerate(order, start=1)]
    text = "\n\n".join(dict.fromkeys(parts)) if separate else " ".join(parts)
    return text, citations


def generate(gw: Gateway, prepared: Prepared, *, conditional_nli: bool = False) -> Iterator[Event]:
    """The model call and the post-check: shared by chat, the tutor and the chat from a quiz item.
    Needs no database. Ends with ("done", outcome)."""
    passages, steps = prepared.passages, prepared.steps
    by_id = {p.id: p for p in passages}
    retrieved_ids = [p.id for p in passages]
    read = _read_searched(passages)

    yield ("status", "answering")
    try:
        data, result = _ask_model(gw, prepared.task, prepared.system, prepared.user)
    except GatewayError:
        yield ("done", ChatOutcome("insufficient_evidence", UNANSWERED_COPY, [], retrieved_ids, notice=MODEL_DOWN_NOTICE))
        return
    if data is None or data.get("insufficient") is True:
        yield ("done", _insufficient(retrieved_ids, result, searched=read))
        return

    yield ("status", "checking_sources")
    yield from _begin(steps, trace.check_step())
    claims, evidence = resolve_ids(*_read_answer(data), retrieved_ids)
    produced = len(claims)
    reasons = {}
    original_claims = list(claims)
    claims = check_tier1(claims, evidence, prepared.check_text, reasons)
    claims = [c for c in claims if not _PREDICTION.search(c.text)]
    if settings()["postcheck"]["tier2_enabled"]:
        checked = claims
    else:
        checked = [claim for claim in claims if conditional_nli and _NLI_TRIGGER.search(claim.text)]
    if checked:
        try:
            verified = _check_tier2(gw, checked, by_id)
            claims = [claim for claim in claims if claim not in checked or claim in verified]
        except GatewayError:
            yield from _end(steps, "check")
            yield ("done", ChatOutcome("insufficient_evidence", UNANSWERED_COPY, [], retrieved_ids, result, MODEL_DOWN_NOTICE))
            return
    yield from _end(steps, "check", trace.check_step(produced))
    for i, claim in enumerate(original_claims):
        if claim not in claims:
            reasons.setdefault(str(i), "prediction" if _PREDICTION.search(claim.text) else "nli_rejected")
    validation = {"removed_claims": reasons, "sent_passages": len(passages)}
    removed = produced - len(claims)
    if not claims:
        yield ("done", ChatOutcome("insufficient_evidence", "Mình chưa tạo được lời giải có trích dẫn hợp lệ.", [], retrieved_ids, result, claims_checked=produced, claims_removed=removed, searched=read, validation_report=validation))
        return
    # Stage B, only now that stage A has answered: the learner's layout of the same claims, or stage A's.
    adapted = failure = base_text = None
    if prepared.policy is not None:
        base_text = _assemble(claims, by_id)[0]
        by_id = {**by_id, **{p.id: p for p in prepared.policy.bridge}}   # a prerequisite bridge may be cited
        layout = adapt.render(lambda task, system, user: _ask_model(gw, task, system, user)[0],
                              prepared.question, claims, passages, prepared.policy)
        failure = layout.failure
        if layout.claims is not None and any(_PREDICTION.search(c.text) for c in layout.claims):
            failure = "prediction"
        adapted = failure is None
        if adapted:
            claims = layout.claims
    text, citations = _assemble(claims, by_id, separate=prepared.paragraph_answers)
    cited = list(dict.fromkeys(by_id[c["passage_id"]].competency_code for c in citations
                               if by_id[c["passage_id"]].competency_code))
    yield ("done", ChatOutcome("answered", text, citations, retrieved_ids, result,
                               notice=REMOVED_NOTICE.format(k=removed) if removed else None,
                               claims_checked=produced, claims_removed=removed, validation_report=validation, cited_competencies=cited,
                               adapted=adapted, adapt_failure=failure, base_text=base_text))


def prepare_answer(conn, query: str, module_id: str | None = None, detail: bool = False,
                   clarifying: bool = False, *, found=None, learner_id: int | None = None) -> Iterator[Event]:
    """A chat question: pre-gate, normalise, retrieve. Yields the steps as they run, then
    ("prepared", Prepared). With `learner_id`, a learner policy (app/chat/personalize.py) is attached
    for the layout stage; the prompt that decides the answer is the same with or without it."""
    if is_patient_specific(query, _pregate_rules()):
        yield ("prepared", Prepared(ChatOutcome("declined", DECLINED_COPY, [], []), []))
        return

    glossary = content.glossary(conn)
    # A term experts flagged as ambiguous is asked back before anything is searched. A turn that
    # already answers such a question is never asked again.
    asked_back = None if clarifying else clarify.options(query, glossary)
    if asked_back:
        term, senses = asked_back
        yield ("prepared", Prepared(ChatOutcome("needs_clarification", CLARIFY_COPY.format(term=term), [], [],
                                                clarify_options=senses), []))
        return

    steps: list[Step] = []
    normalised = normalise(query, glossary)
    looked_up = trace.glossary_step(list(normalised.matched))
    if looked_up:
        yield from _begin(steps, looked_up)
        yield from _end(steps, "lookup_glossary")

    module = content.module(conn, module_id) if module_id else None
    scope = content.documents_in_scope(conn, module_id)
    yield from _begin(steps, trace.search_step(len(scope), module["short_name"] if module else None))
    cfg = settings()["retrieval"]
    found = found if found is not None else find(conn, normalised, cfg["top_k"], cfg["min_score"], module_id)
    yield from _end(steps, "search")
    if not found.passages:
        yield ("prepared", Prepared(_insufficient([], searched=_scope_searched(scope), nearest_chapter=_nearest(found.nearest)),
                                    steps))
        return

    passages = with_section_context(conn, found.passages)
    yield from _begin(steps, trace.read_step(passages))
    parts = [Part("question", f"Câu hỏi: {query}\n")]
    if detail:
        parts.append(Part("instruction", "Yêu cầu thêm: giải thích chi tiết hơn câu trả lời trước.\n"))
    parts.append(Part("instruction", "\n"))
    system = _prompt("answer_v1")
    sent = compose(parts, passages, system=system)
    policy = personalize.for_turn(conn, learner_id, list(dict.fromkeys(
        p.competency_code for p in sent.passages if p.competency_code)), normalised)
    yield from _end(steps, "read")
    yield ("prepared", Prepared(None, steps, "answer", system, sent.user, sent.passages,
                                {p.id: p.text for p in sent.passages}, query, policy))


def prepare_followup(conn, query, mode, session_id):
    """Tutor moves reuse only the owned conversation's last cited evidence."""
    if is_patient_specific(query, _pregate_rules()):
        yield ('prepared', Prepared(ChatOutcome('declined', DECLINED_COPY, [], []), []))
        return
    last = conn.execute("select text,citations from chat_message where session_id=%s and role='assistant' and state='answered' order by id desc limit 1", (session_id,)).fetchone()
    ids = [c['passage_id'] for c in last['citations']] if last and last['citations'] else []
    passages = list(get_passages(conn, ids).values()) if ids else []
    if not passages:
        yield ('prepared', Prepared(_insufficient([]), []))
        return
    instructions = {'giai_thich':'Giải thích rõ hơn.', 'so_sanh':'So sánh các khái niệm trong nguồn.',
                    'vi_du':'Minh họa cách áp dụng nguồn; không tư vấn ca bệnh thật hoặc tự đặt ngưỡng y khoa.',
                    'tom_tat':'Tóm tắt các ý chính để ôn tập.',
                    # The two answer-feedback buttons. Both keep the direct answer and every figure; neither adds facts.
                    'ngan_gon':'Viết lại câu trả lời trước cho ngắn gọn: câu đầu trả lời thẳng câu hỏi; nếu câu trả lời là một danh '
                               'sách thì vẫn nêu đủ từng mục chính, gộp gọn trong một hoặc hai câu; giữ nguyên mọi con số, '
                               'ngưỡng và liều; bỏ phần giải thích phụ; không thêm ý mới.',
                    'don_gian':'Người học chưa hiểu câu trả lời trước. Viết lại bằng lời đơn giản hơn, từng bước: câu đầu trả lời '
                               'thẳng câu hỏi, rồi nêu lại đủ từng ý, giải thích thuật ngữ khó bằng chính nội dung trong nguồn; '
                               'không bỏ ý nào, không tự nghĩ ra ví dụ hay số liệu.',
                    }
    # Both feedback rewrites must stand alone: the learner reads them in place of the earlier answer.
    standalone = ('Viết như một câu trả lời độc lập: không nhắc tới "câu trả lời trước", không viết "các dấu hiệu được '
                  'liệt kê" hay "như trên" mà nêu thẳng nội dung.')
    if mode in ('ngan_gon', 'don_gian'):
        instructions[mode] += ' ' + standalone
    steps=[]
    yield from _begin(steps,trace.read_step(passages))
    yield from _end(steps,'read')
    system = _prompt('answer_v1')
    sent = compose([Part('instruction', f"{instructions.get(mode,'')}\n"), Part('question', f"Yêu cầu: {query}\n"),
                    Part('previous_answer', f"Trả lời trước: {last['text']}\n")], passages, system=system)
    yield ('prepared', Prepared(None,steps,'answer',system,sent.user,sent.passages,{p.id:p.text for p in sent.passages}))


def _item_block(question: dict, chosen: str | None) -> str:
    correct = next(o["key"] for o in question["options"] if o["is_correct"])
    options = "\n".join(f"{o['key']}. {o['text']} — ghi chú của chuyên gia: {o['rationale']}"
                        for o in question["options"])
    return (f"Câu hỏi: {question['stem']}\nCác phương án:\n{options}\nĐáp án đúng: {correct}\n"
            f"Học viên đã chọn: {chosen or 'không rõ'}\nGiải thích của chuyên gia: {question['explanation']}")


def prepare_explain(conn, question: dict, chosen: str | None = None) -> Iterator[Event]:
    """Tutor "Giải thích thêm": grounded only in the item's source passages and expert material."""
    steps: list[Step] = []
    yield from _begin(steps, trace.item_step())
    item = _item_block(question, chosen)
    yield from _end(steps, "get_item")
    by_id = get_passages(conn, question["source_passage_ids"])
    passages = [by_id[pid] for pid in question["source_passage_ids"] if pid in by_id]
    yield from _begin(steps, trace.read_step(passages))
    system = _prompt("tutor_v1")
    sent = compose([Part("item", f"{item}\n\n")], passages, system=system)
    yield from _end(steps, "read")
    # Numbers and quotes may come from the passages or from the expert material of this item.
    yield ("prepared", Prepared(None, steps, "tutor", system, sent.user, sent.passages,
                                {p.id: f"{p.text}\n{item}" for p in sent.passages}))


def prepare_quiz_chat(conn, question: dict, chosen: str | None, text: str) -> Iterator[Event]:
    """The first turn of a chat opened from a quiz item: the learner's own question about the item,
    answered from the item's source passages and expert material, the chosen option first. The
    pre-gate comes before anything else, as in every turn."""
    if is_patient_specific(text, _pregate_rules()):
        yield ("prepared", Prepared(ChatOutcome("declined", DECLINED_COPY, [], []), []))
        return
    steps: list[Step] = []
    yield from _begin(steps, trace.item_step())
    item = _item_block(question, chosen)
    yield from _end(steps, "get_item")
    by_id = get_passages(conn, question["source_passage_ids"])
    passages = [by_id[pid] for pid in question["source_passage_ids"] if pid in by_id]
    yield from _begin(steps, trace.read_step(passages))
    system = _prompt("quiz_chat_v1")
    sent = compose([Part("item", f"{item}\n\n"), Part("question", f"Câu hỏi của học viên: {text}\n\n")],
                   passages, system=system)
    yield from _end(steps, "read")
    yield ("prepared", Prepared(None, steps, "quiz_chat", system, sent.user, sent.passages,
                                {p.id: f"{p.text}\n{item}" for p in sent.passages}))


def _post_trim_missing(aspects: list[str], coverage: dict[str, list[str]], sent_passages: list[Passage]) -> list[str]:
    sent_ids = {p.id for p in sent_passages}
    missing = []
    for i in range(len(aspects)):
        ak = f"A{i + 1}"
        if not any(pid in sent_ids for pid in coverage.get(ak, [])):
            missing.append(ak)
    return missing


def finalize_plan(conn, scope, meta, outcome, user_message_id=None):
    from app.chat.long_memory import forget_memory
    from app.repo import memory, turns
    turns.lock_learner(conn, scope.learner_id)
    from app.repo.consent import has_current_service_consent
    if not has_current_service_consent(conn, scope.learner_id, settings()["consent"]["version"]):
        return False
    state = memory.get_dialogue_state(conn, scope.session_id) or {}
    if (memory.get_memory_epoch(conn, scope.learner_id) != scope.consent_epoch
            or state.get("version", 0) != meta["state_version"]):
        return False
    plan = meta["plan"]
    if plan.intent == "forget_request":
        target = plan.forget_target
        result = forget_memory(conn, scope.learner_id, scope.learner_pid, topic=target["topic"],
                               all_memories=target["all"])
        if user_message_id is not None:
            conn.execute("""insert into memory_suppression (learner_id, source_message_id, scope, epoch)
                            values (%s, %s, 'message', %s)""",
                         (scope.learner_id, user_message_id, result["new_epoch"]))
        outcome.text = f"Mình đã ngừng sử dụng {result['revoked_count']} mục bộ nhớ."
    return True


def commit_multiturn_artifacts(
    conn,
    scope,
    *,
    turn_id,
    user_message_id: int | None,
    assistant_message_id: int | None,
    outcome: ChatOutcome,
    plan,
    base_ctx,
) -> None:
    """Step 35: Persist DialogueState update and enqueue bounded background memory/summary jobs."""
    from app.repo import memory as memory_repo

    if plan.intent in ("greeting", "forget_request"):
        return
    if outcome.state == "needs_clarification":
        original = conn.execute("select text from chat_message where id=%s and session_id=%s and role='user'",
                                (user_message_id, scope.session_id)).fetchone()
        pending = {
            "original_question": original["text"] if original else plan.resolved_question,
            "original_user_message_id": user_message_id,
            "clarification_question": outcome.text,
            "options": outcome.clarify_options,
        }
        memory_repo.upsert_dialogue_state(
            conn,
            scope.session_id,
            active_topic=plan.active_topic,
            active_entities=plan.active_entities,
            last_corpus_version=scope.corpus_version,
            pending_clarification=pending,
        )
    elif outcome.state == "answered":
        memory_repo.upsert_dialogue_state(
            conn,
            scope.session_id,
            active_topic=plan.active_topic,
            active_entities=plan.active_entities,
            last_answer_message_id=assistant_message_id,
            last_passage_ids=[c["passage_id"] for c in outcome.citations],
            last_corpus_version=scope.corpus_version,
            clear_pending=True,
        )

    mem_cfg = settings()["memory_management"]
    if not mem_cfg["enabled"]:
        return

    if scope.in_session_allowed and (
        base_ctx.total_tokens > mem_cfg["summary_soft_tokens"]
        and len(base_ctx.all_unsummarized) >= mem_cfg["recent_tail_messages"]
    ):
        memory_repo.enqueue_memory_job(
            conn,
            job_type="summary",
            learner_id=scope.learner_id,
            session_id=scope.session_id,
            turn_id=turn_id,
            idempotency_key=f"summary:{scope.session_id}:{turn_id}",
            expected_epoch=scope.consent_epoch,
            payload={"module_id": scope.module_id, "corpus_version": scope.corpus_version},
        )

    if scope.cross_session_allowed and user_message_id is not None and outcome.state != "declined":
        memory_repo.enqueue_memory_job(
            conn,
            job_type="remember",
            learner_id=scope.learner_id,
            session_id=scope.session_id,
            turn_id=turn_id,
            idempotency_key=f"remember:{scope.learner_id}:{turn_id}",
            expected_epoch=scope.consent_epoch,
            payload={
                "module_id": scope.module_id,
                "source_message_ids": [user_message_id],
            },
        )


def _answer_with_requirements(gw, prepared, requirements, raw_question):
    from app.chat.compose import estimate_tokens, budget

    def prepare_candidate(instruction):
        # Keep the same evidence for a rewrite. If the instructions would overflow the
        # prompt limit, stop before asking the model to reason over a truncated source.
        candidate = replace(prepared, user=instruction + "\n" + prepared.user)
        if estimate_tokens(candidate.system + candidate.user) > budget():
            return None
        return candidate

    instructions = {
        "example": "Bắt đầu một nhận định bằng «Ví dụ». Dùng một ví dụ thực sự có trong nguồn, gồm dữ liệu, cách tính nếu có và kết quả. Trích đúng câu chứa ví dụ.",
        "compare": "Nêu điểm khác nhau ngay trong cùng một nhận định; đối chiếu theo cùng tiêu chí, chẳng hạn nhóm hoặc mẫu số.",
        "simplify": "Chia ý thành câu ngắn. Với mỗi thuật ngữ, giải nghĩa bằng từ quen thuộc hoặc đặt một câu hỏi ngắn rồi trả lời. Giữ đúng ý chính.",
    }
    needs = {key: instructions[key] for key in requirements}
    request = "\nYêu cầu gốc: " + raw_question + "\n" + "\n".join(needs.values())
    examples = {}
    if "example" in needs:
        for passage in prepared.passages:
            match = re.search(
                r"\bVí dụ(?: với số liệu giả định)?[:：][^\n]{12,299}?[.!?](?=\s|$)", passage.text, re.I
            )
            if match:
                examples[passage.id] = match.group()
            if len(examples) == 2:
                break
        if examples:
            request += "\nCác ví dụ có sẵn trong nguồn để chọn:\n" + "\n".join(f"[{pid}] {quote}" for pid, quote in examples.items())
    if needs:
        # The learner has already chosen how this answer should be presented.
        prepared = replace(prepared, paragraph_answers=True, policy=None, system=_prompt("answer_followup_v1"))
    candidate = prepare_candidate(request) if needs else prepared
    if candidate is None:
        return ChatOutcome("insufficient_evidence", UNANSWERED_COPY, [], [],
                           notice="Yêu cầu và đoạn nguồn vượt giới hạn ngữ cảnh.")
    original_steps = len(prepared.steps)
    for attempt in range(2):
        del prepared.steps[original_steps:]
        outcome = next(value for kind, value in generate(
            gw, candidate, conditional_nli=settings()["multiturn"]["conditional_nli"]
        ) if kind == "done")
        missing = list(needs)
        if outcome.state == "answered":
            if not needs:
                return outcome
            if examples and not re.search(r"\bví dụ\b", outcome.text, re.IGNORECASE):
                # A verbatim example from a source already used in the answer has
                # direct provenance. The completion check still assesses relevance.
                for citation in outcome.citations:
                    quote = examples.get(citation["passage_id"])
                    if quote:
                        outcome.text += f"\n\n{quote} [{citation['n']}]"
                        break
            try:
                report, _ = _ask_model(gw, "check",
                    "Chấm theo từng yêu cầu đối với câu trả lời cuối. Chỉ trả JSON với chính các khóa được yêu cầu "
                    "và giá trị boolean (ví dụ {\"example\":true,\"compare\":false}). "
                    "example=true khi có tình huống cụ thể và giải thích. compare=true khi có điểm khác nhau rõ ràng. "
                    "simplify=true khi các ý được diễn đạt bằng các câu ngắn và từ thông dụng. "
                    "Cho phép giữ tên thuật ngữ đang được giải thích, và không yêu cầu thêm ví dụ cho simplify.",
                    json.dumps({"question": raw_question, "target": prepared.question,
                                "requirements": list(needs), "answer": outcome.text}, ensure_ascii=False))
            except GatewayError:
                return ChatOutcome(
                    "insufficient_evidence", UNANSWERED_COPY, [], outcome.retrieved_ids, outcome.model,
                    notice="Không kiểm tra được mức độ đáp ứng yêu cầu lúc này.",
                    searched=_read_searched(prepared.passages),
                    validation_report={**outcome.validation_report, "failure_stage": "completion_check"},
                )
            missing = [key for key in needs if not report or report.get(key) is not True]
            outcome.validation_report.update(completion={key: key not in missing for key in needs}, repair_used=bool(attempt))
            if not missing:
                return outcome
        elif not outcome.claims_checked and (outcome.notice or not needs or attempt):
            return outcome
        if attempt == 0:
            repair = "\nSửa bản trước. Bổ sung yêu cầu còn thiếu và chép đúng câu nguồn cho mỗi ý. "
            repair += " ".join(instructions[key] for key in missing)
            repaired = prepare_candidate(repair + request)
            if repaired is None:
                break
            candidate = repaired
    return ChatOutcome("insufficient_evidence", "Mình chưa tạo được lời giải đáp ứng yêu cầu có trích dẫn hợp lệ.",
                       [], outcome.retrieved_ids, outcome.model, claims_checked=outcome.claims_checked,
                       claims_removed=outcome.claims_removed, searched=_read_searched(prepared.passages),
                       validation_report={**outcome.validation_report, "failure_stage": "answer_validation",
                                          "repair_used": bool(attempt)})


def run_multiturn_turn(
    conn,
    gw: Gateway,
    scope,
    raw_question: str,
    now,
    *,
    vector_fn=None,
    detail: bool = False,
    user_message_id: int | None = None,
    allow_foreground_compact: bool = True,
    mode: str = "auto",
) -> tuple[ChatOutcome, list[Step], dict]:
    """Execute the full 36-step Multi-Turn + Hierarchical Adaptive Memory pipeline."""
    from app.chat import rerank
    from app.chat.retrieval import expand_linked_chunks, multi_query_find
    from app.chat.router import RoutePlan, plan_turn
    from app.chat.session_summary import (build_base_context, compose_context_snapshot,
                                          run_incremental_summary, should_compact)

    if is_patient_specific(raw_question, _pregate_rules()):
        return (ChatOutcome("declined", DECLINED_COPY, [], []), [], {"intent": "declined"})

    steps: list[Step] = []
    # 07-10: Read DialogueState, SessionSummary, tail; foreground compact only if over hard budget.
    base_ctx = build_base_context(conn, scope, user_message_id)
    compacted = False
    if allow_foreground_compact and should_compact(base_ctx, raw_question, hard=True):
        run_incremental_summary(conn, gw, scope, force=True, before_message_id=user_message_id)
        base_ctx = build_base_context(conn, scope, user_message_id)
        compacted = True
    snapshot = compose_context_snapshot(base_ctx, raw_question, compacted=compacted)

    # 11-15 (+ L04-L12): Router + optional 1-round Recall.
    plan = plan_turn(conn, gw, scope, base_ctx, snapshot, raw_question, now, vector_fn=vector_fn)
    requested = {"don_gian": "simplify", "so_sanh": "compare", "vi_du": "example"}.get(mode)
    if requested and plan.intent in ("knowledge", "rephrase"):
        plan = replace(plan, response_requirements=tuple(dict.fromkeys((*plan.response_requirements, requested))))
    meta = {"state_version": (base_ctx.dialogue_state or {}).get("version", 0), "plan": plan, "rescue_used": False, "missing_aspects": []}

    if plan.intent == "greeting":
        return ChatOutcome("answered", "Chào bạn! Bạn muốn mình hỗ trợ chủ đề nào hôm nay?", [], []), steps, meta

    if plan.intent == "error":
        return (
            ChatOutcome("insufficient_evidence", UNANSWERED_COPY, [], [], notice=MODEL_DOWN_NOTICE),
            steps,
            meta,
        )

    if plan.intent == "forget_request":
        return ChatOutcome("answered", "", [], []), steps, meta

    if plan.intent == "clarification":
        return (
            ChatOutcome(
                "needs_clarification",
                plan.clarification_question or "Bạn muốn hỏi rõ hơn về nội dung nào?",
                [],
                [],
                clarify_options=plan.clarification_options,
            ),
            steps,
            meta,
        )

    # Rephrase branch: reuse cited passages only when message belongs to session and release keeps them visible.
    if plan.intent == "rephrase":
        target_id = plan.target_message_id or (
            base_ctx.dialogue_state["last_answer_message_id"] if base_ctx.dialogue_state else None
        )
        if target_id is None:
            target_id = next((m["id"] for m in reversed(base_ctx.all_unsummarized)
                              if m["role"] == "assistant" and m["state"] == "answered" and m["citations"]), None)
        if target_id is not None:
            row = conn.execute(
                """select text, citations from chat_message
                   where id = %s and session_id = %s and role = 'assistant' and state = 'answered'
                     and (%s::bigint is null or id < %s)
                     and not exists (select 1 from memory_suppression where source_message_id=chat_message.id)""",
                (target_id, scope.session_id, user_message_id, user_message_id),
            ).fetchone()
            ids = [c["passage_id"] for c in (row["citations"] or [])] if row else []
            corpus.scope(conn, scope.corpus_version)
            by_id = get_passages(conn, ids) if ids else {}
            if row and ids and len(by_id) == len(set(ids)):
                passages = [by_id[pid] for pid in ids]
                system = _prompt("answer_v1")
                sent = compose(
                    [
                        Part("instruction", f"Yêu cầu trình bày lại: {plan.resolved_question}\n"),
                        Part("previous_answer", f"Trả lời trước: {row['text']}\n"),
                    ],
                    passages,
                    system=system,
                )
                prepared = Prepared(None, steps, "answer", system, sent.user, sent.passages,
                                    {p.id: p.text for p in sent.passages}, plan.resolved_question, None)
                return _answer_with_requirements(gw, prepared, plan.response_requirements, raw_question), steps, meta
        # Fallback to knowledge retrieval if previous passages are unavailable in pinned release.
        plan = RoutePlan(
            intent="knowledge",
            response_requirements=plan.response_requirements,
            resolved_question=plan.resolved_question or raw_question,
            required_aspects=[plan.resolved_question or raw_question],
            queries=[plan.resolved_question or raw_question],
            active_topic=plan.active_topic,
            active_entities=plan.active_entities,
        )
        meta["plan"] = plan

    # 16-30: Knowledge retrieval -> Multi-Query RRF -> Tag-Aware Aspect Rerank -> Linked Chunks -> Gate & 1x Rescue
    glossary = content.glossary(conn)
    mt_cfg = settings()["multiturn"]
    rr_cfg = rerank.cfg()
    pool_limit = mt_cfg.get("rerank_pool", rr_cfg["pool"])
    rr_chars = mt_cfg.get("rerank_passage_chars", rr_cfg["passage_chars"])
    module = content.module(conn, scope.module_id) if scope.module_id else None
    scope_docs = content.documents_in_scope(conn, scope.module_id)
    list(_begin(steps, trace.search_step(len(scope_docs), module["short_name"] if module else None)))
    if vector_fn is None and hasattr(gw, "embed") and conn.execute(
        "select 1 from embedding_index where corpus_version=%s and completed_at is not null limit 1",
        (scope.corpus_version,),
    ).fetchone():
        def vector_fn(query):
            result = gw.embed([query])
            return result.vectors[0], result.model, result.revision

    pool, pool_meta = multi_query_find(
        conn,
        plan.queries,
        glossary,
        vector_fn=vector_fn,
        corpus_version=scope.corpus_version,
        module_id=scope.module_id,
        top_k=pool_limit,
        rrf_k=mt_cfg["rrf_k"],
    )
    list(_end(steps, "search"))
    def _ask_rerank(system, user):
        return _ask_model(gw, "rerank_aspects", system, user)[0]

    ranked = rerank.apply_aspect_rerank(
        _ask_rerank, plan.resolved_question, plan.required_aspects, pool, metadata=pool_meta, passage_chars=rr_chars
    )
    rerank_failed = ranked.failure is not None
    # Step 25-26: Expand linked chunks in the same release/revision, re-rank if new passages joined.
    expanded = expand_linked_chunks(conn, ranked.found.passages, metadata=pool_meta)
    coverage = dict(ranked.aspect_coverage)
    if len(expanded) > len(ranked.found.passages) and not rerank_failed:
        expanded_pool = Found(expanded, ranked.found.nearest)
        ranked2 = rerank.apply_aspect_rerank(
            _ask_rerank, plan.resolved_question, plan.required_aspects, expanded_pool,
            metadata=pool_meta, passage_chars=rr_chars,
        )
        if ranked2.failure is None and not ranked2.gated and ranked2.found.passages:
            selected_passages = ranked2.found.passages
            coverage = dict(ranked2.aspect_coverage)
        else:
            selected_passages = expanded
    else:
        selected_passages = expanded if len(expanded) > len(ranked.found.passages) else ranked.found.passages

    # Step 27-28: Compose EvidencePack within token budget and verify aspect coverage AFTER trimming.
    system = _prompt("answer_v1")
    parts = [Part("question", f"Câu hỏi: {plan.resolved_question}\n")]
    if detail:
        parts.append(Part("instruction", "Yêu cầu thêm: giải thích chi tiết hơn câu trả lời trước.\n"))
    parts.append(Part("instruction", "\n"))
    sent = compose(parts, selected_passages, system=system)
    missing = _post_trim_missing(plan.required_aspects, coverage, sent.passages)

    # Step 29: Rescue at most once when any required aspect is still missing.
    rescue_used = False
    if missing and mt_cfg["max_rescue_rounds"] >= 1:
        rescue_used = True
        rescue_queries = [
            f"{plan.resolved_question} {plan.required_aspects[int(ak[1:]) - 1]}"
            for ak in missing if int(ak[1:]) - 1 < len(plan.required_aspects)
        ]
        if rescue_queries:
            rescue_pool, rescue_meta = multi_query_find(
                conn,
                rescue_queries,
                glossary,
                vector_fn=vector_fn,
                corpus_version=scope.corpus_version,
                module_id=scope.module_id,
                top_k=pool_limit,
                rrf_k=mt_cfg["rrf_k"],
            )
            seen_ids = {p.id for p in selected_passages}
            fresh = [p for p in rescue_pool.passages if p.id not in seen_ids]
            retained = list(selected_passages[:pool_limit // 2]) if fresh else list(selected_passages)
            merged = (retained + fresh + list(selected_passages[len(retained):]))[:pool_limit]
            merged_meta = {**pool_meta, **rescue_meta}
            reranked_rescue = rerank.apply_aspect_rerank(
                _ask_rerank,
                plan.resolved_question,
                plan.required_aspects,
                Found(merged, pool.nearest),
                metadata=merged_meta,
                passage_chars=rr_chars,
            )
            if reranked_rescue.failure is None and not reranked_rescue.gated and reranked_rescue.found.passages:
                selected_passages = reranked_rescue.found.passages
                coverage = dict(reranked_rescue.aspect_coverage)
                sent = compose(parts, selected_passages, system=system)
                missing = _post_trim_missing(plan.required_aspects, coverage, sent.passages)

    meta["rescue_used"] = rescue_used
    meta["aspect_coverage"] = coverage
    meta["missing_aspects"] = missing

    # Step 30: Evidence Gate — stop if any required aspect still lacks evidence.
    if missing or not sent.passages:
        return (
            ChatOutcome(
                "insufficient_evidence",
                "Mình chưa kiểm tra được độ phù hợp của các đoạn nguồn." if rerank_failed else INSUFFICIENT_COPY,
                [],
                [p.id for p in selected_passages],
                searched=_read_searched(selected_passages),
                nearest_chapter=_nearest(selected_passages[0] if selected_passages else None),
            ),
            steps,
            meta,
        )

    list(_begin(steps, trace.read_step(sent.passages)))
    list(_end(steps, "read"))

    # Step 31-34: Stage A + Postcheck + Stage B (with consent) + Conditional NLI.
    policy = personalize.for_turn(
        conn,
        scope.learner_id,
        list(dict.fromkeys(p.competency_code for p in sent.passages if p.competency_code)),
        normalise(plan.resolved_question, glossary),
    )
    prepared = Prepared(
        None,
        steps,
        "answer",
        system,
        sent.user,
        sent.passages,
        {p.id: p.text for p in sent.passages},
        plan.resolved_question,
        policy,
    )
    return _answer_with_requirements(gw, prepared, plan.response_requirements, raw_question), steps, meta

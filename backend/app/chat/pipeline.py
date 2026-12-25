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
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Literal

from app.chat import adapt, clarify, personalize, trace, teaching, teaching_render
from app.chat.personalize import Policy
from app.chat.compose import Part, compose
from app.chat.normalise import normalise
from app.chat.postcheck import Claim, Evidence, check_tier1, resolve_ids
from app.chat.pregate import PREGATE_PATH, is_patient_specific, load_patterns
from app.chat.retrieval import Passage, find, get_passages, with_section_context
from app.chat.trace import Step
from app.config import settings
from app.gateway import Gateway, GatewayError, ModelResult
from app.repo import content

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
    adapted: bool | None = None            # None: no learner policy; False: the layout stage failed, stage A shown
    adapt_failure: str | None = None       # why the layout stage failed (app/chat/adapt.py)
    base_text: str | None = None           # stage A's answer, when a learner policy applied: what the layout must keep
    teaching: dict | None = None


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
    evidence_scope: dict | None = field(default=None,kw_only=True)
    grounded: dict | None = field(default=None,kw_only=True)
    policy: Policy | teaching.TeachingPolicy | None = None
    teaching: dict | None = None


@lru_cache
def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


@lru_cache
def _pregate_rules():
    return load_patterns(PREGATE_PATH)


def parse_model_json(text: str, *, unique_keys=False) -> dict | None:
    """Accepts bare JSON, a ```json fence, or JSON embedded in prose; None when there is no object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        def pairs(values):
            out = {}
            for key, value in values:
                if key in out:
                    raise ValueError('duplicate_json_key')
                out[key] = value
            return out
        data = json.loads(text[start:end + 1], object_pairs_hook=pairs if unique_keys else None)
    except ValueError:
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
    """One call, plus one retry with the same prompt when the reply is not a JSON object or an answer has no claims."""
    version = settings()["prompt_versions"][task]
    messages = [{"role": "user", "content": user}]
    from app.chat import teaching_check
    teaching_verification = task == 'check' and teaching_check.count(user) is not None
    result = gw.complete(task, system, messages, version)
    data = parse_model_json(result.text, unique_keys=teaching_verification)
    # The model sometimes quotes its sources and stops there, which would read to the learner as "no material".
    stopped = task == 'answer' and data is not None and data.get('insufficient') is not True and not data.get('claims')
    if (data is None or stopped) and not teaching_verification:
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
    blocks = []
    for i, claim in enumerate(claims):
        cited = "\n".join(f"[{pid}] {passages[pid].text}" for pid in claim.passage_ids)
        blocks.append(f"Claim {i}: {claim.text}\nCited passages:\n{cited}")
    data, _result = _ask_model(gw, "check", _prompt("check_v1"), "\n\n".join(blocks))
    if data is None:
        return []
    raw = data.get("verdicts")
    verdicts = {v.get("i"): v.get("verdict") for v in (raw if isinstance(raw, list) else []) if isinstance(v, dict)}
    return [c for i, c in enumerate(claims) if verdicts.get(i) in ("yes", "partial")]


def _assemble(claims: list[Claim], passages: dict[str, Passage], separator: str = " ") -> tuple[str, list[dict]]:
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
    return separator.join(parts), citations


def generate(gw: Gateway, prepared: Prepared) -> Iterator[Event]:
    """The model call and the post-check: shared by chat, the tutor and the chat from a quiz item.
    Needs no database. Ends with ("done", outcome)."""
    if prepared.grounded is not None:
        from app.chat.grounded_answer import generate as generate_checked
        yield ('status','answering')
        outcome=generate_checked(gw,prepared)
        if prepared.teaching:
            # This route supplies teaching during grounded generation, not the
            # separate Bloom renderer. Preserve verification and do not claim
            # that the B1-B5 section contract has passed an adaptation check.
            outcome.teaching={**prepared.teaching,'adapted':None,'adaptation_path':'grounded_generation'}
            if isinstance(prepared.policy,teaching.TeachingPolicy) and prepared.policy.source:
                outcome.notice=' '.join(filter(None,[outcome.notice,prepared.policy.reason]))
        yield ('done',outcome)
        return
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
    claims = check_tier1(claims, evidence, prepared.check_text)
    claims = [c for c in claims if not _PREDICTION.search(c.text)]
    if claims and prepared.evidence_scope is not None:
        from app.chat.coverage import verify_claim_scope
        claims=verify_claim_scope(gw,claims,by_id,prepared.evidence_scope)
    if claims and prepared.evidence_scope is None and settings()["postcheck"]["tier2_enabled"]:
        try:
            claims = _check_tier2(gw, claims, by_id)
        except GatewayError:
            yield from _end(steps, "check")
            yield ("done", ChatOutcome("insufficient_evidence", UNANSWERED_COPY, [], retrieved_ids, result, MODEL_DOWN_NOTICE))
            return
    yield from _end(steps, "check", trace.check_step(produced))
    removed = produced - len(claims)
    if not claims:
        if prepared.evidence_scope and prepared.evidence_scope.get('_trace',{}).get('reason'):
            yield ('done',ChatOutcome('insufficient_evidence',UNANSWERED_COPY,[],retrieved_ids,result,'Chưa thể xác minh phạm vi và căn cứ của câu trả lời; vui lòng thử lại.',claims_checked=produced,claims_removed=removed))
            return
        yield ("done", _insufficient(retrieved_ids, result, claims_checked=produced, claims_removed=removed, searched=read))
        return
    # Stage B, only now that stage A has answered: the learner's layout of the same claims, or stage A's.
    adapted = failure = base_text = None
    omitted_sections = ()
    new_policy = isinstance(prepared.policy, teaching.TeachingPolicy)
    routing = (prepared.teaching or {}).get('routing') if isinstance(prepared.teaching, dict) else None
    if new_policy or routing:
        # The topic is settled on the passages the answer cites (their reviewed issue labels).
        cited_ids = {pid for c in claims for pid in c.passage_ids}
        policy, routing = teaching.resolve_topic(prepared.policy if new_policy else None, routing or {},
                                                 [p for p in passages if p.id in cited_ids])
        if new_policy:
            prepared.policy = policy
        prepared.teaching = {**(prepared.teaching or {}), 'routing': routing,
                             **(prepared.policy.metadata() if new_policy else {})}
    if prepared.policy is not None and (not new_policy or prepared.policy.bloom or prepared.policy.preference == 'basic' or prepared.policy.memory_hints):
        base_text = _assemble(claims, by_id)[0]
        by_id = {**by_id, **{p.id: p for p in prepared.policy.bridge}}   # a prerequisite bridge may be cited
        renderer = teaching_render.render if new_policy else adapt.render
        layout = renderer(lambda task, system, user: _ask_model(gw, task, system, user)[0],
                              prepared.question, claims, passages, prepared.policy,
                              **({'remaining': getattr(gw, 'remaining_seconds', None)} if new_policy else {}))
        failure = layout.failure
        if layout.claims is not None and any(_PREDICTION.search(c.text) for c in layout.claims):
            failure = "prediction"
        adapted = failure is None
        if adapted:
            claims = layout.claims
            omitted_sections = layout.omitted_sections
    text, citations = _assemble(claims, by_id, "\n\n" if new_policy and adapted else " ")
    metadata = {**prepared.teaching, "adapted": adapted, "adapt_failure": failure} if prepared.teaching else None
    if metadata is not None and new_policy and base_text is not None:
        metadata['adaptation_version'] = 'grounded-teaching-v3'
        metadata['adapt_trace'] = list(layout.diagnostics)
    if metadata is not None and omitted_sections:
        metadata['adapt_omitted_sections'] = list(omitted_sections)
    notice = REMOVED_NOTICE.format(k=removed) if removed else None
    if new_policy:
        selection = f"{prepared.policy.topic_label or 'Chủ đề chưa xác định'}: {prepared.policy.reason}"
        if prepared.policy.source == 'imported_demo':
            selection += " Hồ sơ mô phỏng chưa xác minh."
        if prepared.policy.preference == 'basic':
            selection += " Giải thích từ cơ bản theo yêu cầu, giữ nguyên mức năng lực trong hồ sơ."
        elif prepared.policy.preference == 'concise':
            selection += " Trình bày ngắn gọn theo yêu cầu, giữ đủ ý nền."
        if failure:
            selection += " Chưa áp dụng được cách giảng; đang hiển thị bản nền đã kiểm tra nguồn."
        elif 'example' in omitted_sections:
            selection += " Đã bỏ phần ví dụ chưa đủ căn cứ; phần giải thích đã được kiểm tra riêng."
        notice = " ".join(filter(None, [notice, selection]))
    routed_code = ((metadata or {}).get('routing') or {}).get('competency_code') if isinstance(metadata, dict) else None
    cited = list(dict.fromkeys([
        *([routed_code] if routed_code else []),
        *(by_id[c["passage_id"]].competency_code for c in citations
          if by_id[c["passage_id"]].competency_code),
    ]))
    yield ("done", ChatOutcome("answered", text, citations, retrieved_ids, result,
                               notice=notice,
                               claims_checked=produced, claims_removed=removed, cited_competencies=cited,
                               adapted=adapted, adapt_failure=failure, base_text=base_text, teaching=metadata))


def prepare_answer(conn, query: str, module_id: str | None = None, detail: bool = False,
                   clarifying: bool = False, *, found=None, learner_id: int | None = None,
                   session_id: int | None = None, topic_id: str | None = None,
                   profile_kind: str = 'lower', expand_context: bool = True) -> Iterator[Event]:
    """A chat question: pre-gate, normalise, retrieve. Yields the steps as they run, then
    ("prepared", Prepared). With `learner_id`, a learner policy (app/chat/personalize.py) is attached
    for the layout stage; the prompt that decides the answer is the same with or without it."""
    if is_patient_specific(query, _pregate_rules()):
        yield ("prepared", Prepared(ChatOutcome("declined", DECLINED_COPY, [], []), []))
        return

    new_teaching = settings().get('adaptive_teaching', {}).get('enabled', False)
    routing = policy = metadata = None
    search_query = query
    if new_teaching:
        routing, policy, search_query = teaching.for_turn(conn, learner_id, query, session_id=session_id,
                                                        topic_id=topic_id, profile_kind=profile_kind)
        if routing['state'] == 'needs_clarification':
            options = [{'term': t['id'], 'label_vi': t['label'], 'query': query, 'topic_id': t['id']}
                       for t in routing['candidates']]
            yield ('prepared', Prepared(ChatOutcome('needs_clarification',
                'Câu hỏi chưa xác định một chủ đề duy nhất. Bạn muốn dùng chủ đề nào?', [], [], clarify_options=options), []))
            return
        metadata = {'routing': routing, **(policy.metadata() if policy else {})}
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
    normalised = normalise(search_query, glossary)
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
                                    steps, question=query, policy=policy, teaching=metadata))
        return

    passages = with_section_context(conn, found.passages) if expand_context else found.passages
    yield from _begin(steps, trace.read_step(passages))
    parts = [Part("question", f"Câu hỏi: {query}\n")]
    if search_query != query:
        parts.append(Part('instruction', f'Ngữ cảnh câu nối tiếp (không phải nguồn kiến thức): {search_query}\n'))
    if detail:
        parts.append(Part("instruction", "Yêu cầu thêm: giải thích chi tiết hơn câu trả lời trước.\n"))
    parts.append(Part("instruction", "\n"))
    system = _prompt("answer_v2")
    sent = compose(parts, passages, system=system)
    if not new_teaching:
        policy = personalize.for_turn(conn, learner_id, list(dict.fromkeys(
            p.competency_code for p in sent.passages if p.competency_code)), normalised)
    yield from _end(steps, "read")
    yield ("prepared", Prepared(None, steps, "answer", system, sent.user, sent.passages,
                                {p.id: p.text for p in sent.passages}, query, policy, metadata))


def prepare_followup(conn, query, mode, session_id, *, learner_id=None, profile_kind='lower'):
    """Tutor moves reuse only the owned conversation's last cited evidence."""
    if is_patient_specific(query, _pregate_rules()):
        yield ('prepared', Prepared(ChatOutcome('declined', DECLINED_COPY, [], []), []))
        return
    last = conn.execute("select text,citations,teaching from chat_message where session_id=%s and role='assistant' and state='answered' order by id desc limit 1", (session_id,)).fetchone()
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
    system = _prompt('answer_v2')
    sent = compose([Part('instruction', f"{instructions.get(mode,'')}\n"), Part('question', f"Yêu cầu: {query}\n"),
                    Part('previous_answer', f"Trả lời trước: {last['text']}\n")], passages, system=system)
    policy = metadata = None
    if settings().get('adaptive_teaching', {}).get('enabled', False):
        anchor = ((last.get('teaching') or {}).get('routing') or {}).get('context_question', query)
        routing, policy, _ = teaching.for_turn(conn, learner_id, anchor, session_id=session_id, profile_kind=profile_kind,
                                             preference='basic' if mode == 'don_gian' else 'concise' if mode == 'ngan_gon' else 'auto')
        metadata = {'routing': routing, **(policy.metadata() if policy else {})}
    yield ('prepared', Prepared(None,steps,'answer',system,sent.user,sent.passages,{p.id:p.text for p in sent.passages},
                               anchor if policy else query, policy, metadata))


def _item_block(question: dict, chosen: str | None) -> str:
    correct = next(o["key"] for o in question["options"] if o["is_correct"])
    options = "\n".join(f"{o['key']}. {o['text']} — ghi chú của chuyên gia: {o['rationale']}"
                        for o in question["options"])
    return (f"Câu hỏi: {question['stem']}\nCác phương án:\n{options}\nĐáp án đúng: {correct}\n"
            f"Học viên đã chọn: {chosen or 'không rõ'}\nGiải thích của chuyên gia: {question['explanation']}")


def prepare_explain(conn, question: dict, chosen: str | None = None, *, learner_id=None) -> Iterator[Event]:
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
    policy, metadata = _item_teaching(conn, learner_id, question, sent.passages)
    yield ("prepared", Prepared(None, steps, "tutor", system, sent.user, sent.passages,
                                {p.id: f"{p.text}\n{item}" for p in sent.passages}, question['stem'], policy, metadata))


def prepare_quiz_chat(conn, question: dict, chosen: str | None, text: str, *, learner_id=None,
                      profile_kind='lower') -> Iterator[Event]:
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
    policy, metadata = _item_teaching(conn, learner_id, question, sent.passages, profile_kind)
    yield ("prepared", Prepared(None, steps, "quiz_chat", system, sent.user, sent.passages,
                                {p.id: f"{p.text}\n{item}" for p in sent.passages}, text, policy, metadata))


def _item_teaching(conn, learner_id, question, passages, profile_kind='lower'):
    if not settings().get('adaptive_teaching', {}).get('enabled', False):
        return None, None
    scopes = {teaching.passage_scope(p) for p in passages}
    rule = next((r for r in teaching.rules()['topics'] if scopes == {r['scope']}), None)
    routing, policy, _ = teaching.for_turn(conn, learner_id, question['stem'],
                                         scope_hint=rule['scope'] if rule else None, profile_kind=profile_kind)
    return policy, {'routing': routing, **(policy.metadata() if policy else {})}

"""L04, L10-L12, steps 11-15: Multi-turn LLM Router-Rewriter with bounded 1-round Recall."""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from app.chat.long_memory import VectorFn, recall_memories, validate_recall_request
from app.chat.memory_scope import MemoryScope
from app.chat.session_summary import BaseContext, ContextSnapshot, compose_context_snapshot
from app.config import settings
from app.gateway import Gateway, GatewayError
from app.privacy import clean
from app.repo import memory as memory_repo

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
ALLOWED_INTENTS = frozenset({"greeting", "knowledge", "rephrase", "clarification", "need_recall", "forget_request"})


# Preserve explicit presentation requests even if the LLM omits a field in its plan.
_EXPLICIT_REQUIREMENTS = {
    "example": r"\b(?:(?:cho|lấy|nêu|xin|đưa|thêm|có)\b[^.!?]{0,24}\bví dụ|ví dụ (?:của|đâu|minh họa))\b",
    "compare": r"\b(?:so sánh|phân biệt)\b",
    "simplify": r"\b(?:đơn giản hơn|dễ hiểu hơn|giải thích đơn giản)\b",
}


def _presentation_requirements(data, question):
    requested = data.get("response_requirements")
    supported = {item for item in requested if isinstance(item, str)} if isinstance(requested, list) else set()
    for name, pattern in _EXPLICIT_REQUIREMENTS.items():
        if re.search(pattern, question, re.IGNORECASE):
            supported.add(name)
    return tuple(name for name in _EXPLICIT_REQUIREMENTS if name in supported)


def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.txt").read_text(encoding="utf-8")


def _parse_json(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


@dataclass(frozen=True)
class RoutePlan:
    intent: Literal["greeting", "knowledge", "rephrase", "clarification", "forget_request", "error"]
    resolved_question: str
    required_aspects: list[str]
    queries: list[str]
    target_message_id: int | None = None
    clarification_question: str | None = None
    clarification_options: list[dict] = field(default_factory=list)
    active_topic: str | None = None
    active_entities: list[str] = field(default_factory=list)
    forget_target: dict | None = None
    memory_source_refs: list[str] = field(default_factory=list)
    recall_used: bool = False
    recalled_memories: list[dict] = field(default_factory=list)
    recall_embedding_failed: bool = False
    response_requirements: tuple[str, ...] = ()


def _ask_router(gw: Gateway, system: str, snapshot: ContextSnapshot) -> dict | None:
    user_text = "".join(part.text for part in snapshot.parts)
    version = settings()["prompt_versions"]["router"]
    messages = [{"role": "user", "content": user_text}]
    result = gw.complete("router", system, messages, version)
    data = _parse_json(result.text)
    if data is None:
        result = gw.complete("router", system, messages, version)
        data = _parse_json(result.text)
    return data


def _clarify_plan(
    question: str,
    *,
    options: list[dict] | None = None,
    recall_used: bool = False,
    recalled: list[dict] | None = None,
    embed_failed: bool = False,
    active_topic: str | None = None,
    active_entities: list[str] | None = None,
) -> RoutePlan:
    return RoutePlan(
        intent="clarification",
        resolved_question="",
        required_aspects=[],
        queries=[],
        clarification_question=question,
        clarification_options=options or [],
        active_topic=active_topic,
        active_entities=active_entities or [],
        recall_used=recall_used,
        recalled_memories=recalled or [],
        recall_embedding_failed=embed_failed,
    )


def _normalize_clarify_options(raw_options: list | None) -> list[dict]:
    """Normalize LLM clarification options into ClarifyOption shape ({term, label_vi, query})."""
    opts: list[dict] = []
    for o in (raw_options if isinstance(raw_options, list) else []):
        if not isinstance(o, dict):
            continue
        label = o.get("label_vi") or o.get("label") or o.get("term") or o.get("value")
        if not isinstance(label, str) or not label.strip():
            continue
        label_s = label.strip()[:200]
        term = str(o.get("term") or o.get("value") or label_s).strip()[:100]
        query = str(o.get("query") or label_s).strip()[:300]
        opts.append({"term": term, "label_vi": label_s, "query": query})
    return opts


def _validate_plan(
    data: dict | None,
    raw_question: str,
    allowed_refs: set[str],
    *,
    recall_used: bool,
    recalled: list[dict],
    embed_failed: bool,
    has_context: bool = False,
) -> RoutePlan:
    if not isinstance(data, dict):
        return RoutePlan("error", "", [], [], recall_used=recall_used, recalled_memories=recalled,
                         recall_embedding_failed=embed_failed)
    intent = data.get("intent")
    if not isinstance(intent, str) or intent not in ALLOWED_INTENTS or intent == "need_recall":
        return _clarify_plan(
            "Bạn muốn hỏi cụ thể về nội dung hoặc đối tượng nào?",
            recall_used=recall_used,
            recalled=recalled,
            embed_failed=embed_failed,
        )

    topic = data.get("active_topic")
    active_topic = str(topic).strip()[:200] if isinstance(topic, str) and topic.strip() else None
    raw_entities = data.get("active_entities") or []
    active_entities = [str(e).strip()[:120] for e in (raw_entities if isinstance(raw_entities, list) else []) if isinstance(e, str) and e.strip()][:5]
    raw_refs = data.get("memory_source_refs") or []
    source_refs = [str(r) for r in (raw_refs if isinstance(raw_refs, list) else []) if str(r) in allowed_refs]

    query_list = data.get("queries")
    raw_queries = [q.strip()[:300] for q in (query_list if isinstance(query_list, list) else []) if isinstance(q, str) and q.strip()]
    if intent == "clarification" and not recall_used and not has_context and raw_queries:
        intent = "knowledge"

    if intent == "clarification":
        cq = str(data.get("clarification_question") or "Bạn muốn hỏi rõ hơn về nội dung nào?").strip()
        opts = _normalize_clarify_options(data.get("clarification_options"))
        return _clarify_plan(
            cq, options=opts, recall_used=recall_used, recalled=recalled, embed_failed=embed_failed,
            active_topic=active_topic, active_entities=active_entities,
        )

    if intent == "greeting":
        return RoutePlan("greeting", clean(raw_question), [], [])

    requirements = _presentation_requirements(data, raw_question)
    if intent == "forget_request":
        ft = data.get("forget_target") if isinstance(data.get("forget_target"), dict) else {}
        topic = ft.get("topic")
        topic = topic.strip() if isinstance(topic, str) else ""
        explicit_all = ft.get("all") is True and re.search(
            r"\b(?:quên|xóa|xoá)\s+(?:hết|tất cả|toàn bộ)\b", raw_question, re.IGNORECASE
        )
        if not topic and not explicit_all:
            return _clarify_plan("Bạn muốn mình quên nội dung nào?")
        return RoutePlan(
            intent="forget_request",
            resolved_question=clean(raw_question),
            required_aspects=[],
            queries=[],
            forget_target={
                "topic": topic or None,
                "all": bool(not topic and explicit_all),
            },
            active_topic=active_topic,
            active_entities=active_entities,
            memory_source_refs=source_refs,
            recall_used=recall_used,
            recalled_memories=recalled,
            recall_embedding_failed=embed_failed,
        )

    if intent == "rephrase":
        target_id = data.get("target_message_id")
        return RoutePlan(
            intent="rephrase",
            response_requirements=requirements,
            resolved_question=str(data.get("resolved_question") or clean(raw_question)).strip(),
            required_aspects=[],
            queries=[],
            target_message_id=int(target_id) if isinstance(target_id, int) else None,
            active_topic=active_topic,
            active_entities=active_entities,
            memory_source_refs=source_refs,
            recall_used=recall_used,
            recalled_memories=recalled,
            recall_embedding_failed=embed_failed,
        )

    # knowledge intent
    max_q = settings()["multiturn"]["max_queries"]
    resolved = str(data.get("resolved_question") or clean(raw_question)).strip()[:500]
    aspect_list = data.get("required_aspects")
    aspects = list(dict.fromkeys(
        str(a).strip()[:200] for a in (aspect_list if isinstance(aspect_list, list) else []) if isinstance(a, str) and a.strip()
    ))[:3]
    if not aspects:
        aspects = [resolved]
    queries = list(dict.fromkeys(raw_queries))[:max_q]
    if not queries:
        queries = [resolved]
    return RoutePlan(
        intent="knowledge",
        response_requirements=requirements,
        resolved_question=resolved,
        required_aspects=aspects,
        queries=queries,
        active_topic=active_topic,
        active_entities=active_entities,
        memory_source_refs=source_refs,
        recall_used=recall_used,
        recalled_memories=recalled,
        recall_embedding_failed=embed_failed,
    )


def plan_turn(
    conn,
    gw: Gateway,
    scope: MemoryScope,
    base_ctx: BaseContext,
    snapshot: ContextSnapshot,
    raw_question: str,
    now: datetime,
    *,
    vector_fn: VectorFn | None = None,
) -> RoutePlan:
    """L04, L10-L12: Run Router round 1, optional bounded 1-round Recall + round 2, and validate plan."""
    system = _prompt("router_v1")
    allowed_refs = {str(m["id"]) for m in snapshot.tail_messages}
    try:
        data = _ask_router(gw, system, snapshot)
    except GatewayError:
        return RoutePlan("error", "", [], [])

    if not isinstance(data, dict):
        return RoutePlan("error", "", [], [])

    recall_used = False
    recalled: list[dict] = []
    embed_failed = False

    if data.get("intent") == "need_recall":
        if not scope.cross_session_allowed:
            return _clarify_plan(
                "Quyền ghi nhớ liên phiên đang tắt. Bạn có thể nêu rõ nội dung muốn hỏi trong phiên này không?"
            )
        req = data.get("recall_request") or {"query": raw_question, "time_window": "any"}
        validated_recall = validate_recall_request(req, scope, now)
        if validated_recall is None:
            return _clarify_plan("Bạn muốn tìm lại nội dung nào từ các buổi học trước?")
        recall_used = True
        recalled, embed_failed = recall_memories(conn, gw, validated_recall, scope, vector_fn=vector_fn)
        if not recalled:
            return _clarify_plan(
                "Mình chưa tìm thấy ngữ cảnh phù hợp từ các buổi trước. Bạn nói rõ chủ đề muốn hỏi nhé?",
                recall_used=True,
                recalled=[],
                embed_failed=embed_failed,
            )
        # Re-compose bounded context with recalled memories (R09 omission respected).
        snapshot2 = compose_context_snapshot(base_ctx, raw_question, recalled)
        alias_to_uuid = {f"M{i + 1}": mid for i, mid in enumerate(snapshot2.included_memory_ids)}
        allowed_refs = {str(m["id"]) for m in snapshot2.tail_messages}
        allowed_refs |= set(alias_to_uuid.values())
        try:
            data = _ask_router(gw, system, snapshot2)
        except GatewayError:
            return RoutePlan("error", "", [], [], recall_used=True, recalled_memories=recalled,
                             recall_embedding_failed=embed_failed)
        if isinstance(data, dict) and isinstance(data.get("memory_source_refs"), list):
            data["memory_source_refs"] = [
                alias_to_uuid.get(str(r), str(r)) for r in data["memory_source_refs"]
            ]

    # L11.2: Re-check consent epoch before finalizing RoutePlan.
    if recall_used and memory_repo.get_memory_epoch(conn, scope.learner_id) != scope.consent_epoch:
        recalled = []
        return _clarify_plan(
            "Quyền bộ nhớ vừa thay đổi. Bạn vui lòng nêu rõ nội dung cần hỏi nhé?",
            recall_used=True,
            recalled=[],
            embed_failed=embed_failed,
        )

    has_context = bool(
        snapshot.tail_messages
        or (
            snapshot.dialogue_state
            and (
                snapshot.dialogue_state.get("active_entities")
                or snapshot.dialogue_state.get("pending_clarification")
            )
        )
    )
    return _validate_plan(
        data,
        raw_question,
        allowed_refs,
        recall_used=recall_used,
        recalled=recalled,
        embed_failed=embed_failed,
        has_context=has_context,
    )

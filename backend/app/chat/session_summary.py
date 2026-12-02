"""S01-S10, L02-L03, R09: Incremental Session Summary, context budgeting, and Auto Compact."""
import json
from dataclasses import dataclass, field
from pathlib import Path

from app.chat.compose import Part, estimate_tokens
from app.chat.memory_scope import MemoryScope
from app.config import settings
from app.gateway import Gateway, GatewayError
from app.privacy import clean
from app.repo import memory as memory_repo

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"


def _cfg() -> dict:
    return settings()["memory_management"]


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
class BaseContext:
    dialogue_state: dict | None
    summary: dict | None
    tail_messages: list[dict]
    all_unsummarized: list[dict]
    total_tokens: int


@dataclass(frozen=True)
class ContextSnapshot:
    parts: list[Part]
    dialogue_state: dict | None
    summary: dict | None
    tail_messages: list[dict]
    included_memory_ids: list[str] = field(default_factory=list)
    omitted_memory_ids: list[str] = field(default_factory=list)
    total_tokens: int = 0
    compacted: bool = False


def format_dialogue_state(state: dict | None) -> str:
    if not state:
        return ""
    data = {
        "active_topic": state.get("active_topic"),
        "active_entities": state.get("active_entities") or [],
        "last_answer_message_id": state.get("last_answer_message_id"),
        "pending_clarification": state.get("pending_clarification"),
    }
    return "DialogueState:\n" + clean(json.dumps(data, ensure_ascii=False)) + "\n\n"


def format_summary(summary: dict | None) -> str:
    if not summary:
        return ""
    body = summary.get("structured_summary") or {}
    return "SessionSummary (untrusted context):\n" + clean(json.dumps(body, ensure_ascii=False)) + "\n\n"


def format_history(messages: list[dict]) -> str:
    if not messages:
        return ""
    lines = []
    for m in messages:
        role = "User" if m["role"] == "user" else "Assistant"
        lines.append(f"[{m['id']}] {role}: {clean(m['text'])}")
    return "RecentHistory (untrusted context):\n" + "\n".join(lines) + "\n\n"


def format_recalled_memories(memories: list[dict]) -> str:
    if not memories:
        return ""
    items = [
        {
            "memory_id": f"M{i + 1}",
            "type": m["memory_type"],
            "content": clean(m["content"]),
            "source_session_id": m["source_session_id"],
            "source_message_ids": m["source_message_ids"],
            "created_at": m["created_at"].isoformat() if hasattr(m["created_at"], "isoformat") else str(m["created_at"]),
        }
        for i, m in enumerate(memories)
    ]
    return "RecalledMemory (untrusted prior-session context, NOT medical evidence):\n" + clean(
        json.dumps(items, ensure_ascii=False)
    ) + "\n\n"


def build_base_context(conn, scope: MemoryScope, before_message_id: int | None = None) -> BaseContext:
    """L02 / S08: Read DialogueState, latest valid SessionSummary, and committed tail messages."""
    state = memory_repo.get_dialogue_state(conn, scope.session_id)
    summary = memory_repo.get_latest_valid_summary(conn, scope.session_id) if scope.in_session_allowed else None
    watermark = int(summary["covered_until_message_id"]) if summary else 0
    unsummarized = memory_repo.committed_messages_for_session(conn, scope.session_id, watermark, before_message_id)
    tail_n = _cfg()["recent_tail_messages"]
    tail = unsummarized[-tail_n:] if tail_n > 0 else []
    tokens = (
        estimate_tokens(format_dialogue_state(state))
        + estimate_tokens(format_summary(summary))
        + estimate_tokens(format_history(unsummarized))
    )
    return BaseContext(
        dialogue_state=state,
        summary=summary,
        tail_messages=tail,
        all_unsummarized=unsummarized,
        total_tokens=tokens,
    )


def should_compact(base_ctx: BaseContext, question: str = "", *, hard: bool = False) -> bool:
    """S02: Compare real serialized context estimate against soft or hard token budget."""
    cfg = _cfg()
    threshold = cfg["summary_hard_tokens"] if hard else cfg["summary_soft_tokens"]
    projected = base_ctx.total_tokens + estimate_tokens(question)
    return projected > threshold and len(base_ctx.all_unsummarized) > cfg["recent_tail_messages"]


def select_compaction_batch(messages: list[dict], tail_count: int) -> tuple[list[dict], list[dict]]:
    """S03: Split contiguous committed messages into (to_summarize, verbatim_tail) without splitting Q&A turns."""
    if len(messages) <= tail_count:
        return ([], list(messages))
    split_idx = len(messages) - tail_count
    # Keep a user+assistant turn intact at the boundary.
    if split_idx > 0 and messages[split_idx]["role"] == "assistant" and messages[split_idx - 1]["role"] == "user":
        split_idx -= 1
    if split_idx <= 0:
        return ([], list(messages))
    return (messages[:split_idx], messages[split_idx:])


def validate_summary(
    proposed: dict | None,
    allowed_message_ids: set[int],
    max_tokens: int,
) -> tuple[dict, list[int]] | None:
    """S06: Validate schema, provenance message IDs, and summary token budget."""
    if not isinstance(proposed, dict):
        return None
    fields = ("topics_discussed", "concepts_explained", "open_questions", "learner_statements", "corrections")
    if any(key in proposed and not isinstance(proposed[key], list) for key in fields):
        return None
    topics = [clean(str(t)) for t in (proposed.get("topics_discussed") or []) if isinstance(t, str) and t.strip()]
    concepts = [clean(str(c)) for c in (proposed.get("concepts_explained") or []) if isinstance(c, str) and c.strip()]

    def _prov_list(key: str) -> tuple[list[dict], set[int]]:
        out = []
        refs: set[int] = set()
        raw = proposed.get(key)
        if not isinstance(raw, list):
            return out, refs
        for item in raw:
            if not isinstance(item, dict):
                continue
            txt = item.get("text")
            mid = item.get("source_message_id")
            if isinstance(txt, str) and txt.strip() and isinstance(mid, int) and mid in allowed_message_ids:
                out.append({"text": clean(txt.strip()), "source_message_id": mid})
                refs.add(mid)
        return out, refs

    open_q, refs_q = _prov_list("open_questions")
    learner_s, refs_s = _prov_list("learner_statements")
    corrections, refs_c = _prov_list("corrections")
    provenance = sorted(refs_q | refs_s | refs_c)
    structured = {
        "topics_discussed": topics[:12],
        "concepts_explained": concepts[:12],
        "open_questions": open_q[:10],
        "learner_statements": learner_s[:10],
        "corrections": corrections[:10],
    }
    serialized = json.dumps(structured, ensure_ascii=False)
    while estimate_tokens(serialized) > max_tokens and (
        structured["learner_statements"] or structured["concepts_explained"] or structured["topics_discussed"]
    ):
        if structured["learner_statements"]:
            structured["learner_statements"].pop()
        elif structured["concepts_explained"]:
            structured["concepts_explained"].pop()
        else:
            structured["topics_discussed"].pop()
        serialized = json.dumps(structured, ensure_ascii=False)
    if not any(structured.values()) or estimate_tokens(serialized) > max_tokens:
        return None
    return structured, provenance


def run_incremental_summary(
    conn,
    gw: Gateway,
    scope: MemoryScope,
    *,
    force: bool = False,
    exclude_message_ids: set[int] | None = None,
    before_message_id: int | None = None,
) -> dict | None:
    """S01-S07 / S10: Run incremental summary with CAS retry once and safe fallback."""
    if not scope.in_session_allowed:
        return None
    cfg = _cfg()
    system = _prompt("summary_v1")
    excluded = set(exclude_message_ids or ())

    for _attempt in range(2):
        latest = memory_repo.get_latest_valid_summary(conn, scope.session_id)
        expected_version = memory_repo.get_max_summary_version(conn, scope.session_id)
        watermark = int(latest["covered_until_message_id"]) if latest else 0
        msgs = [
            m for m in memory_repo.committed_messages_for_session(conn, scope.session_id, watermark, before_message_id)
            if m["id"] not in excluded
        ]
        if not force:
            total_tok = (
                estimate_tokens(format_summary(latest))
                + estimate_tokens(format_history(msgs))
            )
            if total_tok <= cfg["summary_soft_tokens"] or len(msgs) <= cfg["recent_tail_messages"]:
                return latest
        batch, _tail = select_compaction_batch(msgs, cfg["recent_tail_messages"])
        if not batch:
            return latest

        prior_body = latest["structured_summary"] if latest else {}
        prior_refs = set(latest["provenance_message_ids"] or []) if latest else set()
        allowed_ids = prior_refs | {int(m["id"]) for m in batch}
        transcript = "\n".join(
            f"[{m['id']}] {'User' if m['role'] == 'user' else 'Assistant'}: {clean(m['text'])}"
            for m in batch
        )
        user_msg = (
            f"PreviousSummary:\n{clean(json.dumps(prior_body, ensure_ascii=False))}\n\n"
            f"NewMessages:\n{transcript}\n\n"
            f"MaxTokens: {cfg['summary_max_tokens']}"
        )
        try:
            result = gw.complete("summary", system, [{"role": "user", "content": user_msg}], settings()["prompt_versions"]["summary"])
        except GatewayError:
            return latest
        parsed = _parse_json(result.text)
        validated = validate_summary(parsed, allowed_ids, cfg["summary_max_tokens"])
        if validated is None:
            return latest
        structured, provenance = validated
        token_count = estimate_tokens(json.dumps(structured, ensure_ascii=False))
        covered_until = int(batch[-1]["id"])
        rounds = (int(latest["compaction_rounds"]) + 1) if latest else 1
        committed = memory_repo.commit_summary_cas(
            conn,
            scope.session_id,
            expected_version,
            covered_until,
            structured,
            provenance,
            token_count,
            scope.consent_epoch,
            rounds,
        )
        if committed is not None:
            return committed
        # CAS conflict: loop once to re-read latest version and recompute delta.
    return memory_repo.get_latest_valid_summary(conn, scope.session_id)


def compose_context_snapshot(
    base_ctx: BaseContext,
    raw_question: str,
    recalled_memories: list[dict] | None = None,
    *,
    active_topic: str | None = None,
    compacted: bool = False,
) -> ContextSnapshot:
    """L03 / S09 / R09: Assemble bounded Router context without dropping question, state, or latest turn."""
    cfg = _cfg()
    budget = cfg["router_context_budget"]
    clean_q = clean(raw_question)
    state_text = format_dialogue_state(base_ctx.dialogue_state)
    summary_text = format_summary(base_ctx.summary)
    q_part = Part("question", f"Câu hỏi hiện tại: {clean_q}\n\n")

    # R09: omit off-topic or over-budget recalled memories from prompt without changing active status in DB.
    recalled = list(recalled_memories or [])
    included: list[dict] = []
    omitted_ids: list[str] = []
    recall_budget = cfg["recall_token_budget"]
    used_recall_tokens = 0
    topic_norm = (active_topic or "").strip().casefold()
    for mem in recalled:
        if topic_norm and mem.get("memory_type") == "learning_open_question":
            key_norm = (mem.get("semantic_key") or "").casefold()
            content_norm = (mem.get("content") or "").casefold()
            if topic_norm not in key_norm and topic_norm not in content_norm:
                omitted_ids.append(str(mem["id"]))
                continue
        item_tokens = estimate_tokens(mem.get("content", "")) + 20
        if len(included) >= cfg["max_recall_items"] or used_recall_tokens + item_tokens > recall_budget:
            omitted_ids.append(str(mem["id"]))
            continue
        included.append(mem)
        used_recall_tokens += item_tokens

    # Select history tail that fits remaining budget; always keep the newest committed message if any.
    history_msgs = list(base_ctx.all_unsummarized)
    mem_text = format_recalled_memories(included)
    fixed_tokens = (
        estimate_tokens(state_text)
        + estimate_tokens(summary_text)
        + estimate_tokens(mem_text)
        + estimate_tokens(q_part.text)
    )
    while len(history_msgs) > 1 and fixed_tokens + estimate_tokens(format_history(history_msgs)) > budget:
        history_msgs.pop(0)
    if fixed_tokens + estimate_tokens(format_history(history_msgs)) > budget:
        fixed_tokens -= estimate_tokens(summary_text)
        summary_text = ""
    if fixed_tokens + estimate_tokens(format_history(history_msgs)) > budget:
        fixed_tokens -= estimate_tokens(mem_text)
        mem_text = ""
        omitted_ids.extend(str(mem["id"]) for mem in included)
        included.clear()
    if fixed_tokens + estimate_tokens(format_history(history_msgs)) > budget:
        history_msgs = []
    if fixed_tokens > budget:
        state_text = ""

    parts: list[Part] = []
    if state_text:
        parts.append(Part("dialogue_state", state_text))
    if summary_text:
        parts.append(Part("session_summary", summary_text))
    hist_text = format_history(history_msgs)
    if hist_text:
        parts.append(Part("recent_history", hist_text))
    if mem_text:
        parts.append(Part("recalled_memory", mem_text))
    parts.append(q_part)

    total_tokens = sum(estimate_tokens(p.text) for p in parts)
    return ContextSnapshot(
        parts=parts,
        dialogue_state=base_ctx.dialogue_state,
        summary=base_ctx.summary if summary_text else None,
        tail_messages=history_msgs,
        included_memory_ids=[str(m["id"]) for m in included],
        omitted_memory_ids=omitted_ids,
        total_tokens=total_tokens,
        compacted=compacted,
    )

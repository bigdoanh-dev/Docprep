"""Rerank and sufficiency gate for hybrid retrieval: one model call scores the RRF top 30 (0–3).

The model reached by API key scores every pooled passage; the best `top_k` by score are sent to the
answer model, ties keeping the RRF order. If even the best scores below `min_score`, the turn ends as
insufficient_evidence before any answer is written: the gate the hybrid path lacked.

Measured on the silver set (experiments/retrieval_eval, 2026-11-22): Hit@5 81% → 100%, Hit@1 38% → 96%,
and a gate at 2 kept 0/79 valid questions out and stopped 24/24 out-of-scope ones (Gemini Flash-Lite).

The call is optional: when it fails (quota, overload, a malformed reply), retrieval falls back to the
RRF top `top_k` with no gate, as before. A cancellation or a deadline still ends the turn.
"""
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from app.chat.retrieval import Found
from app.config import settings
from app.gateway import GatewayError, ModelUnavailable

PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "rerank_v1.txt"
# ask(system, user) -> parsed JSON or None
Ask = Callable[[str, str], dict | None]


@dataclass(frozen=True)
class Reranked:
    found: Found               # what the answer model gets; empty when the gate stopped the turn
    gated: bool                # True: the best score was below min_score
    failure: str | None        # why the RRF order was kept ("model_error", "malformed"), else None
    top_score: int | None


def cfg() -> dict:
    return settings()["retrieval"]["rerank"]


def _scores(data: dict | None, n: int) -> list[int] | None:
    raw = data.get("scores") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return None
    got = {}
    for k, v in raw.items():
        m = re.fullmatch(r"P?(\d+)", str(k).strip())
        if m and isinstance(v, (int, float)) and 0 <= v <= 3:
            got[int(m.group(1))] = int(v)
    if not got:
        return None
    return [got.get(i + 1, 0) for i in range(n)]       # a passage left unscored counts as unrelated


def user_message(question: str, found: Found, chars: int) -> str:
    blocks = "\n\n".join(f"[P{i + 1}] ({p.document_title} › {p.chapter or ''} › {p.section or ''})\n{p.text[:chars]}"
                         for i, p in enumerate(found.passages))
    return f"Câu hỏi: {question}\n\n{blocks}"


def apply(ask: Ask, question: str, pool: Found) -> Reranked:
    c = cfg()
    keep = lambda: Found(pool.passages[:c["top_k"]], pool.nearest)
    if not pool.passages:
        return Reranked(pool, False, None, None)
    try:
        scores = _scores(ask(PROMPT.read_text(encoding="utf-8"), user_message(question, pool, c["passage_chars"])),
                         len(pool.passages))
    except (GatewayError, ModelUnavailable):            # the chat worker raises the latter for a refused call
        return Reranked(keep(), False, "model_error", None)
    if scores is None:
        return Reranked(keep(), False, "malformed", None)
    best = max(scores)
    if best < c["min_score"]:
        # Nothing answers it: no passage is sent. The nearest one still names where the search came closest.
        return Reranked(Found([], pool.passages[0]), True, None, best)
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    chosen = [replace(pool.passages[i], score=float(scores[i])) for i in order[:c["top_k"]] if scores[i] > 0]
    return Reranked(Found(chosen, pool.nearest), False, None, best)


@dataclass(frozen=True)
class AspectReranked:
    found: Found
    aspect_coverage: dict[str, list[str]]
    missing_aspects: list[str]
    gated: bool
    failure: str | None
    top_score: int | None


def _aspect_user_message(question: str, aspects: list[str], found: Found, chars: int, metadata: dict[str, dict] | None) -> str:
    aspect_lines = "\n".join(f"A{i + 1}: {a}" for i, a in enumerate(aspects))
    blocks = []
    for i, p in enumerate(found.passages):
        meta = (metadata or {}).get(p.id, {})
        clf = meta.get("classification") or {}
        tags = clf.get("tags") or clf.get("augmentation", {}).get("keywords") or []
        tag_str = ", ".join(str(t) for t in tags[:8]) if tags else "none"
        blocks.append(
            f"[P{i + 1}] ({p.document_title} › {p.chapter or ''} › {p.section or ''} | tags: {tag_str})\n{p.text[:chars]}"
        )
    return f"Câu hỏi: {question}\n\nRequired Aspects:\n{aspect_lines}\n\nPassages:\n" + "\n\n".join(blocks)


def apply_aspect_rerank(
    ask: Ask,
    question: str,
    aspects: list[str],
    pool: Found,
    *,
    metadata: dict[str, dict] | None = None,
    passage_chars: int | None = None,
) -> AspectReranked:
    """Steps 22-24: Tag-aware aspect-level reranking (0-3 per aspect) with sufficiency gate."""
    c = cfg()
    if not pool.passages:
        return AspectReranked(pool, {}, [f"A{i + 1}" for i in range(len(aspects))], False, None, None)
    aspect_keys = [f"A{i + 1}" for i in range(len(aspects))]
    prompt_path = PROMPT.with_name("rerank_v2.txt")
    chars = passage_chars or c["passage_chars"]
    try:
        data = ask(
            prompt_path.read_text(encoding="utf-8"),
            _aspect_user_message(question, aspects, pool, chars, metadata),
        )
    except (GatewayError, ModelUnavailable):
        kept = Found(pool.passages[:c["top_k"]], pool.nearest)
        return AspectReranked(kept, {}, [], False, "model_error", None)

    overall = _scores(data, len(pool.passages))
    raw_aspects = data.get("aspect_scores") if isinstance(data, dict) else None
    if overall is None and not isinstance(raw_aspects, dict):
        kept = Found(pool.passages[:c["top_k"]], pool.nearest)
        return AspectReranked(kept, {}, [], False, "malformed", None)

    per_aspect: dict[str, list[int]] = {}
    if isinstance(raw_aspects, dict):
        for ak in aspect_keys:
            parsed = _scores({"scores": raw_aspects.get(ak)}, len(pool.passages))
            per_aspect[ak] = parsed if parsed is not None else [0] * len(pool.passages)
    else:
        for ak in aspect_keys:
            per_aspect[ak] = (overall if len(aspects) == 1 else None) or [0] * len(pool.passages)

    if overall is None:
        overall = [max((per_aspect[ak][i] for ak in aspect_keys), default=0) for i in range(len(pool.passages))]

    best = max(overall) if overall else 0
    if best < c["min_score"]:
        return AspectReranked(Found([], pool.passages[0]), {ak: [] for ak in aspect_keys}, aspect_keys, True, None, best)

    # Pick top passage(s) covering each aspect first, then highest overall scores up to top_k.
    chosen_indices: list[int] = []
    for ak in aspect_keys:
        ranked_for_ak = sorted(range(len(pool.passages)), key=lambda i: (-per_aspect[ak][i], -overall[i], i))
        for idx in ranked_for_ak:
            if per_aspect[ak][idx] >= c["min_score"] and idx not in chosen_indices:
                chosen_indices.append(idx)
                break
    for idx in sorted(range(len(pool.passages)), key=lambda i: (-overall[i], i)):
        if len(chosen_indices) >= c["top_k"]:
            break
        if overall[idx] > 0 and idx not in chosen_indices:
            chosen_indices.append(idx)
    chosen_indices = chosen_indices[:c["top_k"]]
    chosen = [replace(pool.passages[i], score=float(overall[i])) for i in chosen_indices]

    coverage: dict[str, list[str]] = {}
    missing: list[str] = []
    for ak in aspect_keys:
        supporting = [pool.passages[i].id for i in chosen_indices if per_aspect[ak][i] >= c["min_score"]]
        coverage[ak] = supporting
        if not supporting:
            missing.append(ak)

    return AspectReranked(Found(chosen, pool.nearest), coverage, missing, False, None, best)

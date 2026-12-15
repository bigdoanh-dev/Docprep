"""Keyword retrieval over the seeded corpus (demo: no dense vectors, no reranker).

PostgreSQL full-text search finds candidates and gives the tie-break rank. The score that
orders results and gates "enough evidence?" is IDF-weighted coverage: how much of the
question's content (its loose tokens and glossary concepts) the passage actually contains.
A raw ts_rank_cd value cannot do that job: it is not comparable between a short and a long
question, so no threshold separates an out-of-corpus question from a short in-corpus one.
"""
import math
import re
from dataclasses import dataclass

from app.chat.normalise import Normalised, fold_dashes, tokens
from app.config import settings
from app.repo import corpus
from app.text import unaccent

_COLUMNS = """p.id, p.document_id, d.title as document_title, p.chapter, p.section, p.page_start, p.article,
              p.text, p.text_unaccented, p.context, p.context_unaccented, p.competency_code"""


@dataclass(frozen=True)
class Passage:
    id: str
    document_id: str
    document_title: str
    chapter: str | None
    section: str | None
    page_start: int | None
    article: str | None
    text: str
    score: float
    competency_code: str | None = None


@dataclass(frozen=True)
class Found:
    """What retrieval found: the passages that count as evidence, best first, and, when there is none,
    the candidate that came nearest to the threshold (None when nothing shared a word with the question)."""
    passages: list[Passage]
    nearest: Passage | None = None


def _passage(row: dict, score: float) -> Passage:
    return Passage(id=row["id"], document_id=row["document_id"], document_title=row["document_title"],
                   chapter=row["chapter"], section=row["section"], page_start=row["page_start"],
                   article=row["article"], text=row["text"], score=score, competency_code=row["competency_code"])


_REAL = "not exists (select 1 from document d where d.id = p.document_id and d.is_synthetic) and corpus_passage_visible(p.id)"


def _idf(conn, terms: list[str]) -> dict[str, float]:
    corpus.scope(conn)
    # The sample bank's placeholder passages are not part of the corpus: they are neither counted nor found.
    total = conn.execute(f"select count(*) c from passage p where {_REAL}").fetchone()["c"]
    rows = conn.execute(
        f"""select t, (select count(*) from passage p where p.tsv @@ to_tsquery('simple', t) and {_REAL}) as df
           from unnest(%s::text[]) as t""", (terms,)).fetchall()
    return {r["t"]: math.log(1 + (total - r["df"] + 0.5) / (r["df"] + 0.5)) for r in rows}


def _has_phrase(haystack: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", haystack) is not None


def _coverage(n: Normalised, haystack: str, idf: dict[str, float]) -> float:
    present = set(tokens(haystack))
    covered = total = 0.0
    for tok in n.loose:
        total += idf[tok]
        if tok in present:
            covered += idf[tok]
    for forms in n.concepts:
        # A glossary concept counts as a whole: it is covered only when one of its forms
        # appears as a phrase, and it weighs as much as all the words of its canonical term.
        weight = sum(idf[t] for t in tokens(forms[0]))
        total += weight
        if any(_has_phrase(haystack, f) for f in forms):
            covered += weight
    return covered / total if total else 0.0


def search(conn, n: Normalised, top_k: int, min_score: float, module_id: str | None = None) -> list[Passage]:
    return find(conn, n, top_k, min_score, module_id).passages


def find(conn, n: Normalised, top_k: int, min_score: float, module_id: str | None = None,
         competency_codes: list[str] | None = None) -> Found:
    """Keyword search. `competency_codes` limits it to passages of those competencies (the layout
    stage uses it for the prerequisite a learner is weak on, app/chat/personalize.py)."""
    corpus.scope(conn)
    if not n.terms:
        return Found([])
    tsquery = " | ".join(n.terms)  # terms are \w+ tokens, so no escaping is needed
    params: list = [tsquery, tsquery]
    module_filter = ""
    if module_id:
        module_filter = "and p.competency_code = any(select unnest(competency_codes) from module where id = %s)"
        params.append(module_id)
    if competency_codes is not None:
        module_filter += " and p.competency_code = any(%s)"
        params.append(competency_codes)
    rows = conn.execute(
        f"""select {_COLUMNS}, ts_rank_cd(p.tsv, to_tsquery('simple', %s), 1) as rank,
              m.classification_snapshot->'augmentation' as augmentation
            from passage p join document d on d.id = p.document_id
            left join corpus_release_member m on m.release_id=p.release_id and m.passage_id=p.id
            where p.tsv @@ to_tsquery('simple', %s) and not d.is_synthetic and corpus_passage_visible(p.id) {module_filter}""", params).fetchall()
    if not rows:
        return Found([])

    scoring_terms = list(dict.fromkeys(n.loose + [t for forms in n.concepts for f in forms for t in tokens(f)]))
    idf = _idf(conn, scoring_terms)
    # The evidence gate uses coverage alone. For ordering, a passage whose heading (document,
    # chapter, section) names what was asked gets a bonus: it is the passage *about* the topic,
    # not one that merely mentions it, and must not lose its place in the top k to a tie.
    heading_boost = settings()["retrieval"]["heading_boost"]
    scored, missed = [], []
    for row in rows:
        context = fold_dashes((row["context_unaccented"] if n.plain else row["context"]).lower())
        text = fold_dashes((row["text_unaccented"] if n.plain else row["text"]).lower())
        coverage = _coverage(n, f"{context} {text}", idf)
        if coverage >= min_score:
            meta = row.get("augmentation") or {}
            metadata = " ".join(meta.get("keywords", []) + [q["question"] for q in meta.get("questions", [])])
            metadata = unaccent(metadata) if n.plain else metadata
            # Draft metadata can break a close ranking tie. It cannot admit unsupported evidence.
            boost = 0.03 * _coverage(n, fold_dashes(metadata.lower()), idf) if metadata else 0
            scored.append((coverage + heading_boost * _coverage(n, context, idf) + boost, row["rank"], row))
        elif coverage > 0:
            missed.append((coverage, row["rank"], row))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]["id"]))
    if scored:
        return Found([_passage(row, score) for score, _rank, row in scored[:top_k]])
    missed.sort(key=lambda s: (-s[0], -s[1], s[2]["id"]))
    return Found([], _passage(missed[0][2], missed[0][0]) if missed else None)


def with_section_context(conn, passages: list[Passage]) -> list[Passage]:
    """Add at most one short sibling as a distinct citable passage in the same release and revision."""
    if not passages or not any(p.id.startswith("yhdp:") for p in passages):
        return passages
    ids = [p.id for p in passages]
    row = conn.execute(
        f"""select {_COLUMNS} from passage p join document d on d.id=p.document_id
            join corpus_release_member sibling on sibling.release_id=p.release_id and sibling.passage_id=p.id
            join corpus_release_member hit on hit.release_id=sibling.release_id
              and hit.source_revision_ref=sibling.source_revision_ref
              and hit.classification_snapshot->'augmentation'->>'parent_id'
                  = sibling.classification_snapshot->'augmentation'->>'parent_id'
              and hit.classification_snapshot->'augmentation'->>'context_child_id'
                  = sibling.classification_snapshot->'augmentation'->>'source_chunk_id'
            join passage source on source.id=hit.passage_id and source.document_id=p.document_id
              and source.competency_code=p.competency_code
            where hit.passage_id=any(%s) and not(p.id=any(%s)) and not d.is_synthetic
              and length(p.text)<=1800 and corpus_passage_visible(p.id)
            order by array_position(%s::text[], hit.passage_id), p.id limit 1""", (ids, ids, ids),
    ).fetchone()
    return [*passages, _passage(row, 0.0)] if row else passages


def get_passages(conn, ids: list[str]) -> dict[str, Passage]:
    corpus.scope(conn)
    rows = conn.execute(
        f"select {_COLUMNS} from passage p join document d on d.id = p.document_id where p.id = any(%s) and corpus_passage_visible(p.id)",
        (ids,)).fetchall()
    return {r["id"]: _passage(r, 0.0) for r in rows}


def _rrf_fuse_ids(rank_lists: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranks in rank_lists:
        for rank, pid in enumerate(ranks, start=1):
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def multi_query_find(
    conn,
    queries: list[str],
    glossary: list[dict],
    *,
    vector_fn=None,
    corpus_version: str | None = None,
    module_id: str | None = None,
    top_k: int = 30,
    rrf_k: int = 60,
) -> tuple[Found, dict[str, dict]]:
    """Steps 16-21: Multi-Query Hybrid RRF over FTS + optional pgvector, returning CandidatePool + YHDP metadata."""
    from app.chat.normalise import normalise
    import json

    corpus_version = corpus.scope(conn, corpus_version)
    module_filter = ""
    if module_id:
        module_filter = "and p.competency_code = any(select unnest(competency_codes) from module where id = %s)"

    per_query_lists: list[list[str]] = []
    for query in queries:
        norm = normalise(query, glossary)
        sparse_ids: list[str] = []
        if norm.terms:
            tsq = " | ".join(norm.terms)
            params: list = [tsq, *([module_id] if module_id else []), tsq]
            sparse_rows = conn.execute(
                f"""select p.id from passage p join document d on d.id = p.document_id
                    where not d.is_synthetic and corpus_passage_visible(p.id)
                      and p.tsv @@ to_tsquery('simple', %s) {module_filter}
                    order by ts_rank_cd(p.tsv, to_tsquery('simple', %s), 1) desc, p.id limit 30""",
                params,
            ).fetchall()
            sparse_ids = [r["id"] for r in sparse_rows]

        dense_ids: list[str] = []
        if vector_fn is not None:
            from app.repo import embeddings
            from app.gateway import GatewayError, ModelUnavailable
            from app.ollama_gateway import ModelCallUncertain
            try:
                vec, model_id, revision = vector_fn(query)
            except ModelCallUncertain:
                raise
            except (GatewayError, ModelUnavailable):
                vec = None
            if vec is None or not embeddings.ready(conn, model_id, revision, corpus_version):
                corpus.scope(conn, corpus_version)
                if sparse_ids:
                    per_query_lists.append(sparse_ids)
                continue
            corpus.scope(conn, corpus_version)
            vec_lit = json.dumps(vec)
            d_params: list = [
                model_id, revision, corpus_version or corpus.selected(conn), len(vec), vec_lit,
                *([module_id] if module_id else []), vec_lit,
            ]
            dense_rows = conn.execute(
                f"""select p.id from passage_embedding e join passage p on p.id = e.passage_id
                    join document d on d.id = p.document_id
                    where e.model = %s and e.revision = %s and e.corpus_version = %s
                      and not d.is_synthetic and corpus_passage_visible(p.id)
                      and e.content_hash = {embeddings.HASH} and vector_dims(e.embedding) = %s
                      and (1 - (e.embedding <=> %s::vector)) > 0 {module_filter}
                    order by e.embedding <=> %s::vector, p.id limit 30""",
                d_params,
            ).fetchall()
            dense_ids = [r["id"] for r in dense_rows]

        hybrid = _rrf_fuse_ids([lst for lst in (sparse_ids, dense_ids) if lst], k=rrf_k)
        if hybrid:
            per_query_lists.append([pid for pid, _ in hybrid[:30]])

    if not per_query_lists:
        return (Found([]), {})

    fused = _rrf_fuse_ids(per_query_lists, k=rrf_k)[:top_k]
    ids = [pid for pid, _ in fused]
    score_map = dict(fused)
    passages, meta_by_id = _hydrate_candidates(conn, ids, score_map)
    return Found(passages, passages[0] if passages else None), meta_by_id


def _hydrate_candidates(conn, ids, score_map):
    rows = conn.execute(
        f"""select {_COLUMNS}, m.classification_snapshot, m.release_id, m.source_revision_ref
            from passage p join document d on d.id = p.document_id
            left join corpus_release_member m on m.release_id = p.release_id and m.passage_id = p.id
            where p.id = any(%s) and not d.is_synthetic and corpus_passage_visible(p.id)""",
        (ids,),
    ).fetchall()
    by_id = {r["id"]: r for r in rows}
    passages = [_passage(by_id[pid], score_map[pid]) for pid in ids if pid in by_id]
    meta_by_id = {
        pid: {
            "classification": by_id[pid].get("classification_snapshot") or {},
            "release_id": by_id[pid].get("release_id"),
            "source_revision_ref": by_id[pid].get("source_revision_ref"),
        }
        for pid in ids if pid in by_id
    }
    return passages, meta_by_id


def expand_linked_chunks(conn, passages: list[Passage], *, max_links: int = 2, metadata: dict | None = None) -> list[Passage]:
    """Steps 25: Fetch linked sibling/note chunks in the exact same release and revision."""
    if not passages:
        return passages
    ids = [p.id for p in passages]
    rows = conn.execute(
        f"""select {_COLUMNS}, sibling.classification_snapshot, sibling.release_id, sibling.source_revision_ref
            from passage p join document d on d.id = p.document_id
            join corpus_release_member sibling on sibling.release_id = p.release_id and sibling.passage_id = p.id
            join corpus_release_member hit on hit.release_id = sibling.release_id
              and hit.source_revision_ref = sibling.source_revision_ref
              and hit.classification_snapshot->'augmentation'->>'parent_id'
                  = sibling.classification_snapshot->'augmentation'->>'parent_id'
              and (
                hit.classification_snapshot->'augmentation'->>'context_child_id'
                  = sibling.classification_snapshot->'augmentation'->>'source_chunk_id'
                or sibling.classification_snapshot->'augmentation'->>'context_child_id'
                  = hit.classification_snapshot->'augmentation'->>'source_chunk_id'
              )
            join passage source on source.id = hit.passage_id and source.document_id = p.document_id
            where hit.passage_id = any(%s) and not (p.id = any(%s)) and not d.is_synthetic
              and length(p.text) <= 1800 and corpus_passage_visible(p.id)
            order by array_position(%s::text[], hit.passage_id), p.id
            limit %s""",
        (ids, ids, ids, max_links),
    ).fetchall()
    existing = set(ids)
    out = list(passages)
    for row in rows:
        if row["id"] not in existing:
            out.append(_passage(row, 0.0))
            existing.add(row["id"])
            if metadata is not None:
                metadata[row["id"]] = {
                    "classification": row["classification_snapshot"] or {},
                    "release_id": row["release_id"],
                    "source_revision_ref": row["source_revision_ref"],
                }
    return out

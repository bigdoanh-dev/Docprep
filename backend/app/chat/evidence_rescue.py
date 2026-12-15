"""One deterministic, missing-aspect-only rescue plan; authority is never widened."""
from dataclasses import replace
from app.chat.route_plan import Query
from app.chat import coverage


def plan_for(plan,verdict,pack,*,remaining_seconds,already_run=False):
    if already_run:return None,'rescue_already_attempted'
    if remaining_seconds<coverage.config()['rescue_min_seconds']:return None,'deadline_reserved_for_generation_verification_commit'
    if verdict.status=='conflicting':return None,'unresolved_conflict_no_blind_rescue'
    if verdict.reason in ('rerank_unverified','semantic_verifier_unavailable','semantic_schema_invalid','verification_context_budget','unpublished_or_mixed_source_provenance'):
        return None,'verification_failure_not_retrieval_failure'
    if any('required_link_unavailable' in issues or 'table_link_not_published' in issues for issues in pack.blocked_roots.values()):
        return None,'linked_data_unpublished_or_unauthorized_no_scope_expansion'
    missing=[a for a in plan.required_aspects if next(r for r in verdict.cells if r['aspect_id']==a.id)['status'] in ('missing','partially_supported')][:2]
    if not missing:return None,'no_retrievable_missing_aspects'
    ids={a.id for a in missing};qs=[]
    for q in plan.rescue_queries:
        mapped=[i for i in q.aspect_ids if i in ids]
        if mapped:qs.append(Query(text=q.text,aspect_ids=mapped))
    covered={i for q in qs for i in q.aspect_ids}
    for a in missing:
        if a.id not in covered:
            # The versioned normalizer adds reviewed aliases. Tags are never a hard filter;
            # vector retrieval remains exact over the same scope (no ANN expansion).
            text=', '.join(a.entities)+' '+a.description
            if len(text)>400:return None,'rescue_query_budget'
            qs.append(Query(text=text,aspect_ids=[a.id]))
    if len(qs)>2:return None,'rescue_query_budget'
    return plan.model_copy(update={'required_aspects':missing,'search_queries':qs,'rescue_queries':[]}), 'router_fallback_or_versioned_dictionary'


def combine_pools(original,rescued,retained_ids,tok):
    from app.chat import multi_query
    # Retain accepted sources first; consider new candidates before re-seen ones. Old IDs
    # remain eligible: hydration can now reach a linked block as a root at depth zero.
    old=list(original.candidates);new=list(rescued.candidates);old_ids={c.passage.id for c in old}
    order=[c for c in old if c.passage.id in retained_ids]+[c for c in new if c.passage.id not in old_ids]+new+old
    selected=[];seen=set();limit=multi_query.config()['candidate_count'];budget=multi_query.config()['candidate_tokens'];tokens=0
    for c in order:
        if c.passage.id in seen:continue
        n=tok.count(c.passage.text)
        if len(selected)>=limit or tokens+n>budget:continue
        seen.add(c.passage.id);selected.append(c);tokens+=n
    return replace(original,candidates=selected,token_count=tokens)


def combine_scores(first,second,plan,ids):
    from app.chat.aspect_rerank import RankedPool
    slots={f'S{i+1}':(a.id,e) for i,(a,e) in enumerate((a,e) for a in plan.required_aspects for e in a.entities)}
    scores={p:{} for p in ids}
    for rank in (first,second):
        for pid,values in rank.scores.items():
            if pid not in scores:continue
            for sid,n in values.items():
                obligation=tuple(rank.slot_map.get(sid,()))
                key=next((k for k,v in slots.items() if v==obligation),None)
                if key:scores[pid][key]=n
    for pid in scores:
        for sid in slots:scores[pid].setdefault(sid,0)
    return RankedPool(list(ids),scores,first.rerank_degraded or second.rerank_degraded,
        second.reason or first.reason,first.calls+second.calls,first.token_usage+second.token_usage,
        first.latency_ms+second.latency_ms,slot_map=slots)


def diagnose(pool,pack,verdict):
    return {'missing_aspect_ids':[r['aspect_id'] for r in verdict.cells if r['status'] in ('missing','partially_supported')],
      'query_or_aspect_quota':'possible; rescue uses aspect-specific quota',
      'reviewed_dictionary_expansion':'versioned normalizer reused; no unverified drug synonym',
      'table_link':'unavailable_in_published_authorized_scope' if any('required_link_unavailable' in v or 'table_link_not_published' in v for v in pack.blocked_roots.values()) else 'not_confirmed_missing',
      'incorrect_tag':'NOT VERIFIED; tags remain soft',
      'ann_post_filter':'NOT APPLICABLE: exact scoped vector query is current baseline',
      'corpus_absence':'NOT VERIFIED; no hits do not prove corpus absence',
      'published_candidate_count':len(pool.candidates)}

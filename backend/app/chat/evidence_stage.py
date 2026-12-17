"""Stage 6 coordinator. Exactly one rescue attempt; same turn release and module throughout."""
from datetime import timedelta
from app.chat import coverage,atomic_budget,evidence_rescue,evidence_pack,query_normalization,retrieve_batch,multi_query,pipeline
from app.errors import ApiError


def prepare(worker,turn,learner,pool,plan,tok,window,version,module_id,metadata,etok,gateway):
    from app.chat.worker import TurnGateway,utcnow
    reserve=coverage.reserve_seconds()
    deadline=turn['deadline_at']-timedelta(seconds=reserve)
    bounded={**turn,'deadline_at':deadline}
    trace={'rounds':0,'attempted':False,'scope':{'corpus_version':version,'module_id':module_id},'seen_passage_ids':[c.passage.id for c in pool.candidates],'verification_calls':0,'verification_usage':[]}
    def remaining():return (turn['deadline_at']-utcnow()).total_seconds()
    def terminal(reason):
        cells=[{'aspect_id':a.id,'status':'unusable','evidence_ids':[],'reason':reason,'independent':False,'slots':[]} for a in plan.required_aspects]
        verdict=coverage.Coverage(cells,reason=reason)
        turn['_evidence_coverage']=verdict.metadata();turn['_rescue']=trace
        return pipeline.Prepared(pipeline.ChatOutcome('insufficient_evidence',pipeline.UNANSWERED_COPY,[],[],notice='Chưa thể xác minh đủ căn cứ trong ngân sách của lượt này.'),[]),[],{'gate':reason,'multi_query':True}
    if remaining()<=reserve:return terminal('deadline_reserved_for_generation_verification_commit')
    h,ranked,pack=worker.rank_evidence(bounded,learner,pool,plan,tok,window,version,module_id,return_parts=True)
    def evaluate(pack):
        if (deadline-utcnow()).total_seconds()<=0:
            cells=[{'aspect_id':a.id,'status':'unusable','evidence_ids':[],'reason':'verification_deadline','independent':False,'slots':[]} for a in plan.required_aspects]
            return coverage.Coverage(cells,reason='verification_deadline')
        limited={**turn,'deadline_at':min(deadline,utcnow()+timedelta(seconds=coverage.config()['timeout_s']))}
        checked=coverage.assess(pack,plan,tok,TurnGateway(worker,limited),window=window)
        trace['verification_calls']+=checked.calls;trace['verification_usage']+=checked.model_usage
        return checked
    verdict=evaluate(pack);worker.check(turn)
    from app.chat import grounded_answer
    def pack_answer(evidence,decision):
        from app.config import settings
        from app.chat import teaching
        style=policy=metadata=None
        if settings().get('adaptive_teaching',{}).get('enabled',False):
            with worker.pool.connection() as conn:
                worker.recheck_evidence(conn,turn,gateway)
                routing,policy,_=teaching.for_turn(conn,
                    learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                    plan.resolved_question,session_id=turn['session_id'],topic_id=turn['payload'].get('topic_id'),
                    profile_kind=turn['payload'].get('profile_kind','lower'))
            if policy:
                policy=teaching.align_policy(policy,routing,[e['passage'] for e in evidence.entries])
            metadata={'routing':routing,**(policy.metadata() if policy else {})}
        if grounded_answer.enabled() and decision.status in ('full','partial'):
            if metadata is not None:
                style={'detail':'detailed' if turn['payload'].get('detail',False) else 'standard'}
                from app.chat.memory_teaching import with_preferences
                policy=with_preferences(policy,turn.get('_memory_teaching_hints',()),turn['payload'])
                if policy:
                    style['teaching_instruction']=policy.instruction()
                    metadata={**(metadata or {}),**policy.metadata()}
            else:
                with worker.pool.connection() as conn:
                    worker.recheck_evidence(conn,turn,gateway)
                    style=grounded_answer.presentation(conn,learner['id'] if turn['context']['consent']['grants']['personalization']['granted'] else None,
                        list(dict.fromkeys(e['passage'].competency_code for e in evidence.entries if e['passage'].competency_code)),detail=turn['payload'].get('detail',False))
        packed=atomic_budget.pack(evidence,decision,plan,tok,window,context=turn.get('_generation_context'),learner_context=style)
        if metadata is not None:
            packed.prepared.policy=policy
            packed.prepared.teaching=metadata
        return packed
    packed=pack_answer(pack,verdict)
    first_cov=packed.coverage.metadata();rescue_plan,why=evidence_rescue.plan_for(plan,packed.coverage,pack,remaining_seconds=remaining())
    trace['reason']=why;trace['before']=first_cov
    trace['before_evidence_pack']=pack.metadata()
    trace['before_selected_evidence_ids']=[e['evidence_id'] for e in packed.entries]
    trace['diagnosis']=evidence_rescue.diagnose(pool,pack,packed.coverage)
    if rescue_plan is not None:
        trace.update(rounds=1,attempted=True,aspect_ids=[a.id for a in rescue_plan.required_aspects])
        # Build is deterministic; privacy/embedding/query budgets are checked again.
        cfg=multi_query.config()
        try:
            queries=query_normalization.build(rescue_plan,etok,max_queries=2,per_query_tokens=cfg['query_tokens'],total_tokens=cfg['batch_tokens'])
        except ApiError as exc:
            trace['reason']=exc.code if hasattr(exc,'code') else 'rescue_query_budget_or_privacy'
        else:
            fresh=retrieve_batch.run(worker.pool.connection,rescue_plan,queries,metadata,TurnGateway(worker,bounded).embed,tok,version,module_id,
                token_limit=min(cfg['candidate_tokens'],max(1,window-1024)),guard=lambda conn:worker.recheck_evidence(conn,turn,gateway))
            retained={e['passage_id'] for e in packed.entries}
            merged=evidence_rescue.combine_pools(pool,fresh,retained,tok)
            trace['retrieved_passage_ids']=[c.passage.id for c in fresh.candidates]
            trace['revisited_passage_ids']=sorted(set(trace['seen_passage_ids'])&set(trace['retrieved_passage_ids']))
            trace['retrieval']=fresh.metadata()
            # Rehydrate even seen roots. No permanent seen-ID exclusion and no authoring read.
            h,new_rank,_=worker.rank_evidence(bounded,learner,merged,rescue_plan,tok,window,version,module_id,return_parts=True)
            from dataclasses import replace
            attempted=replace(ranked,calls=ranked.calls+new_rank.calls,token_usage=ranked.token_usage+new_rank.token_usage,latency_ms=ranked.latency_ms+new_rank.latency_ms)
            if new_rank.rerank_degraded:
                trace['reason']='rescue_rerank_unverified_keep_initial_verified_subset'
                ranked=attempted
            else:
                merged_rank=evidence_rescue.combine_scores(ranked,new_rank,plan,h.roots)
                merged_pack=evidence_pack.build(h,merged_rank,plan.required_aspects,tok,token_limit=min(2304,max(1,window-1024)))
                merged_verdict=evaluate(merged_pack);worker.check(turn)
                if merged_verdict.status!='conflicting' and merged_verdict.reason in ('semantic_verifier_unavailable','semantic_schema_invalid','verification_context_budget','verification_deadline'):
                    trace['reason']='rescue_verification_failed_keep_initial_verified_subset'
                    trace['failed_verification']=merged_verdict.metadata();ranked=attempted
                else:
                    ranked=merged_rank;pack=merged_pack;verdict=merged_verdict
                    packed=pack_answer(pack,verdict)
    pack.gate_status='stage6_'+packed.coverage.status
    trace['after']=packed.coverage.metadata()
    trace['after_evidence_pack']=pack.metadata()
    turn['_ranked_pool']={'schema':'ranked.pool.v1','ordered_ids':ranked.ordered_ids,'scores':ranked.scores,'slot_map':ranked.slot_map,
                         'rerank_degraded':ranked.rerank_degraded,'reason':ranked.reason,'calls':ranked.calls,'model_usage':ranked.token_usage,'latency_ms':ranked.latency_ms,'prompt_version':ranked.prompt_version}
    turn['_evidence_pack']=pack.metadata()
    turn['_evidence_pack']['selected_evidence_ids']=[e['evidence_id'] for e in packed.entries]
    turn['_evidence_coverage']=packed.coverage.metadata();turn['_atomic_budget']=packed.budget;turn['_rescue']=trace
    turn['_candidate_pool']=pool.metadata()
    return packed.prepared,[],{'multi_query':True,'gate':packed.coverage.status,'degraded':pool.degraded,'timing':pool.timing,'rescue_rounds':trace['rounds']}

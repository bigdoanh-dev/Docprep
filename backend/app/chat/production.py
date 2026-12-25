"""Shared budgets, metadata-only durable spans and a provider circuit. No model I/O."""
import hashlib,json,math,time,threading
from contextlib import contextmanager
from datetime import datetime,timezone,timedelta
from psycopg.types.json import Jsonb
from app.config import settings
from app.errors import ApiError

_drops=0
_drop_lock=threading.Lock()

def dropped():
    with _drop_lock:return _drops

def _drop():
    global _drops
    with _drop_lock:_drops+=1

STAGES=frozenset(('context','router','retrieval','reranking','verification','generation','commit','total','first_progress','first_answer','model','queue'))


def config():
    c=settings()['production_controls']
    for k in ('max_model_calls','max_input_units','max_output_tokens','default_output_tokens','render_output_tokens','model_timeout_s','commit_reserve_s','circuit_failures','circuit_cooldown_s','trace_retention_days'):
        if not isinstance(c[k],(int,float)) or isinstance(c[k],bool) or not math.isfinite(c[k]) or c[k]<=0:raise RuntimeError('invalid_production_controls')
    if not 0<=c['trace_sample_rate']<=1:raise RuntimeError('invalid_trace_sampling')
    return c


def input_units(method,args):
    # UTF-8 byte upper bound plus envelope allowance, NOT provider-reported token usage.
    # Per-stage model-specific context checks remain authoritative for actual context windows.
    raw=json.dumps(args,ensure_ascii=False,separators=(',',':')).encode()
    return len(raw)+512


def output_reserve(gateway,task=None):
    # Only hosted models get the longer render limit: it covers their thinking tokens too.
    hosted=getattr(gateway,'hosted',None)
    limit=config()['render_output_tokens' if hosted and task in ('render','answer') else 'default_output_tokens']
    return min(limit,getattr(hosted,'max_tokens',limit))


def reserve(conn,turn,method,args,gateway):
    if turn['kind']=='index':return 0,0
    c=config();u=input_units(method,args);out=output_reserve(gateway,args[0]) if method=='complete' else 0
    row=conn.execute('select count(*) n,coalesce(sum(greatest(input_reserved,coalesce(tokens_in,0))),0) i,coalesce(sum(greatest(output_reserved,coalesce(tokens_out,0))),0) o from ai_model_call where turn_id=%s',(turn['id'],)).fetchone()
    if row['n']>=c['max_model_calls'] or row['i']+u>c['max_input_units'] or row['o']+out>c['max_output_tokens']:
        raise ApiError(409,'turn_budget_exhausted','Lượt AI đã hết ngân sách xử lý.')
    return u,out


def circuit_enter(conn,resource,turn):
    conn.execute('insert into ai_circuit(resource) values(%s) on conflict do nothing',(resource,))
    row=conn.execute('select *,clock_timestamp() as clock from ai_circuit where resource=%s for update',(resource,)).fetchone()
    now=row['clock']
    if row['open_until'] and row['open_until']>now:raise ApiError(503,'model_circuit_open','Dịch vụ mô hình tạm ngừng. Hãy thử lại sau.')
    if row['open_until']:
        if row['probe_until'] and row['probe_until']>now:raise ApiError(503,'model_circuit_open','Dịch vụ mô hình đang được kiểm tra.')
        conn.execute('update ai_circuit set probe_turn=%s,probe_until=%s where resource=%s',
                     (turn['id'],min(turn['deadline_at'],now+timedelta(seconds=config()['model_timeout_s'])),resource))


def circuit_end(conn,resource,turn,ok):
    if ok:
        conn.execute('update ai_circuit set failures=0,open_until=null,probe_turn=null,probe_until=null,updated_at=now() where resource=%s',(resource,))
    else:
        conn.execute("""update ai_circuit set failures=failures+1,
            open_until=case when failures+1>=%s then now()+%s::interval else open_until end,
            probe_turn=null,probe_until=null,updated_at=now() where resource=%s""",
            (config()['circuit_failures'],timedelta(seconds=config()['circuit_cooldown_s']),resource))


def sampled(turn):
    key=str((turn.get('context') or {}).get('trace_id') or turn['id'])
    return int(hashlib.sha256(key.encode()).hexdigest()[:8],16)/2**32 < config()['trace_sample_rate']


def _span(conn,turn,stage,elapsed_ms,outcome='ok',metadata=None):
    if stage not in STAGES:raise ValueError('unknown_trace_stage')
    if not sampled(turn):return
    # Flat numeric/boolean counters and backend-owned codes only. Never accept prompt/body/profile.
    allowed={'attempt','fence','state_version','calls','input_units','output_reserved','tokens_in','tokens_out','cost',
             'load_ms','prompt_eval_ms','generation_ms','candidates','evidence','aspects','rescue_rounds',
             'stage_enabled','model_call_count','gateway_invoked'}
    safe={k:v for k,v in (metadata or {}).items() if k in allowed and (v is None or isinstance(v,(int,float,bool))) and (not isinstance(v,float) or math.isfinite(v))}
    if turn.get('learner_id') is not None and (turn.get('context') or {}).get('consent'):
        from app.repo import turns,consent
        locked=conn.execute('select pg_try_advisory_xact_lock(71103,%s) locked',(turn['learner_id'],)).fetchone()['locked']
        if not locked:_drop();return
        try:consent.recheck(conn,turn['learner_id'],turn['context']['consent'])
        except ApiError:return
    safe['refs']=references(turn,stage)
    conn.execute('insert into ai_stage_span(turn_id,trace_id,stage,elapsed_ms,outcome,metadata) values(%s,%s,%s,%s,%s,%s)',
                 (turn['id'],(turn.get('context') or {}).get('trace_id'),stage,max(0,elapsed_ms),outcome if outcome in ('ok','error','degraded') else 'error',Jsonb(safe)))



def span(conn,turn,stage,elapsed_ms,outcome='ok',metadata=None):
    try:
        with conn.transaction():return _span(conn,turn,stage,elapsed_ms,outcome,metadata)
    except Exception:_drop()


def sweep(conn):
    conn.execute("delete from ai_stage_span where id in (select id from ai_stage_span where created_at<now()-%s::interval order by id limit 500)",
                 (timedelta(days=config()['trace_retention_days']),))


@contextmanager
def stage(worker,turn,name,metadata=None):
    start=time.monotonic();outcome='ok'
    try:yield
    except BaseException:outcome='error';raise
    finally:
        try:
            with worker.pool.connection(timeout=.1) as conn:span(conn,turn,name,(time.monotonic()-start)*1000,outcome,metadata)
        except Exception:_drop()  # Telemetry failure never converts an uncommitted draft to an answer.


def traced(name):
    from functools import wraps
    def decorator(fn):
        @wraps(fn)
        def invoke(worker,first,*args,**kwargs):
            turn=args[0] if name=='context' else first
            if name=='context':
                def iterate():
                    start=time.monotonic();saved=False
                    def finish(outcome):
                        try:
                            with first.transaction():span(first,turn,name,(time.monotonic()-start)*1000,outcome)
                        except Exception:pass
                    try:
                        for item in fn(worker,first,*args,**kwargs):
                            if item[0]=='prepared':
                                finish('ok');saved=True
                                yield item
                                return
                            yield item
                    except Exception:
                        if not saved:finish('error');saved=True
                        raise
                    finally:
                        if not saved:finish('ok')
                return iterate()
            if name == 'router':
                from app.chat import router
                if not router.enabled() or turn.get('kind') != 'chat':
                    return fn(worker,first,*args,**kwargs)
                metadata = {'stage_enabled': True, 'model_call_count': None}
                with stage(worker,turn,name,metadata):
                    result = fn(worker,first,*args,**kwargs)
                    metadata['stage_enabled'] = result is not None
                    metadata['model_call_count'] = result.trace.get('calls') if result is not None else 0
                    return result
            with stage(worker,turn,name):return fn(worker,first,*args,**kwargs)
        return invoke
    return decorator


def recheck_budget(conn,turn):
    if turn['kind']=='index':return
    c=config()
    row=conn.execute('select count(*) n,coalesce(sum(greatest(input_reserved,coalesce(tokens_in,0))),0) i,coalesce(sum(greatest(output_reserved,coalesce(tokens_out,0))),0) o from ai_model_call where turn_id=%s',(turn['id'],)).fetchone()
    if row['n']>c['max_model_calls'] or row['i']>c['max_input_units'] or row['o']>c['max_output_tokens']:
        raise ApiError(409,'turn_budget_exhausted','Lượt AI đã hết ngân sách xử lý.')


def references(turn,stage):
    import re
    def ident(v):
        s=str(v) if v is not None else ''
        return s if re.fullmatch(r'[A-Za-z0-9:_./@=-]{1,160}',s) else None
    def ids(values,limit=32):return [v for v in (ident(x) for x in list(values)[:limit]) if v]
    context=turn.get('context') or {}
    refs={k:v for k,v in {'session_ref':ident(turn.get('session_id')),
        'corpus_release_id':ident(context.get('corpus',{}).get('release_id')),
        'consent_version':ident(context.get('consent',{}).get('version')),
        'state_version':context.get('state_version'),'attempt':turn.get('attempt'),'fence':turn.get('fence')}.items() if v is not None}
    if stage in ('model','generation','verification'):
        from uuid import UUID
        try:refs['model_call_id'] = str(UUID(str(turn.get('_observed_model_call_id'))))
        except (ValueError,TypeError):pass
        task = turn.get('_observed_model_task')
        if task in ('embedding','router','answer','tutor','quiz_chat','hint','rerank','aspect_rerank',
                    'evidence_verify','evidence_scope','grounded_answer','conditional_nli','grounded_repair','check','render'):
            refs['model_task'] = task
    if stage in ('context','router'):
        refs['historical_turn_ids']=ids(turn.get('_memory_source_ids',[]),16)
        refs['aspect_ids']=ids(turn.get('_validated_aspect_ids',[]),8)
    if stage=='retrieval':
        pool=turn.get('_candidate_pool') or {}
        refs['candidates']=[{'passage_id':ident(c.get('passage_id')),
            'hits':[{'query_id':ident(h.get('query_id')),'aspect_ids':ids(h.get('aspect_ids',[]),8),
                     **{k:v for k,v in h.items() if k in ('fts_rank','vector_rank','fusion_score') and isinstance(v,(int,float))}}
                for h in c.get('hits',[])[:8]]} for c in pool.get('candidates',[])[:32]]
    if stage=='reranking':refs['ranked_ids']=ids((turn.get('_ranked_pool') or {}).get('ordered_ids',[]))
    if stage in ('verification','commit','total'):
        refs['evidence_ids']=ids([e.get('evidence_id') or e.get('id') for e in (turn.get('_evidence_pack') or {}).get('entries',[])],16)
        status=(turn.get('_evidence_coverage') or {}).get('status')
        if status in ('full','partial','insufficient','conflicting'):refs['evidence_decision']=status
    return refs


def runtime_inputs():
    """Shared safe configuration inputs for turn pinning and offline release evaluation."""
    import os
    from dotenv import dotenv_values
    from app.config import BACKEND_DIR
    values={**dotenv_values(BACKEND_DIR/'.env'),**os.environ}
    keys=('PHASE_COVERAGE_WITNESS_ENABLED','PHASE_ROUTER_ARCHITECTURE','PHASE_ROUTER_SAMPLING_SEED','PHASE_ROUTER_RESOLVER_ENABLED','PHASE_ROUTER_PROMPT_VERSION','PHASE_MODEL_PROVIDER','PHASE_CONTEXT_ENABLED','PHASE_ROUTER_ENABLED','PHASE_MULTI_RETRIEVAL_ENABLED',
          'PHASE_ASPECT_RERANK_ENABLED','PHASE_EVIDENCE_COVERAGE_ENABLED',
          'PHASE_ACTIVE_TURNS','PHASE_MODEL_SLOTS','PHASE_POOL_MAX','PHASE_MAX_WAITING','PHASE_QUEUE_SECONDS',
          'PHASE_TURN_SECONDS','PHASE_LEASE_SECONDS','PHASE_LEARNER_PENDING','PHASE_REQUESTS_PER_MINUTE',
          'PHASE_DISPATCH_ATTEMPTS','PHASE_WORKER_ATTEMPTS','YHDP_LLM_MODEL','YHDP_EMBED_MODEL',
          'YHDP_LLM_NUM_CTX','YHDP_OLLAMA_TIMEOUT_SECONDS','YHDP_ANTHROPIC_MODEL','YHDP_ANTHROPIC_EFFORT',
          'YHDP_ANTHROPIC_MAX_TOKENS','YHDP_ANTHROPIC_TIMEOUT_SECONDS','YHDP_GOOGLE_MODEL',
          'YHDP_GOOGLE_MAX_TOKENS','YHDP_GOOGLE_TIMEOUT_SECONDS')
    return {k:values.get(k) for k in keys}

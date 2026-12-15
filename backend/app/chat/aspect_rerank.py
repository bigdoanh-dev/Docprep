"""One structured score matrix across aspects. Model IDs never become evidence IDs."""
from dataclasses import dataclass,field
from pathlib import Path
import json,hashlib,time,random
from types import SimpleNamespace
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from app.chat import evidence_policy
from app.gateway import GatewayError,ModelUnavailable
from app.ollama_gateway import ModelCallUncertain
from app.errors import ApiError

VERSION='aspect-rerank-v1';PROMPT=Path(__file__).resolve().parents[1]/'prompts/aspect_rerank_v1.txt'
class ScoreRow(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    candidate_id: str
    aspect_scores: dict[str,int]
class Matrix(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    scores: list[ScoreRow]=Field(min_length=1,max_length=12)

@dataclass
class RankedPool:
    ordered_ids: list[str]
    scores: dict
    rerank_degraded: bool
    reason: str | None
    calls: int
    token_usage: list=field(default_factory=list)
    latency_ms: float=0
    prompt_version: str=VERSION
    aliases: dict=field(default_factory=dict)
    slot_map: dict=field(default_factory=dict)


def schema(context=None):
    result=Matrix.model_json_schema()
    if isinstance(context,dict):
        ids=[c['id'] for c in context.get('candidates',[])];slots=[a['id'] for a in context.get('aspects',[])]
        row=result['$defs']['ScoreRow']['properties'];row['candidate_id']={'type':'string','enum':ids}
        row['aspect_scores']={'type':'object','properties':{i:{'type':'integer','minimum':0,'maximum':3} for i in slots},'required':slots,'additionalProperties':False}
        result['properties']['scores'].update(minItems=len(ids),maxItems=len(ids))
    return result


def request(hydrated,aspects,question,tok,*,order='seeded'):
    cfg=evidence_policy.config();ids=sorted(hydrated.roots)
    if len(ids)>cfg['candidates']:raise ApiError(422,'rerank_candidate_limit','Quá nhiều candidate cho rerank.')
    aliases={f'P{i+1}':pid for i,pid in enumerate(ids)};reverse={v:k for k,v in aliases.items()}
    ordered=list(ids)
    if order=='reverse':ordered.reverse()
    elif order=='seeded':random.Random(hashlib.sha256(question.encode()).hexdigest()).shuffle(ordered)
    elif order!='canonical':raise ValueError('rerank order')
    candidates=[]
    for pid in ordered:
        b=hydrated.blocks[pid];linked=[]
        for edge in hydrated.edges.get(pid,[])[:cfg['max_links']]:
            target=hydrated.blocks.get(edge['target'])
            if target:
                linked.append({'relation':edge['relation'],'header':tok.clip(target.meta.get('contextual_header') or target.context,48),
                  'caption':tok.clip(target.meta.get('caption') or '',32),'columns':target.meta.get('table',{}).get('column_headers',[]),
                  'preview':tok.clip(target.passage.text,cfg['linked_preview_tokens']),'preview_only':True})
        # Soft metadata only. No learner/profile or source authority comes from tags.
        tags={k:b.tags[k] for k in ('van_de','mien','bloom_ceiling','content_type','population') if k in b.tags}
        candidates.append({'id':reverse[pid],'text_preview':tok.clip(b.passage.text,cfg['preview_tokens']),
          'header':tok.clip(b.meta.get('contextual_header') or b.context,64),'section':b.meta.get('section_path',[])[:8],
          'caption':b.meta.get('caption'),'tags_soft':tags,'quality_flags':b.meta.get('quality_flags',[]),
          'linked_previews':linked,'link_issues':hydrated.issues.get(pid,[])})
    data={'question':question,'aspects':[{'id':a.id,'description':a.description,'entities':a.entities} for a in aspects],
          'candidates':candidates}
    return PROMPT.read_text(),data,aliases


def validate(raw,aliases,aspects):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError('duplicate JSON key')
            result[k]=v
        return result
    matrix=Matrix.model_validate(json.loads(raw,object_pairs_hook=unique));seen=set();required={a.id for a in aspects};scores={}
    for row in matrix.scores:
        if row.candidate_id not in aliases or row.candidate_id in seen or set(row.aspect_scores)!=required:
            raise ValueError('unknown/duplicate candidate or invalid aspect matrix')
        if any(isinstance(v,bool) or v<0 or v>3 for v in row.aspect_scores.values()):raise ValueError('invalid score')
        seen.add(row.candidate_id);scores[aliases[row.candidate_id]]=row.aspect_scores
    if seen!=set(aliases):raise ValueError('incomplete candidate matrix')
    return scores


def run(hydrated,aspects,question,tok,gateway,*,rrf_order=None,order='seeded',context_window=4096):
    cfg=evidence_policy.config();start=time.perf_counter();calls=0;usage=[];all_scores={};reason=None
    slots=[SimpleNamespace(id=f'S{i+1}',description=a.description,entities=[entity],essential=a.essential) for i,(a,entity) in enumerate((a,e) for a in aspects for e in a.entities)]
    slot_map={slot.id:(a.id,e) for slot,(a,e) in zip(slots,((a,e) for a in aspects for e in a.entities),strict=True)}
    system,data,aliases=request(hydrated,slots,question,tok,order=order)
    fallback=list(rrf_order or hydrated.roots)
    def count(cs):return tok.messages(system,json.dumps({**data,'candidates':cs},ensure_ascii=False,separators=(',',':')))
    def output_cost(cs):return tok.count(json.dumps({'scores':[{'candidate_id':c['id'],'aspect_scores':{s.id:0 for s in slots}} for c in cs]},separators=(',',':')))
    limit=min(cfg['input_tokens'],context_window-cfg['output_tokens']);batches=[];current=[]
    for candidate in data['candidates']:
        if count([*current,candidate])>limit or output_cost([*current,candidate])>cfg['output_tokens']*.7:
            if not current:return RankedPool(fallback,{},True,'rerank_input_budget',0,aliases=aliases,slot_map=slot_map)
            batches.append(current);current=[]
        if count([candidate])>limit:return RankedPool(fallback,{},True,'rerank_input_budget',0,aliases=aliases,slot_map=slot_map)
        current.append(candidate)
    if current:batches.append(current)
    if len(batches)>cfg['max_batches']:return RankedPool(fallback,{},True,'rerank_batch_budget',0,aliases=aliases,slot_map=slot_map)
    for batch in batches:
        allowed={c['id']:aliases[c['id']] for c in batch};feedback='';success=False
        for attempt in range(min(1,cfg['retries'])+1):
            prompt=system+feedback;user=json.dumps({**data,'candidates':batch},ensure_ascii=False,separators=(',',':'))
            if tok.messages(prompt,user)>limit:reason='rerank_input_budget';break
            calls+=1
            try:result=gateway.complete('aspect_rerank',prompt,[{'role':'user','content':user}],VERSION)
            except ModelCallUncertain:raise
            except (GatewayError,ModelUnavailable,TimeoutError):reason='model_unavailable';break
            usage.append({'model':result.model,'tokens_in':result.tokens_in,'tokens_out':result.tokens_out,'latency_ms':result.latency_ms})
            try:
                if tok.count(result.text)>cfg['output_tokens']:raise ValueError('output budget')
                all_scores.update(validate(result.text,allowed,slots));success=True;break
            except (ValidationError,ValueError):reason='invalid_matrix';feedback='\nRepair JSON: score each allowed candidate exactly once for every aspect, IDs unchanged, integers 0..3. No other fields.'
        if not success:return RankedPool(fallback,{},True,reason or 'invalid_matrix',calls,usage,(time.perf_counter()-start)*1000,aliases=aliases,slot_map=slot_map)
    order_ids=sorted(all_scores,key=lambda pid:(-max(all_scores[pid].values()),-sum(all_scores[pid].values()),pid))
    return RankedPool(order_ids,all_scores,False,None,calls,usage,(time.perf_counter()-start)*1000,aliases=aliases,slot_map=slot_map)

"""Published-source coverage: deterministic safety checks plus fallible semantic verification.

No memory/profile is accepted as evidence. Neither presence nor similarity establishes support.
"""
from dataclasses import dataclass,field
from pathlib import Path
from typing import Literal
import json,os,re,time
from pydantic import BaseModel,ConfigDict,Field
from app.config import settings
from app.gateway import GatewayError,ModelUnavailable
from app.ollama_gateway import ModelCallUncertain
from app.chat import coverage_witness

VERSION='evidence-coverage-v1'
PROMPT=Path(__file__).resolve().parents[1]/'prompts/evidence_coverage_v1.txt'
Status=Literal['supported','partially_supported','missing','conflicting','unusable']

def config():
    return {'enabled':False,'output_tokens':1024,'input_tokens':3072,'timeout_s':40,'generator_reserve':768,
            'schema_overhead':64,'scope_output_tokens':512,'generation_seconds':45,'verification_seconds':15,'commit_seconds':5,
            'rescue_min_seconds':100,'max_rescue_rounds':1,**settings().get('evidence_coverage',{})}
def enabled():return os.environ.get('PHASE_EVIDENCE_COVERAGE_ENABLED','1' if config()['enabled'] else '0')=='1'
def reserve_seconds():
    c=config();return c['generation_seconds']+c['verification_seconds']+c['commit_seconds']

class Cell(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    slot_id:str
    status:Status
    evidence_ids:list[str]=Field(max_length=12)
    reason:str=Field(min_length=1,max_length=300)
    independent:bool
    sufficient_sets:list[list[str]]=Field(default_factory=list,max_length=8)
    witnesses:list[coverage_witness.Witness]=Field(default_factory=list,max_length=12)
class Report(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    cells:list[Cell]=Field(min_length=1,max_length=24)

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('duplicate JSON key')
        d[k]=v
    return d

def schema(context=None):
    s=Report.model_json_schema()
    if coverage_witness.enabled():
        s['$defs']['Cell']['required']=list(dict.fromkeys([*s['$defs']['Cell']['required'],'witnesses']))
    else:
        s['$defs']['Cell']['properties'].pop('witnesses',None)
        s['$defs'].pop('Witness',None)
    if isinstance(context,dict):
        slots=[v['id'] for v in context.get('slots',[])];ids=[v['id'] for v in context.get('evidence',[])]
        s['$defs']['Cell']['properties']['slot_id']={'type':'string','enum':slots}
        s['$defs']['Cell']['properties']['evidence_ids']['items']={'type':'string','enum':ids} if ids else {'type':'string'}
        s['properties']['cells'].update(minItems=len(slots),maxItems=len(slots))
    return s

@dataclass
class Coverage:
    cells:list
    status:str='insufficient'
    allowed_aspects:list=field(default_factory=list)
    calls:int=0
    reason:str|None=None
    model_usage:list=field(default_factory=list)
    def metadata(self):return {'schema':VERSION,'status':self.status,'allowed_aspect_ids':self.allowed_aspects,'aspects':self.cells,'reason':self.reason,'calls':self.calls,'model_usage':self.model_usage}


def unit_problem(entry):
    text=entry['citable_text']
    # Conservative numeric Markdown table check; dimensionless tables must say so explicitly.
    if re.search(r'(?m)^\s*\|.*\d',text):
        units=r'(?i)(?<!\w)(?:mg|g|kg|ml|l|mmol|mol|mmhg|cm|mm|m|giờ|ngày|tuần|tháng|năm|tuổi|lần|ca|người|điểm|tỷ lệ|không thứ nguyên|dimensionless)(?!\w)|%|°[CF]'
        return not bool(re.search(units,text))
    return False


# Explicit atomic-integrity failures are not semantic evidence and cannot be
# overruled by a model. Other quality warnings still require semantic review.
ATOMIC_FAILURES=frozenset({'table_column_header_missing','table_footnote_missing',
    'required_link_unavailable','table_link_not_published','table_ocr_unresolved'})

def unusable_entry(entry):
    return unit_problem(entry) or bool(set(entry.get('quality_flags') or ()) & ATOMIC_FAILURES)


def invalid_identity(entries):
    ids=[e.get('evidence_id') for e in entries]
    pids=[e.get('passage_id') for e in entries]
    return (any(not isinstance(i,str) or not i for i in ids+pids)
        or len(ids)!=len(set(ids)) or len(pids)!=len(set(pids))
        or any(e.get('passage') is not None and getattr(e['passage'],'id',None)!=e['passage_id'] for e in entries))


def literal_conflicts(entries):
    """Potential contradiction only for identical literal conditions with different numbers/polarity.
    Semantic verifier handles paraphrases and context; Python is not medical entailment.
    """
    seen={};bad=set()
    for e in entries:
        for line in e['citable_text'].splitlines():
            if not re.search(r'\d|\bkhông\b',line,re.I):continue
            key=re.sub(r'(?<!\w)\d+(?:[.,]\d+)?(?!\w)','#',line.casefold())
            key=re.sub(r'\bkhông\s+','',key);key=' '.join(key.split())
            if not key or len(key)<12:continue
            for old in seen.get(key,[]):
                if set(old['aspect_ids'])&set(e['aspect_ids']) and old['document_revision']!=e['document_revision'] and old['line']!=line:
                    bad.update([old['evidence_id'],e['evidence_id']])
            seen.setdefault(key,[]).append({**e,'line':line})
    return bad


def decide(cov,plan):
    rows={v['aspect_id']:v for v in cov.cells}
    # Every entity obligation and dependency must be supported; no coverage-percent threshold.
    for _ in plan.required_aspects:
        for a in plan.required_aspects:
            row=rows[a.id]
            if row['status']=='supported' and any(rows[d]['status']!='supported' for d in a.depends_on):
                row.update(status='partially_supported',reason='dependency_not_supported',independent=False)
    if any(v['status']=='conflicting' for v in cov.cells):
        cov.status='conflicting';cov.allowed_aspects=[];return cov
    supported=[a.id for a in plan.required_aspects if rows[a.id]['status']=='supported']
    essential=[a.id for a in plan.required_aspects if a.essential]
    if essential and all(i in supported for i in essential):
        cov.status='full';cov.allowed_aspects=supported;return cov
    # Partial is an explicit safe independent subset, never a 5/6 or 90% rule.
    safe=plan.risk=='low' and plan.intent not in ('compare','assessment','clinical_red_flag')
    critical=r'(?i)liều|điều trị|chống chỉ định|ngoại lệ|ngưỡng|cấp cứu|treatment|contraindication'
    safe=safe and not re.search(critical,plan.resolved_question)
    allowed=[a.id for a in plan.required_aspects if a.id in supported and rows[a.id]['independent'] and not a.depends_on and not re.search(critical,a.description)] if safe else []
    cov.status='partial' if allowed else 'insufficient';cov.allowed_aspects=allowed
    return cov


def assess(pack,plan,tok,gateway,*,window=4096):
    slots=[{'id':f'S{i+1}','aspect_id':a.id,'entity':e,'description':a.description,'essential':a.essential,'depends_on':a.depends_on} for i,(a,e) in enumerate((a,e) for a in plan.required_aspects for e in a.entities)]
    if coverage_witness.enabled():
        for s in slots:s['obligation_relation']=coverage_witness.relation(s['description'])
    usable=[e for e in pack.entries if not unusable_entry(e)]
    unusable_ids={e['evidence_id'] for e in pack.entries if unusable_entry(e)}
    conflict_ids=literal_conflicts(usable)
    cells=[]
    for a in plan.required_aspects:
        ids=[e['evidence_id'] for e in usable if a.id in e['aspect_ids']]
        cells.append({'aspect_id':a.id,'status':'missing' if not ids else 'partially_supported','evidence_ids':ids,
                      'reason':'semantic_not_verified','independent':False,'slots':[]})
    cov=Coverage(cells)
    def fail(reason):
        cov.reason=reason
        for c in cov.cells:
            related={e['evidence_id'] for e in usable if c['aspect_id'] in e['aspect_ids']}
            if related&conflict_ids:c.update(status='conflicting',reason='potential_literal_conflict_unresolved',independent=False,evidence_ids=sorted(related&conflict_ids))
            else:c.update(status='unusable' if c['evidence_ids'] or any(c['aspect_id'] in e['aspect_ids'] for e in pack.entries) else 'missing',reason=reason,independent=False)
        return decide(cov,plan)
    if invalid_identity(pack.entries):return fail('invalid_evidence_identity')
    if pack.entries and (len({e.get('release_id') for e in pack.entries})!=1 or any(not all(e.get(k) for k in ('release_id','document_revision','source_hash')) or not e.get('verification','').startswith('published_snapshot;') for e in pack.entries)):return fail('unpublished_or_mixed_source_provenance')
    if pack.rerank_degraded:return fail('rerank_unverified')
    if not usable:return fail('no_usable_published_evidence')
    # Only full source text and published provenance enter semantic checking; no ContextPack.
    data={'question':plan.resolved_question,'slots':slots,'evidence':[{'id':e['evidence_id'],'aspect_ids':e['aspect_ids'],
         'text':e['citable_text'],'document':e['document'],'revision':e['document_revision'],'release':e['release_id'],
         'source_metadata':e.get('source_metadata',{}),'quality_flags':e['quality_flags']} for e in usable]}
    system=(PROMPT.with_name('evidence_coverage_witness_v1.txt') if coverage_witness.enabled() else PROMPT).read_text();user=json.dumps(data,ensure_ascii=False,separators=(',',':'));cfg=config()
    if tok.messages(system,user)+cfg['schema_overhead']>min(cfg['input_tokens'],window-cfg['output_tokens']):return fail('verification_context_budget')
    cov.calls=1
    try:r=gateway.complete('evidence_verify',system,[{'role':'user','content':user}],coverage_witness.VERSION if coverage_witness.enabled() else VERSION)
    except ModelCallUncertain:raise
    except (GatewayError,ModelUnavailable,TimeoutError):return fail('semantic_verifier_unavailable')
    cov.model_usage=[{'model':r.model,'tokens_in':r.tokens_in,'tokens_out':r.tokens_out,'latency_ms':r.latency_ms}]
    try:
        if tok.count(r.text)>cfg['output_tokens']:raise ValueError('output budget')
        report=Report.model_validate(json.loads(r.text,object_pairs_hook=unique));by={};valid={e['evidence_id']:e for e in usable}
        for c in report.cells:
            if c.slot_id in by or c.slot_id not in {s['id'] for s in slots} or len(c.evidence_ids)!=len(set(c.evidence_ids)) or not set(c.evidence_ids)<=valid.keys():raise ValueError('foreign/duplicate ID')
            s=next(s for s in slots if s['id']==c.slot_id)
            if any(s['aspect_id'] not in valid[i]['aspect_ids'] for i in c.evidence_ids):raise ValueError('wrong aspect evidence')
            if c.status in ('supported','partially_supported','conflicting') and not c.evidence_ids:raise ValueError('unsupported verdict')
            if c.status=='conflicting' and len(c.evidence_ids)<2:raise ValueError('conflict needs sources')
            if any(not group or len(group)!=len(set(group)) or not set(group)<=set(c.evidence_ids) for group in c.sufficient_sets):raise ValueError('invalid sufficient set')
            if c.status=='supported' and not c.sufficient_sets:c.sufficient_sets=[c.evidence_ids]
            if coverage_witness.enabled():
                rejection=coverage_witness.validate_cell(c,s,valid)
                if rejection:
                    c.status='unusable' if rejection in ('coverage_witness_missing','witness_not_in_published_evidence','witness_foreign_evidence') else 'missing'
                    c.reason=rejection;c.independent=False;c.sufficient_sets=[]
                    if c.status=='missing':c.evidence_ids=[]
            by[c.slot_id]=c
        if set(by)!={s['id'] for s in slots}:raise ValueError('incomplete matrix')
    except (ValueError,TypeError):return fail('semantic_schema_invalid')
    for row in cov.cells:
        sub=[by[s['id']] for s in slots if s['aspect_id']==row['aspect_id']]
        row['slots']=[{'slot_id':s['id'],'entity':s['entity'],**by[s['id']].model_dump(exclude={'slot_id'})} for s in slots if s['aspect_id']==row['aspect_id']]
        ids=list(dict.fromkeys(i for c in sub for i in c.evidence_ids));statuses=[c.status for c in sub]
        row.update(evidence_ids=ids,independent=all(c.independent for c in sub),reason='; '.join(dict.fromkeys(c.reason for c in sub))[:600])
        related={e['evidence_id'] for e in usable if row['aspect_id'] in e['aspect_ids']}
        if related&conflict_ids:row.update(status='conflicting',reason='potential_literal_conflict_unresolved',independent=False,evidence_ids=sorted(related&conflict_ids))
        elif 'conflicting' in statuses:row['status']='conflicting'
        elif all(s=='supported' for s in statuses):row['status']='supported'
        elif any(s in ('supported','partially_supported') for s in statuses):row['status']='partially_supported'
        elif 'unusable' in statuses or any(e['evidence_id'] in unusable_ids and row['aspect_id'] in e['aspect_ids'] for e in pack.entries):row['status']='unusable'
        else:row['status']='missing'
    return decide(cov,plan)


def support_options(row):
    # Each option is a complete verified combination for all entity slots. Bound the product.
    options=[set()]
    for slot in row.get('slots',[]):
        sets=slot.get('sufficient_sets') or [slot['evidence_ids']]
        if not sets:return []
        expanded=[a|set(b) for a in options for b in sets]
        if len(expanded)>32:return [set(row['evidence_ids'])]
        options=expanded
    return options if row.get('slots') else [set(row['evidence_ids'])]


def restrict(cov,selected_ids,plan):
    import copy
    result=copy.deepcopy(cov)
    for row in result.cells:
        if row['status']=='conflicting':continue
        fitting=[s for s in support_options(row) if s<=selected_ids]
        if row['status']=='supported' and fitting:
            row['evidence_ids']=sorted(min(fitting,key=len))
        elif row['status'] in ('supported','partially_supported') and not set(row['evidence_ids'])<=selected_ids:
            row.update(status='unusable',reason='atomic_group_exceeds_context_budget',independent=False)
    return decide(result,plan)


SCOPE_VERSION='evidence-scope-v1'
SCOPE_PROMPT=PROMPT.with_name('evidence_scope_v1.txt')
class ScopeVerdict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    i:int=Field(ge=0,le=31)
    allowed:bool
class ScopeReport(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    verdicts:list[ScopeVerdict]=Field(min_length=1,max_length=32)


def scope_schema(context=None):
    s=ScopeReport.model_json_schema()
    if isinstance(context,dict):
        indices=[c['i'] for c in context.get('claims',[])]
        s['$defs']['ScopeVerdict']['properties']['i']={'type':'integer','enum':indices}
        s['properties']['verdicts'].update(minItems=len(indices),maxItems=len(indices))
    return s


def verify_claim_scope(gateway,claims,passages,scope):
    from app.chat import context_pack
    if not claims or len(claims)>32:return []
    tok=context_pack.tokenizer(scope['model']);cfg=config()
    data={'allowed_aspects':scope['allowed_aspects'],'omitted_aspect_ids':scope['omitted_aspect_ids'],
          'claims':[{'i':i,'text':c.text,'passage_ids':c.passage_ids} for i,c in enumerate(claims)],
          'evidence':[{'id':pid,'text':p.text} for pid,p in passages.items()]}
    system=SCOPE_PROMPT.read_text();user=json.dumps(data,ensure_ascii=False,separators=(',',':'))
    trace=scope.setdefault('_trace',{'calls':0,'reason':None})
    if tok.messages(system,user)+cfg['schema_overhead']+cfg['scope_output_tokens']>scope['window']:
        trace['reason']='scope_context_budget';return []
    trace['calls']+=1
    try:r=gateway.complete('evidence_scope',system,[{'role':'user','content':user}],SCOPE_VERSION)
    except ModelCallUncertain:raise
    except (GatewayError,ModelUnavailable,TimeoutError):
        trace['reason']='scope_verifier_unavailable';return []
    trace['model_usage']={'model':r.model,'tokens_in':r.tokens_in,'tokens_out':r.tokens_out,'latency_ms':r.latency_ms}
    try:
        if tok.count(r.text)>cfg['scope_output_tokens']:raise ValueError('scope output budget')
        result=ScopeReport.model_validate(json.loads(r.text,object_pairs_hook=unique));indices=[v.i for v in result.verdicts]
        if len(set(indices))!=len(claims) or set(indices)!=set(range(len(claims))):raise ValueError('scope verdict IDs')
    except (ValueError,TypeError):
        trace['reason']='scope_schema_invalid';return []
    allowed={v.i for v in result.verdicts if v.allowed}
    return [c for i,c in enumerate(claims) if i in allowed]

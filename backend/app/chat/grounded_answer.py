"""Grounded draft -> deterministic guards -> conditional semantic NLI -> at most one repair.
No draft is an answer event. Only CheckedAnswer is eligible for the existing fenced commit.
"""
from dataclasses import dataclass,field
from pathlib import Path
from typing import Literal
from types import SimpleNamespace
import json,os,re,time,unicodedata
from pydantic import BaseModel,ConfigDict,Field
from app.config import settings
from app.chat import numeric_guard,coverage
from app.gateway import GatewayError,ModelUnavailable
from app.ollama_gateway import ModelCallUncertain
from app.privacy import PATTERNS

VERSION='grounded-answer-v1';NLI_VERSION='conditional-nli-v1';REPAIR_VERSION='grounded-repair-v1'
PROMPTS=Path(__file__).resolve().parents[1]/'prompts'
PROMPT=PROMPTS/'grounded_answer_v1.txt';NLI_PROMPT=PROMPTS/'conditional_nli_v1.txt';REPAIR_PROMPT=PROMPTS/'grounded_repair_v1.txt'

def config():return {'enabled':False,'output_tokens':1024,'nli_output_tokens':512,'max_claims':8,'repairs':1,'timeout_s':45,
                     'repair_min_seconds':45,'commit_seconds':5,'qualified_nli_models':[],**settings().get('grounded_answer',{})}
def enabled():return os.environ.get('PHASE_GROUNDED_ANSWER_ENABLED','1' if config()['enabled'] else '0')=='1'

class Strict(BaseModel):model_config=ConfigDict(extra='forbid',strict=True)
class DraftClaim(Strict):
    id:str=Field(pattern=r'^C[1-8]$')
    text:str=Field(min_length=1,max_length=1600)
    evidence_ids:list[str]=Field(min_length=1,max_length=12)
    aspect_ids:list[str]=Field(min_length=1,max_length=6)
    depends_on:list[str]=Field(default_factory=list,max_length=7)
class DraftAnswer(Strict):
    claims:list[DraftClaim]=Field(default_factory=list,max_length=8)
    insufficient:bool=False
    missing_aspects:list[str]=Field(default_factory=list,max_length=6)
    source_limitations:list[str]=Field(default_factory=list,max_length=4)
class Verdict(Strict):
    id:str
    label:Literal['entailment','contradiction','neutral']
class NLIResult(Strict):
    verdicts:list[Verdict]=Field(min_length=1,max_length=8)


def draft_schema(context=None):
    s=DraftAnswer.model_json_schema()
    if isinstance(context,dict):
        ids=[e['id'] for e in context.get('corpus_evidence',[])];aspects=[a['id'] for a in context.get('allowed_aspects',[])]
        p=s['$defs']['DraftClaim']['properties'];p['evidence_ids']['items']={'type':'string','enum':ids}
        p['aspect_ids']['items']={'type':'string','enum':aspects}
    return s

def nli_schema(context=None):
    s=NLIResult.model_json_schema()
    if isinstance(context,dict):
        ids=[c['id'] for c in context.get('claims',[])];s['$defs']['Verdict']['properties']['id']={'type':'string','enum':ids}
        s['properties']['verdicts'].update(minItems=len(ids),maxItems=len(ids))
    return s


def normalize(text):return ' '.join(re.sub(r'[^\w%<>≤≥.,/-]+',' ',text.casefold()).split()).strip(' .')
def literal_identity(text):return ' '.join(unicodedata.normalize('NFC',text).split()).rstrip(' .!?')
def forbidden_pii(text):
    # Reject rather than rewrite medical numbers. Public source IDs stay backend-only.
    private_person=bool(re.search(r'(?i)\b(?:bệnh nhân|học viên|sinh viên|người học)\s+(?:Nguyễn|Trần|Lê|Phạm|Hoàng|Huỳnh|Phan|Vũ|Võ|Đặng|Bùi|Đỗ|Hồ|Ngô|Dương|Lý)\s+\S+\s+\S+',text))
    return private_person or any(PATTERNS[i].search(text) for i in (0,1,3,4,5,6)) or bool(re.search(r'(?i)\b(?:CCCD|CMND|MSSV|họ tên|địa chỉ)\s*[:=]\s*\S+',text))


def presentation(conn,learner_id,codes,*,detail=False):
    """Only reviewed style instructions; no misconception text, profile numbers or extra sources."""
    from app.chat import personalize
    result={'detail':'detailed' if detail else 'standard'}
    if learner_id is None:return result
    # for_turn reads consent fail-closed; query=None prevents prerequisite retrieval.
    policy=personalize.for_turn(conn,learner_id,codes,query=None)
    if policy:result['teaching_instruction']=personalize.FRONTIER_MOVES[policy.frontier]
    return result


def input_data(entries,controls,question,context=None,learner=None):
    return {'resolved_question':question,'evidence_decision':controls['decision'],'allowed_aspects':controls['allowed_aspects'],
       'missing_aspects':controls['omitted_aspect_ids'],
       'conversation_context':{'purpose':'reference_resolution_only_NOT_evidence','data':context or {}},
       'learner_context':{'purpose':'presentation_only_NEVER_changes_facts','data':learner or {}},
       'corpus_evidence':[{'id':e['evidence_id'],'text':e['citable_text'],'aspect_ids':e['aspect_ids'],
                          'document':e['document'],'locator':e['citation_locator'],'quality_flags':e['quality_flags']} for e in entries],
       'required_evidence_groups':[sorted(g) for g in entry_groups(entries)],
       'output_schema':'claims:[{id,text,evidence_ids,aspect_ids,depends_on?}]; optional insufficient,missing_aspects,source_limitations'}


def parse(raw,scope):
    obj=DraftAnswer.model_validate(json.loads(raw,object_pairs_hook=coverage.unique))
    if obj.insufficient and obj.claims:raise ValueError('inconsistent draft')
    entries={e['evidence_id']:e for e in scope['entries']};allowed={a['id'] for a in scope['allowed_aspects']};seen=set()
    if obj.missing_aspects and set(obj.missing_aspects)!=set(scope['omitted_aspect_ids']):raise ValueError('changed missing aspects')
    for c in obj.claims:
        if c.id in seen or any(len(v)!=len(set(v)) for v in (c.evidence_ids,c.aspect_ids,c.depends_on)):raise ValueError('duplicate IDs')
        seen.add(c.id)
        if not set(c.evidence_ids)<=entries.keys() or not set(c.aspect_ids)<=allowed:raise ValueError('foreign citation or aspect')
        if not set(c.aspect_ids)<=set(a for e in c.evidence_ids for a in entries[e]['aspect_ids']) or any(not set(c.aspect_ids)&set(entries[e]['aspect_ids']) for e in c.evidence_ids):raise ValueError('citation aspect mismatch')
    visiting=set();done=set();edges={c.id:c.depends_on for c in obj.claims}
    def visit(i):
        if i in visiting or i not in edges:raise ValueError('invalid dependency graph')
        if i in done:return
        visiting.add(i)
        for j in edges[i]:visit(j)
        visiting.remove(i);done.add(i)
    for c in obj.claims:visit(c.id)
    return obj


def entry_groups(entries):
    from app.chat.atomic_budget import groups
    return [{e['evidence_id'] for e in g} for g in groups(entries)]


def population_mismatch(claim,sources):
    groups=('trẻ sơ sinh','trẻ em','người lớn','phụ nữ mang thai')
    mentioned={p for p in groups if p in claim.casefold()};source=' '.join(sources).casefold()
    return bool(mentioned and any(p in source for p in groups) and any(p not in source for p in mentioned))


def negation_flip(claim,sources):
    def negative(s):return bool(re.search(r'\b(không|chưa|never|not)\b',s,re.I))
    def bare(s):return normalize(re.sub(r'\b(không|chưa|never|not)\b','',s,flags=re.I))
    return any(negative(claim)!=negative(s) and bare(claim)==bare(s) for text in sources for s in re.split(r'[.!?\n;]',text) if s.strip())


def check_deterministic(draft,scope):
    entries={e['evidence_id']:e for e in scope['entries']};groups=entry_groups(scope['entries']);bad={};risky=[]
    for c in draft.claims:
        sources=[entries[i]['citable_text'] for i in c.evidence_ids]
        if forbidden_pii(c.text):bad[c.id]='unauthorized_pii';continue
        if any(not all(entries[i].get(k) for k in ('release_id','document_revision','source_hash')) or entries[i]['release_id']!=scope['release_id'] for i in c.evidence_ids):bad[c.id]='source_provenance_mismatch';continue
        if any(set(c.evidence_ids)&g and not g<=set(c.evidence_ids) for g in groups):bad[c.id]='atomic_evidence_group_incomplete';continue
        ok,why=numeric_guard.check(c.text,sources)
        if not ok:bad[c.id]=why;continue
        if population_mismatch(c.text,sources):bad[c.id]='population_mismatch';continue
        if negation_flip(c.text,sources):bad[c.id]='negation_flipped';continue
        # Deterministic acceptance is deliberately narrow: a whole literal sentence, low risk,
        # one source/entity, no condition/negation/comparison/quantity. Other claims need NLI.
        exact=any(normalize(c.text)==normalize(sentence) for text in sources for sentence in re.split(r'[.!?\n;]',text) if sentence.strip())
        conditions=r'(?i)\b(không|chưa|chỉ|nếu|trừ|ngoại lệ|khi|điều kiện|chống chỉ định|so sánh|ngưỡng|liều|điều trị|trẻ|người|thai|tuổi)\b'
        aspect_map={a['id']:a for a in scope['allowed_aspects']}
        many_entities=len({e for aid in c.aspect_ids for e in aspect_map[aid]['entities']})>1
        from app.chat.query_normalization import forms,phrase
        from app.chat.multi_query import _supports
        entities={e for aid in c.aspect_ids for e in aspect_map[aid]['entities']}
        explicit_scope=all(any(phrase(c.text,f) for f in forms(e)) for e in entities)
        aspect_scope=all(_supports({'text':c.text},SimpleNamespace(**aspect_map[aid]),e) for aid in c.aspect_ids for e in aspect_map[aid]['entities'])
        # A matching sentence inside a longer passage is not enough to dismiss another
        # condition/exception. Only a whole fact, with at most its entity heading, may skip NLI.
        full_fact=any(literal_identity(c.text)==literal_identity(s) or any(literal_identity(e+' '+c.text)==literal_identity(s) for e in entities) for s in sources)
        clean_quality=all(entries[i].get('quality_metadata_available') and not entries[i].get('quality_flags') for i in c.evidence_ids)
        if scope['risk']!='low' or scope.get('intent')=='compare' or not exact or not full_fact or not clean_quality or not explicit_scope or not aspect_scope or len(c.text.split())<4 or len(c.evidence_ids)>1 or many_entities or re.search(r'\d|[%<>≤≥]',c.text) or re.search(conditions,c.text+' '+' '.join(sources)):
            risky.append(c.id)
    return bad,risky


def nli_payload(claims,scope):
    entries={e['evidence_id']:e for e in scope['entries']};used=list(dict.fromkeys(i for c in claims for i in c.evidence_ids))
    return {'allowed_aspects':scope['allowed_aspects'],'missing_aspects':scope['omitted_aspect_ids'],
       'claims':[{'id':c.id,'text':c.text,'aspect_ids':c.aspect_ids,'evidence_ids':c.evidence_ids} for c in claims],
       'evidence':[{'id':i,'text':entries[i]['citable_text'],'document':entries[i]['document'],
                    'revision':entries[i]['document_revision'],'source_metadata':entries[i].get('source_metadata',{})} for i in used]}


def prune_groups(claims,bad,scope):
    rejected=set(bad);groups=entry_groups(scope['entries']);changed=True
    while changed:
        changed=False
        for c in claims:
            if c.id in rejected:continue
            related=any(set(c.evidence_ids)&g and any(d.id in rejected and set(d.evidence_ids)&g for d in claims) for g in groups)
            required={d['id'] for d in scope['allowed_aspects'] if any(d['id'] in next(a for a in scope['allowed_aspects'] if a['id']==aid).get('depends_on',[]) for aid in c.aspect_ids)}
            missing_dependency=any(not any(d.id not in rejected and aid in d.aspect_ids for d in claims) for aid in required)
            if set(c.depends_on)&rejected or related or missing_dependency:
                rejected.add(c.id);bad[c.id]='dependent_or_atomic_group_rejected';changed=True
    return [c for c in claims if c.id not in rejected]


def covered_aspects(claims,scope):
    from app.chat.query_normalization import forms,phrase
    result=set()
    for a in scope['allowed_aspects']:
        matching=[c for c in claims if a['id'] in c.aspect_ids]
        if not matching:continue
        if len(a['entities'])==1 or all(any(phrase(c.text,f) for c in matching for f in forms(entity)) for entity in a['entities']):result.add(a['id'])
    return result


def release_scope(claims,scope):
    covered=covered_aspects(claims,scope);aspects=scope['allowed_aspects'];essential={a['id'] for a in aspects if a.get('essential',True)}
    if not claims:return []
    if essential<=covered:return claims
    # Do not silently convert a high-risk or dependent answer into a misleading partial.
    safe=scope['risk']=='low' and scope.get('intent') not in ('compare','assessment')
    if not safe:return []
    permitted={a['id'] for a in aspects if a['id'] in covered and a.get('independent',False) and not a.get('depends_on') and not re.search(r'(?i)liều|điều trị|chống chỉ định|ngưỡng|ngoại lệ',a['description'])}
    return [c for c in claims if set(c.aspect_ids)<=permitted]


def generate(gateway,prepared):
    from app.chat import pipeline,context_pack
    scope=prepared.grounded;tok=context_pack.tokenizer(scope['model']);cfg=config();trace={'schema':VERSION,'calls':[], 'repair_rounds':0,'rounds':[],'checked':False}
    scope.pop('_checked',None)
    scope['_trace']=trace;draft=None;last_model=None;draft_model=None;technical=None
    def ask(task,system,user,version,output):
        nonlocal last_model
        input_tokens=tok.messages(system,user)
        if input_tokens+output+coverage.config()['schema_overhead']>scope['window']:
            trace['budget_failure']={'task':task,'input_tokens':input_tokens,'output_reserve':output,'window':scope['window']}
            raise GatewayError('verification_context_budget')
        started=time.perf_counter();record={'task':task,'prompt_version':version};trace['calls'].append(record)
        try:r=gateway.complete(task,system,[{'role':'user','content':user}],version)
        except ModelCallUncertain:raise
        except (GatewayError,ModelUnavailable,TimeoutError):record.update(status='unavailable',latency_ms=(time.perf_counter()-started)*1000);raise GatewayError('model_unavailable')
        record.update(status='completed',model=r.model,tokens_in=r.tokens_in,tokens_out=r.tokens_out,latency_ms=r.latency_ms);last_model=r
        if tok.count(r.text)>output:raise ValueError('output_budget')
        return r.text
    raw=None;bad={};kept=[]
    for attempt in range(min(1,cfg['repairs'])+1):
        try:
            if attempt==0:raw=ask('grounded_answer',prepared.system,prepared.user,VERSION,cfg['output_tokens'])
            else:
                # The worker gateway checks remaining deadline before repair dispatch too.
                if hasattr(gateway,'remaining_seconds') and gateway.remaining_seconds()<cfg['repair_min_seconds']:technical='repair_deadline_budget';break
                trace['repair_rounds']=1
                kept=[]
                feedback={'input':json.loads(prepared.user),'previous_draft':json.loads(raw) if draft else None,'rejected_claims':bad,'reason':technical}
                raw=ask('grounded_repair',REPAIR_PROMPT.read_text(),json.dumps(feedback,ensure_ascii=False,separators=(',',':')),REPAIR_VERSION,cfg['output_tokens'])
            draft_model=last_model
            draft=parse(raw,scope)
        except ModelCallUncertain:raise
        except (GatewayError,ModelUnavailable,TimeoutError):technical='generation_or_repair_unavailable';break
        except (ValueError,TypeError):technical='invalid_draft_schema';bad={'draft':'invalid_schema'};continue
        if draft.insufficient or not draft.claims:technical='generator_abstained_after_gate';kept=[];break
        technical=None;bad,risky=check_deterministic(draft,scope);risky=[i for i in risky if i not in bad];verdict_log=[]
        if risky and not cfg['qualified_nli_models']:
            technical='mandatory_nli_model_not_qualified';trace['nli_model_qualified']=False
            for i in risky:bad[i]=technical
        if risky and technical is None:
            candidates=[c for c in draft.claims if c.id in risky];user=json.dumps(nli_payload(candidates,scope),ensure_ascii=False,separators=(',',':'))
            try:
                reply=ask('conditional_nli',NLI_PROMPT.read_text(),user,NLI_VERSION,cfg['nli_output_tokens'])
                result=NLIResult.model_validate(json.loads(reply,object_pairs_hook=coverage.unique));ids=[v.id for v in result.verdicts]
                if set(ids)!=set(risky) or len(ids)!=len(set(ids)):raise ValueError('invalid NLI IDs')
                verdict_log=[v.model_dump() for v in result.verdicts]
                qualified=last_model.model in cfg['qualified_nli_models']
                trace['nli_model_qualified']=qualified
                if not qualified:
                    technical='mandatory_nli_model_not_qualified'
                    for i in risky:bad[i]=technical
                else:
                    for v in result.verdicts:
                        if v.label!='entailment':bad[v.id]='nli_'+v.label
            except ModelCallUncertain:raise
            except (GatewayError,ModelUnavailable,TimeoutError):
                technical='mandatory_nli_unavailable'
                for i in risky:bad[i]=technical
            except (ValueError,TypeError):
                technical='mandatory_nli_schema_invalid'
                for i in risky:bad[i]=technical
        kept=prune_groups(draft.claims,bad,scope);kept=release_scope(kept,scope)
        trace['rounds'].append({'attempt':attempt,'claim_ids':[c.id for c in draft.claims],'conditional_nli_ids':risky,'nli_verdicts':verdict_log,'literal_full_sentence_ids':[c.id for c in draft.claims if c.id not in risky and c.id not in bad],'rejected':dict(bad),'kept':[c.id for c in kept]})
        if not bad:break
        if 'unauthorized_pii' in bad.values():technical='privacy_verification_failed';break
        # A timeout/invalid mandatory verifier is not authorization to bypass it or overlap work.
        if technical:break
    kept=release_scope(kept,scope)
    if not kept:
        trace['reason']=technical or 'no_supported_safe_claim_group'
        trace['failure_category']='technical' if technical else 'verification_rejected'
        notice=('Chưa có mô hình kiểm chứng đã được thẩm định để trả lời phần này an toàn.' if technical=='mandatory_nli_model_not_qualified' else
                'Chưa thể hoàn thành kiểm chứng câu trả lời; vui lòng thử lại.' if technical else 'Không có nhóm nhận định an toàn vượt qua hậu kiểm từ các nguồn đã chọn.')
        return pipeline.ChatOutcome('insufficient_evidence',pipeline.UNANSWERED_COPY,[],[e['passage_id'] for e in scope['entries']],draft_model,
            notice=notice,claims_checked=len(draft.claims) if draft else 0,claims_removed=len(draft.claims) if draft else 0)
    entries={e['evidence_id']:e for e in scope['entries']};ordered=list(dict.fromkeys(eid for c in kept for eid in c.evidence_ids));citations=[];pid_number={}
    for eid in ordered:
        e=entries[eid];p=e['passage'];pid=p.id
        if pid in pid_number:continue
        n=len(citations)+1;pid_number[pid]=n
        citations.append({'n':n,'passage_id':pid,'document':p.document_title,'chapter':p.chapter,'section':p.section,'page':p.page_start,'article':p.article})
    text=' '.join(c.text+' '+''.join(f'[{pid_number[entries[eid]["passage_id"]]}]' for eid in dict.fromkeys(c.evidence_ids)) for c in kept)
    covered=sorted(covered_aspects(kept,scope));missing=sorted(set(scope['omitted_aspect_ids'])|({a['id'] for a in scope['allowed_aspects']}-set(covered)))
    names={a['id']:a['description'] for a in scope['all_aspects']};notice='Chưa đủ căn cứ đã kiểm chứng cho: '+', '.join(names.get(i,i) for i in missing)+'. Chỉ trả lời phần độc lập có căn cứ.' if missing else None
    trace['checked']=True;trace['reason']=technical;trace['degraded']=bool(bad or missing or technical)
    scope['_checked']={'schema':'checked-answer-v1','content':text,'citations':citations,'covered_aspects':covered,'missing_aspects':missing,
        'verification_outcome':'checked','corpus_release_id':scope['release_id'],'model':draft_model.model if draft_model else None,'prompt_version':draft_model.prompt_version if draft_model else VERSION,
        'degraded':trace['degraded'],'verification_versions':{'numeric_guard':numeric_guard.VERSION,'conditional_nli':NLI_VERSION,'draft_schema':VERSION},'claims':[{'id':c.id,'text':c.text,'aspect_ids':c.aspect_ids,'evidence_ids':c.evidence_ids,'depends_on':c.depends_on} for c in kept],
        'source_limitations':scope.get('source_limitations',[]),'missing_aspect_descriptions':{i:names.get(i,i) for i in missing}}
    return pipeline.ChatOutcome('answered',text,citations,[e['passage_id'] for e in scope['entries']],draft_model,notice,
        claims_checked=len(draft.claims),claims_removed=len(draft.claims)-len(kept))
